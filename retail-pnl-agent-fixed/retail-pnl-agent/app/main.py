"""HTTP API in front of the ADK agent (Cloud Run).

Flow: request -> verify identity (IAP JWT) -> look up the user's store -> create/reuse ADK session
with store_id in STATE -> run agent -> return a structured response (answer + tools used + sources).
"""
import logging
import os
import uuid

from fastapi import FastAPI, Header, HTTPException
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService  # swap to VertexAiSessionService for multi-instance
from google.genai import types
from pydantic import BaseModel, Field

from store_agent.agent import root_agent
from store_agent.bq_client import run_query
from store_agent.config import table

logging.basicConfig(level=logging.INFO)
APP_NAME = "store_finance_assistant"
DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"
IAP_AUDIENCE = os.getenv("IAP_AUDIENCE", "")

app = FastAPI(title="Store Finance Assistant")
sessions = InMemorySessionService()
runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=sessions)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class ToolTrace(BaseModel):
    tool: str
    args: dict
    status: str | None = None
    source: str | None = None
    period: str | None = None


class ChatResponse(BaseModel):
    answer: str
    store_id: str
    session_id: str
    tools_used: list[ToolTrace]


def identify_user(iap_jwt: str | None, dev_user: str | None) -> str:
    if DEV_MODE and dev_user:  # local testing only
        return dev_user
    if not iap_jwt:
        raise HTTPException(401, "Missing identity")
    from google.auth.transport import requests as greq
    from google.oauth2 import id_token
    try:
        info = id_token.verify_token(iap_jwt, greq.Request(), audience=IAP_AUDIENCE,
                                     certs_url="https://www.gstatic.com/iap/verify/public_key")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(401, "Invalid identity token") from e
    return info["email"].lower()


def store_for(email: str) -> str:
    rows = run_query(f"SELECT store_id FROM {table('store_users')} WHERE LOWER(email)=@e LIMIT 1", {"e": email})
    if not rows:
        raise HTTPException(403, "No store assigned to this user")
    return rows[0]["store_id"]


@app.get("/healthz")
def health():
    return {"ok": True}


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest,
               x_goog_iap_jwt_assertion: str | None = Header(default=None),
               x_dev_user: str | None = Header(default=None)):
    email = identify_user(x_goog_iap_jwt_assertion, x_dev_user)
    store_id = store_for(email)
    session_id = req.session_id or str(uuid.uuid4())

    session = await sessions.get_session(app_name=APP_NAME, user_id=email, session_id=session_id)
    if session is None:
        await sessions.create_session(app_name=APP_NAME, user_id=email, session_id=session_id,
                                      state={"store_id": store_id, "user_email": email})
    elif session.state.get("store_id") != store_id:
        raise HTTPException(403, "Session does not belong to this user")

    answer, calls, results = "", [], {}
    msg = types.Content(role="user", parts=[types.Part(text=req.message)])
    async for event in runner.run_async(user_id=email, session_id=session_id, new_message=msg):
        for c in event.get_function_calls() or []:
            calls.append(ToolTrace(tool=c.name, args=dict(c.args or {})))
        for r in event.get_function_responses() or []:
            results[r.name] = r.response or {}
        if event.is_final_response() and event.content and event.content.parts:
            answer = "".join(p.text or "" for p in event.content.parts)

    for t in calls:  # attach status/source/period from the tool result for traceability
        res = results.get(t.tool, {})
        t.status, t.source, t.period = res.get("status"), res.get("source"), res.get("period")
    return ChatResponse(answer=answer or "Sorry, I couldn't produce an answer.",
                        store_id=store_id, session_id=session_id, tools_used=calls)
