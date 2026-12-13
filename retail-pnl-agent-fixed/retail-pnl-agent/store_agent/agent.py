from google.adk.agents import Agent
from google.genai import types

from .callbacks import audit_tool_call, require_store
from .config import MODEL
from .prompts import INSTRUCTION
from .tools import (compare_budget_vs_actual, get_expense_anomalies, get_expense_breakdown,
                    get_sales_forecast, get_store_pnl, search_policies)

root_agent = Agent(
    name="store_finance_assistant",
    model=MODEL,
    description="Answers store staff questions about their own store's P&L, expenses, budget, forecast and policies.",
    instruction=INSTRUCTION,
    tools=[get_store_pnl, get_expense_breakdown, compare_budget_vs_actual,
           get_sales_forecast, get_expense_anomalies, search_policies],
    before_agent_callback=require_store,
    before_tool_callback=audit_tool_call,
    generate_content_config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=1024),
)
