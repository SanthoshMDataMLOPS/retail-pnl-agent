"""Agent tools. Each tool:
  * reads store_id from SESSION STATE (set by the login layer) - the LLM can never pass or override it
  * runs a parameterized query on approved gold tables/views
  * returns {"status": ..., "source": ..., "period": ..., "data": ...} so answers are traceable
"""
import functools
import logging

from google.adk.tools import ToolContext

from .bq_client import run_query
from .config import LOCATION, POLICY_DATA_STORE, PROJECT_ID, table
from .periods import resolve_period

log = logging.getLogger(__name__)


def _store_id(tool_context: ToolContext) -> str:
    sid = tool_context.state.get("store_id")
    if not sid:
        raise PermissionError("No store is associated with this session.")
    return sid


def _safe(fn):
    """Turn exceptions into structured errors the LLM can explain, instead of crashing the run."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except PermissionError as e:
            return {"status": "error", "error_type": "permission", "message": str(e)}
        except ValueError as e:
            return {"status": "error", "error_type": "bad_input", "message": str(e)}
        except Exception as e:  # noqa: BLE001
            log.exception("tool failed")
            return {"status": "error", "error_type": "internal", "message": "Data lookup failed. Try again later."}
    return wrapper


@_safe
def get_store_pnl(period: str, tool_context: ToolContext) -> dict:
    """Get the profit & loss summary of the user's store for a period.

    Args:
        period: One of this_month, last_month, last_7_days, last_30_days, yesterday, or YYYY-MM.

    Returns:
        revenue, cogs, gross_profit, opex, operating_profit, gross_margin and expense_to_sales.
    """
    sid = _store_id(tool_context)
    start, end, label = resolve_period(period)
    rows = run_query(f"""
        SELECT SUM(revenue) AS revenue, SUM(cogs) AS cogs, SUM(gross_profit) AS gross_profit,
               SUM(opex) AS opex, SUM(operating_profit) AS operating_profit,
               SAFE_DIVIDE(SUM(gross_profit), SUM(revenue)) AS gross_margin,
               SAFE_DIVIDE(SUM(opex), SUM(revenue)) AS expense_to_sales
        FROM {table('v_store_pnl_daily')}
        WHERE store_id = @store_id AND pnl_date >= @start AND pnl_date < @end""",
        {"store_id": sid, "start": start, "end": end})
    if not rows or rows[0]["revenue"] is None:
        return {"status": "no_data", "period": label, "message": "No P&L data for this period."}
    return {"status": "success", "source": "retail_gold.v_store_pnl_daily", "period": label, "data": rows[0]}


@_safe
def get_expense_breakdown(period: str, tool_context: ToolContext) -> dict:
    """Break down the store's expenses by category and compare with the previous equal-length period.

    Args:
        period: One of this_month, last_month, last_7_days, last_30_days, yesterday, or YYYY-MM.

    Returns:
        Per category: amount, prev_amount, change_pct (sorted by amount, largest first).
    """
    sid = _store_id(tool_context)
    start, end, label = resolve_period(period)
    prev_start = start - (end - start)
    rows = run_query(f"""
        WITH cur AS (
          SELECT category, SUM(amount) AS amount FROM {table('fact_expenses')}
          WHERE store_id=@store_id AND expense_date>=@start AND expense_date<@end GROUP BY 1),
        prev AS (
          SELECT category, SUM(amount) AS amount FROM {table('fact_expenses')}
          WHERE store_id=@store_id AND expense_date>=@prev_start AND expense_date<@start GROUP BY 1)
        SELECT COALESCE(c.category, p.category) AS category,
               IFNULL(c.amount,0) AS amount, IFNULL(p.amount,0) AS prev_amount,
               SAFE_DIVIDE(IFNULL(c.amount,0) - IFNULL(p.amount,0), p.amount) AS change_pct
        FROM cur c FULL OUTER JOIN prev p ON c.category = p.category
        ORDER BY amount DESC""",
        {"store_id": sid, "start": start, "end": end, "prev_start": prev_start})
    return {"status": "success" if rows else "no_data", "source": "retail_gold.fact_expenses",
            "period": label, "compared_with": f"{prev_start} to {start}", "data": rows}


@_safe
def compare_budget_vs_actual(period: str, tool_context: ToolContext) -> dict:
    """Compare the store's actual expenses to budget by category (monthly budgets).

    Args:
        period: this_month, last_month, or YYYY-MM.

    Returns:
        Per category: actual, budget, variance (positive = over budget), variance_pct.
    """
    sid = _store_id(tool_context)
    start, end, label = resolve_period(period)
    rows = run_query(f"""
        WITH act AS (
          SELECT category, SUM(amount) AS actual FROM {table('fact_expenses')}
          WHERE store_id=@store_id AND expense_date>=@start AND expense_date<@end GROUP BY 1),
        bud AS (
          SELECT category, SUM(budget_amount) AS budget FROM {table('budget_monthly')}
          WHERE store_id=@store_id AND month>=DATE_TRUNC(@start, MONTH) AND month<@end GROUP BY 1)
        SELECT COALESCE(a.category,b.category) AS category,
               IFNULL(a.actual,0) AS actual, IFNULL(b.budget,0) AS budget,
               IFNULL(a.actual,0) - IFNULL(b.budget,0) AS variance,
               SAFE_DIVIDE(IFNULL(a.actual,0) - IFNULL(b.budget,0), b.budget) AS variance_pct
        FROM act a FULL OUTER JOIN bud b ON a.category = b.category
        ORDER BY variance DESC""",
        {"store_id": sid, "start": start, "end": end})
    return {"status": "success" if rows else "no_data", "source": "fact_expenses + budget_monthly",
            "period": label,
            "note": "For a partial month, actuals are month-to-date versus the full-month budget.",
            "data": rows}


@_safe
def get_sales_forecast(days: int, tool_context: ToolContext) -> dict:
    """Get the forecasted net sales for the user's store for the next N days.

    Args:
        days: Number of days ahead (1 to 14).

    Returns:
        Daily predicted_sales with lower_bound / upper_bound (90% interval) and the total.
    """
    sid = _store_id(tool_context)
    days = max(1, min(int(days), 14))
    rows = run_query(f"""
        SELECT forecast_date, predicted_sales, lower_bound, upper_bound
        FROM {table('forecast_sales')}
        WHERE store_id=@store_id AND forecast_date > CURRENT_DATE()
        ORDER BY forecast_date LIMIT @days""", {"store_id": sid, "days": days})
    if not rows:
        return {"status": "no_data", "message": "No forecast is available yet for this store."}
    return {"status": "success", "source": "retail_gold.forecast_sales (BQML ARIMA_PLUS)",
            "period": f"next {len(rows)} days",
            "data": {"total_predicted_sales": round(sum(r["predicted_sales"] for r in rows), 2), "daily": rows}}


@_safe
def get_expense_anomalies(period: str, tool_context: ToolContext) -> dict:
    """List unusual expenses detected for the user's store (spikes vs its own history).

    Args:
        period: this_month, last_month, last_30_days or YYYY-MM.

    Returns:
        Anomalies with category, date, amount, expected_amount and z_score.
    """
    sid = _store_id(tool_context)
    start, end, label = resolve_period(period)
    rows = run_query(f"""
        SELECT expense_date, category, amount, expected_amount, z_score
        FROM {table('expense_anomalies')}
        WHERE store_id=@store_id AND expense_date>=@start AND expense_date<@end
        ORDER BY z_score DESC LIMIT 10""", {"store_id": sid, "start": start, "end": end})
    return {"status": "success", "source": "retail_gold.expense_anomalies", "period": label,
            "data": rows, "message": None if rows else "No unusual expenses detected."}


@_safe
def search_policies(query: str) -> dict:
    """Search company policy / SOP documents (reimbursement, repairs, refunds, HR rules).

    Args:
        query: The policy question in plain words.

    Returns:
        Top matching document titles, links and snippets.
    """
    from google.cloud import discoveryengine_v1 as de
    client = de.SearchServiceClient()
    serving_config = client.serving_config_path(
        project=PROJECT_ID, location="global",
        data_store=POLICY_DATA_STORE, serving_config="default_config")
    snippet = de.SearchRequest.ContentSearchSpec.SnippetSpec(return_snippet=True)
    req = de.SearchRequest(
        serving_config=serving_config, query=query, page_size=3,
        content_search_spec=de.SearchRequest.ContentSearchSpec(snippet_spec=snippet))
    hits = []
    for r in client.search(req):
        d = dict(r.document.derived_struct_data)
        hits.append({"title": d.get("title"), "link": d.get("link"),
                     "snippets": [dict(s).get("snippet") for s in d.get("snippets", [])]})
    return {"status": "success" if hits else "no_data", "source": "Vertex AI Search policies", "data": hits}
