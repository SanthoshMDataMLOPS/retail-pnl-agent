import json
import logging
from typing import Any, Optional

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import BaseTool, ToolContext
from google.genai import types

log = logging.getLogger("agent.audit")


def require_store(callback_context: CallbackContext) -> Optional[types.Content]:
    """Runs before the agent. No store in session state -> refuse, never call the model."""
    if not callback_context.state.get("store_id"):
        return types.Content(role="model", parts=[types.Part(
            text="I couldn't link your login to a store, so I can't share store data. "
                 "Please contact the finance team to get access.")])
    return None


def audit_tool_call(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> Optional[dict]:
    """Runs before every tool call: structured audit log + defense against a smuggled store_id."""
    if "store_id" in args:  # model tried to pick a store -> strip it
        args.pop("store_id")
    log.info(json.dumps({"event": "tool_call", "tool": tool.name, "args": args,
                         "store_id": tool_context.state.get("store_id"),
                         "user": tool_context.state.get("user_email")}))
    return None  # continue with the real tool call
