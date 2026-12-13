"""Vertex AI Pipeline (KFP v2): train -> backtest -> quality gate -> retrain on full data -> publish forecasts.

Compile:  python ml/forecast_pipeline.py   (creates forecast_pipeline.json; upload to GCS for Composer)
"""
from kfp import compiler, dsl

BASE = "python:3.11"
PKGS = ["google-cloud-bigquery"]


@dsl.component(base_image=BASE, packages_to_install=PKGS)
def train_holdout_model(project: str):
    """Train on all data except the last 14 days (holdout)."""
    from google.cloud import bigquery
    bigquery.Client(project=project).query(f"""
    CREATE OR REPLACE MODEL `{project}.retail_ml.sales_forecast_candidate`
    OPTIONS(model_type='ARIMA_PLUS', time_series_timestamp_col='sale_date',
            time_series_data_col='net_sales', time_series_id_col='store_id',
            auto_arima=TRUE, data_frequency='DAILY', holiday_region='US') AS
    SELECT store_id, sale_date, gross_sales - returns - discounts AS net_sales
    FROM `{project}.retail_gold.fact_sales_daily`
    WHERE sale_date < DATE_SUB(CURRENT_DATE(), INTERVAL 14 DAY)""").result()


@dsl.component(base_image=BASE, packages_to_install=PKGS)
def backtest(project: str) -> float:
    """Average MAPE over the 14-day holdout."""
    from google.cloud import bigquery
    rows = list(bigquery.Client(project=project).query(f"""
    SELECT AVG(mean_absolute_percentage_error) AS mape
    FROM ML.EVALUATE(MODEL `{project}.retail_ml.sales_forecast_candidate`,
      (SELECT store_id, sale_date, gross_sales - returns - discounts AS net_sales
       FROM `{project}.retail_gold.fact_sales_daily`
       WHERE sale_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 14 DAY)),
      STRUCT(14 AS horizon, TRUE AS perform_aggregation))""").result())
    mape = float(rows[0]["mape"])
    print("backtest MAPE:", mape)
    return mape


@dsl.component(base_image=BASE, packages_to_install=PKGS)
def retrain_and_publish(project: str):
    """Retrain on ALL data, register in Vertex AI Model Registry, write forecasts for the agent."""
    from google.cloud import bigquery
    bq = bigquery.Client(project=project)
    bq.query(f"""
    CREATE OR REPLACE MODEL `{project}.retail_ml.sales_forecast`
    OPTIONS(model_type='ARIMA_PLUS', time_series_timestamp_col='sale_date',
            time_series_data_col='net_sales', time_series_id_col='store_id',
            auto_arima=TRUE, data_frequency='DAILY', holiday_region='US',
            model_registry='vertex_ai', vertex_ai_model_id='sales_forecast') AS
    SELECT store_id, sale_date, gross_sales - returns - discounts AS net_sales
    FROM `{project}.retail_gold.fact_sales_daily`""").result()
    bq.query(f"""
    CREATE OR REPLACE TABLE `{project}.retail_gold.forecast_sales` AS
    SELECT store_id, DATE(forecast_timestamp) AS forecast_date,
           forecast_value AS predicted_sales,
           prediction_interval_lower_bound AS lower_bound,
           prediction_interval_upper_bound AS upper_bound,
           CURRENT_TIMESTAMP() AS generated_at
    FROM ML.FORECAST(MODEL `{project}.retail_ml.sales_forecast`,
                     STRUCT(14 AS horizon, 0.9 AS confidence_level))""").result()


@dsl.pipeline(name="sales-forecast-weekly")
def pipeline(project: str, max_mape: float = 0.25):
    t = train_holdout_model(project=project)
    b = backtest(project=project).after(t)
    with dsl.If(b.output < max_mape, name="quality-gate"):
        retrain_and_publish(project=project)


if __name__ == "__main__":
    compiler.Compiler().compile(pipeline, "forecast_pipeline.json")
    print("compiled forecast_pipeline.json")
