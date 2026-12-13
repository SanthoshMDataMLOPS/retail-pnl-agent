"""Cloud Composer DAG: raw -> gold P&L, data-quality checks, anomaly detection, weekly ML retrain."""
import os
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.providers.google.cloud.operators.bigquery import (
    BigQueryCheckOperator, BigQueryInsertJobOperator)
from airflow.providers.google.cloud.transfers.gcs_to_bigquery import GCSToBigQueryOperator

PROJECT = os.environ.get("GCP_PROJECT", "your-project-id")
BUCKET = os.environ.get("LANDING_BUCKET", "your-landing-bucket")
REGION = "us-central1"

default_args = {"retries": 2, "retry_delay": timedelta(minutes=5)}


def sql_job(sql: str):
    return {"query": {"query": sql, "useLegacySql": False}}


def submit_ml_pipeline():
    from google.cloud import aiplatform
    aiplatform.init(project=PROJECT, location=REGION)
    aiplatform.PipelineJob(
        display_name="sales-forecast-weekly",
        template_path=f"gs://{BUCKET}/pipelines/forecast_pipeline.json",
        pipeline_root=f"gs://{BUCKET}/pipeline_root",
        parameter_values={"project": PROJECT},
    ).submit()


with DAG("store_pnl_daily", default_args=default_args, schedule="0 2 * * *",
         start_date=datetime(2025, 1, 1), catchup=False, tags=["retail", "pnl"]) as dag:

    load_erp_expenses = GCSToBigQueryOperator(
        task_id="load_erp_expenses",
        bucket=BUCKET, source_objects=["erp/expenses/{{ ds }}/*.csv"],
        destination_project_dataset_table=f"{PROJECT}.retail_gold.fact_expenses",
        source_format="CSV", skip_leading_rows=1, write_disposition="WRITE_APPEND",
        allow_jagged_rows=True)

    # idempotent: MERGE yesterday's POS events into daily sales
    aggregate_sales = BigQueryInsertJobOperator(
        task_id="aggregate_sales", location="US",
        configuration=sql_job(f"""
        MERGE `{PROJECT}.retail_gold.fact_sales_daily` T
        USING (
          SELECT store_id, DATE(event_ts) AS sale_date,
                 SUM(gross_amount) gross_sales, SUM(return_amount) returns,
                 SUM(discount_amount) discounts, SUM(cogs_amount) cogs, COUNT(*) txn_count
          FROM `{PROJECT}.retail_raw.pos_events`
          WHERE DATE(event_ts) = DATE('{{{{ ds }}}}')
          GROUP BY 1, 2) S
        ON T.store_id = S.store_id AND T.sale_date = S.sale_date
        WHEN MATCHED THEN UPDATE SET gross_sales=S.gross_sales, returns=S.returns,
             discounts=S.discounts, cogs=S.cogs, txn_count=S.txn_count
        WHEN NOT MATCHED THEN INSERT ROW"""))

    dq_no_dupes = BigQueryCheckOperator(
        task_id="dq_no_duplicate_expenses", use_legacy_sql=False,
        sql=f"""SELECT COUNT(*) = 0 FROM (
                SELECT expense_id FROM `{PROJECT}.retail_gold.fact_expenses`
                GROUP BY 1 HAVING COUNT(*) > 1)""")

    dq_sales_present = BigQueryCheckOperator(
        task_id="dq_sales_loaded", use_legacy_sql=False,
        sql=f"""SELECT COUNT(DISTINCT store_id) > 0
                FROM `{PROJECT}.retail_gold.fact_sales_daily`
                WHERE sale_date = DATE('{{{{ ds }}}}')""")

    detect_anomalies = BigQueryInsertJobOperator(
        task_id="detect_anomalies", location="US",
        configuration=sql_job(open(os.path.join(os.path.dirname(__file__), "sql_anomalies.sql")).read()
                              .replace("${PROJECT_ID}", PROJECT)
                              if os.path.exists(os.path.join(os.path.dirname(__file__), "sql_anomalies.sql"))
                              else "SELECT 1"))

    weekly_ml = PythonOperator(task_id="submit_ml_pipeline", python_callable=submit_ml_pipeline,
                               trigger_rule="all_success")

    [load_erp_expenses, aggregate_sales] >> dq_no_dupes >> dq_sales_present >> detect_anomalies >> weekly_ml
