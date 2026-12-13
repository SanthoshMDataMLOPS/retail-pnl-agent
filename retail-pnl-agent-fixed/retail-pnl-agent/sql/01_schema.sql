-- Run with: envsubst < sql/01_schema.sql | bq query --use_legacy_sql=false
CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.retail_raw`;
CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.retail_gold`;
CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.retail_ml`;

-- BRONZE: raw POS events streamed from Pub/Sub -> Dataflow
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.retail_raw.pos_events` (
  event_id STRING, store_id STRING, event_ts TIMESTAMP,
  gross_amount FLOAT64, return_amount FLOAT64, discount_amount FLOAT64, cogs_amount FLOAT64,
  ingested_at TIMESTAMP
) PARTITION BY DATE(event_ts) CLUSTER BY store_id;

-- GOLD (FLOAT64 for simplicity; use NUMERIC in real finance systems)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.retail_gold.dim_store` (
  store_id STRING, store_name STRING, city STRING, region STRING,
  sq_ft INT64, manager_email STRING, open_date DATE
);

-- Maps a logged-in user to ONE store. This is the security anchor for the agent.
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.retail_gold.store_users` (
  email STRING, store_id STRING, role STRING
);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.retail_gold.fact_sales_daily` (
  store_id STRING, sale_date DATE, gross_sales FLOAT64, returns FLOAT64,
  discounts FLOAT64, cogs FLOAT64, txn_count INT64
) PARTITION BY sale_date CLUSTER BY store_id;

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.retail_gold.fact_expenses` (
  expense_id STRING, store_id STRING, expense_date DATE, category STRING,
  amount FLOAT64, vendor STRING, description STRING
) PARTITION BY expense_date CLUSTER BY store_id, category;

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.retail_gold.budget_monthly` (
  store_id STRING, month DATE, category STRING, budget_amount FLOAT64
);
