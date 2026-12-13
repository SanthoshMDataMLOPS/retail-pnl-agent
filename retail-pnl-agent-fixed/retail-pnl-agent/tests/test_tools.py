from types import SimpleNamespace
from store_agent import tools


def ctx(store="S0001"):
    return SimpleNamespace(state={"store_id": store} if store else {})


def test_pnl_uses_store_from_state(monkeypatch):
    seen = {}
    def fake(sql, params):
        seen.update(params)
        return [{"revenue": 100.0, "cogs": 60.0, "gross_profit": 40.0, "opex": 10.0,
                 "operating_profit": 30.0, "gross_margin": 0.4, "expense_to_sales": 0.1}]
    monkeypatch.setattr(tools, "run_query", fake)
    out = tools.get_store_pnl("last_month", ctx("S0007"))
    assert out["status"] == "success" and seen["store_id"] == "S0007"


def test_no_store_in_session_is_denied():
    out = tools.get_store_pnl("last_month", ctx(None))
    assert out["status"] == "error" and out["error_type"] == "permission"


def test_bad_period_returns_structured_error():
    out = tools.get_store_pnl("someday", ctx())
    assert out["error_type"] == "bad_input"


def test_forecast_days_are_clamped(monkeypatch):
    seen = {}
    monkeypatch.setattr(tools, "run_query", lambda sql, p: seen.update(p) or [])
    tools.get_sales_forecast(999, ctx())
    assert seen["days"] == 14
