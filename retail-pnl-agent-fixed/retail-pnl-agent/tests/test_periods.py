import datetime as dt
import pytest
from store_agent.periods import resolve_period

TODAY = dt.date(2026, 12, 12)

def test_last_month():
    s, e, _ = resolve_period("last_month", TODAY)
    assert (s, e) == (dt.date(2026, 11, 1), dt.date(2026, 12, 1))

def test_this_month_to_date():
    s, e, _ = resolve_period("this_month", TODAY)
    assert s == dt.date(2026, 12, 1) and e == dt.date(2026, 12, 13)

def test_explicit_month_december_rollover():
    s, e, _ = resolve_period("2026-12", TODAY)
    assert (s, e) == (dt.date(2026, 12, 1), dt.date(2027, 1, 1))

def test_bad_period():
    with pytest.raises(ValueError):
        resolve_period("whenever", TODAY)
