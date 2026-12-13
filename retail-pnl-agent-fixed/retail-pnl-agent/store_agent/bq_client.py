"""All warehouse access goes through here: parameterized SQL only, with a cost cap."""
import datetime as dt
from decimal import Decimal
from functools import lru_cache

from google.cloud import bigquery

from .config import MAX_BYTES_BILLED, PROJECT_ID


@lru_cache(maxsize=1)
def _client() -> bigquery.Client:
    return bigquery.Client(project=PROJECT_ID)


def _param(name, value):
    if isinstance(value, bool):
        t = "BOOL"
    elif isinstance(value, int):
        t = "INT64"
    elif isinstance(value, float):
        t = "FLOAT64"
    elif isinstance(value, dt.date):
        t = "DATE"
    else:
        t = "STRING"
    return bigquery.ScalarQueryParameter(name, t, value)


def _clean(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, float):
        return round(v, 4)
    return v


def run_query(sql: str, params: dict) -> list[dict]:
    cfg = bigquery.QueryJobConfig(
        query_parameters=[_param(k, v) for k, v in params.items()],
        maximum_bytes_billed=MAX_BYTES_BILLED,
    )
    rows = _client().query(sql, job_config=cfg).result()
    return [{k: _clean(v) for k, v in dict(r).items()} for r in rows]
