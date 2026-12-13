"""Turns phrases like 'last_month' or '2026-11' into a [start, end) date range."""
import datetime as dt
import re


def _first_of_month(d: dt.date) -> dt.date:
    return d.replace(day=1)


def _next_month(d: dt.date) -> dt.date:
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def resolve_period(period: str, today: dt.date | None = None) -> tuple[dt.date, dt.date, str]:
    """Return (start_inclusive, end_exclusive, label)."""
    today = today or dt.date.today()
    p = (period or "this_month").strip().lower().replace(" ", "_")
    if p in ("this_month", "current_month", "mtd"):
        s = _first_of_month(today)
        return s, today + dt.timedelta(days=1), "this month (to date)"
    if p == "last_month":
        e = _first_of_month(today)
        s = _first_of_month(e - dt.timedelta(days=1))
        return s, e, f"{s:%B %Y}"
    if p in ("last_7_days", "last_week"):
        return today - dt.timedelta(days=7), today + dt.timedelta(days=1), "last 7 days"
    if p in ("last_30_days",):
        return today - dt.timedelta(days=30), today + dt.timedelta(days=1), "last 30 days"
    if p == "yesterday":
        y = today - dt.timedelta(days=1)
        return y, today, "yesterday"
    if re.fullmatch(r"\d{4}-\d{2}", p):
        s = dt.date(int(p[:4]), int(p[5:]), 1)
        return s, _next_month(s), f"{s:%B %Y}"
    raise ValueError(
        "Unsupported period. Use this_month, last_month, last_7_days, last_30_days, yesterday or YYYY-MM.")
