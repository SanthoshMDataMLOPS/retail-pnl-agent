"""Generates synthetic stores, sales, expenses, budgets and loads them into BigQuery gold tables."""
import os
import numpy as np
import pandas as pd
from google.cloud import bigquery

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
DS = os.getenv("GOLD_DATASET", "retail_gold")
rng = np.random.default_rng(42)

N_STORES, DAYS = 10, 240
dates = pd.date_range(end=pd.Timestamp.today().normalize() - pd.Timedelta(days=1), periods=DAYS)
cities = ["Dallas", "Austin", "Houston", "Frisco", "Plano"]

stores = pd.DataFrame({
    "store_id": [f"S{i:04d}" for i in range(1, N_STORES + 1)],
    "store_name": [f"Store {i}" for i in range(1, N_STORES + 1)],
    "city": [cities[i % 5] for i in range(N_STORES)],
    "region": ["South"] * N_STORES,
    "sq_ft": rng.integers(2000, 8000, N_STORES),
    "manager_email": [f"manager{i}@example.com" for i in range(1, N_STORES + 1)],
    "open_date": pd.Timestamp("2022-01-01").date(),
})
users = stores[["manager_email", "store_id"]].rename(columns={"manager_email": "email"})
users["role"] = "store_manager"

sales_rows, exp_rows, bud_rows = [], [], []
for sid in stores.store_id:
    base = rng.uniform(4000, 9000)
    for d in dates:
        weekend = 1.25 if d.weekday() >= 5 else 1.0
        gross = base * weekend * rng.uniform(0.85, 1.15)
        sales_rows.append((sid, d.date(), gross, gross * 0.03, gross * 0.05, gross * 0.62, int(gross / 35)))
        # daily-ish expenses
        exp_rows.append((f"{sid}-{d.date()}-ELEC", sid, d.date(), "electricity", rng.normal(60, 6), "TXU", "daily power"))
        exp_rows.append((f"{sid}-{d.date()}-SUP", sid, d.date(), "supplies", rng.normal(45, 8), "Staples", "supplies"))
        exp_rows.append((f"{sid}-{d.date()}-SAL", sid, d.date(), "salaries", rng.normal(900, 40), "Payroll", "daily payroll"))
        if d.day == 1:
            exp_rows.append((f"{sid}-{d.date()}-RENT", sid, d.date(), "rent", 6500.0, "Landlord", "monthly rent"))
    for m in pd.date_range(dates[0].replace(day=1), dates[-1], freq="MS"):
        for cat, amt in [("rent", 6500), ("electricity", 1900), ("supplies", 1400), ("salaries", 27500)]:
            bud_rows.append((sid, m.date(), cat, float(amt)))

# inject an anomaly: electricity spike in the last 5 days at S0003
for r in range(len(exp_rows)):
    e = exp_rows[r]
    if e[1] == "S0003" and e[3] == "electricity" and pd.Timestamp(e[2]) >= dates[-5]:
        exp_rows[r] = e[:4] + (e[4] * 6,) + e[5:]

sales = pd.DataFrame(sales_rows, columns=["store_id", "sale_date", "gross_sales", "returns", "discounts", "cogs", "txn_count"])
exp = pd.DataFrame(exp_rows, columns=["expense_id", "store_id", "expense_date", "category", "amount", "vendor", "description"])
bud = pd.DataFrame(bud_rows, columns=["store_id", "month", "category", "budget_amount"])

bq = bigquery.Client(project=PROJECT)
def load(df, table, dates_cols=()):
    for c in dates_cols:
        df[c] = pd.to_datetime(df[c]).dt.date
    job = bq.load_table_from_dataframe(
        df, f"{PROJECT}.{DS}.{table}",
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"))
    job.result()
    print(f"loaded {len(df):>6} rows -> {table}")

load(stores, "dim_store", ["open_date"])
load(users, "store_users")
load(sales, "fact_sales_daily", ["sale_date"])
load(exp, "fact_expenses", ["expense_date"])
load(bud, "budget_monthly", ["month"])
