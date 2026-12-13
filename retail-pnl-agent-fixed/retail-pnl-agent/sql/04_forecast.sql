-- BigQuery ML: one ARIMA_PLUS model, one time series per store.
CREATE OR REPLACE MODEL `${PROJECT_ID}.retail_ml.sales_forecast`
OPTIONS (
  model_type = 'ARIMA_PLUS', time_series_timestamp_col = 'sale_date',
  time_series_data_col = 'net_sales', time_series_id_col = 'store_id',
  auto_arima = TRUE, data_frequency = 'DAILY', holiday_region = 'US'
) AS
SELECT store_id, sale_date, gross_sales - returns - discounts AS net_sales
FROM `${PROJECT_ID}.retail_gold.fact_sales_daily`;

CREATE OR REPLACE TABLE `${PROJECT_ID}.retail_gold.forecast_sales` AS
SELECT store_id, DATE(forecast_timestamp) AS forecast_date,
       forecast_value AS predicted_sales,
       prediction_interval_lower_bound AS lower_bound,
       prediction_interval_upper_bound AS upper_bound,
       CURRENT_TIMESTAMP() AS generated_at
FROM ML.FORECAST(MODEL `${PROJECT_ID}.retail_ml.sales_forecast`,
                 STRUCT(14 AS horizon, 0.9 AS confidence_level));
