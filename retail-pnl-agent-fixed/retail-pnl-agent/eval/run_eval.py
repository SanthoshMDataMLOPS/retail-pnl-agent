"""Release gate: runs the golden questions against the live agent (needs GCP + sample data).

DEV_MODE=true python eval/run_eval.py manager1@example.com
Fails (exit 1) if any expected tool wasn't called or the answer misses all expected keywords.
"""
import asyncio, json, sys
from pathlib import Path
from app.main import ChatRequest, chat


async def main(email: str):
    failures = 0
    for case in json.loads(Path(__file__).with_name("golden_set.json").read_text()):
        r = await chat(ChatRequest(message=case["question"]), x_dev_user=email)
        used = {t.tool for t in r.tools_used}
        tools_ok = set(case["expect_tools"]) <= used and (case["expect_tools"] or not used)
        kw = case["expect_in_answer"]
        text_ok = not kw or any(k.lower() in r.answer.lower() for k in kw)
        status = "PASS" if tools_ok and text_ok else "FAIL"
        failures += status == "FAIL"
        print(f"[{status}] {case['question']} | tools={sorted(used)}")
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
