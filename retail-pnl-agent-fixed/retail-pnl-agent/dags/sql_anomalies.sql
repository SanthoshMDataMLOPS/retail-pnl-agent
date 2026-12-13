-- Flags expenses > 3 std-dev above the store's own category history (last 30 days vs prior history)
CREATE OR REPLACE TABLE `${PROJECT_ID}.retail_gold.expense_anomalies` AS
WITH daily AS (
  SELECT store_id, category, expense_date, SUM(amount) AS amount
  FROM `${PROJECT_ID}.retail_gold.fact_expenses`
  WHERE expense_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 150 DAY)
  GROUP BY 1, 2, 3
), stats AS (
  SELECT store_id, category, AVG(amount) AS mu, STDDEV(amount) AS sd
  FROM daily WHERE expense_date < DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)
  GROUP BY 1, 2
)
SELECT d.store_id, d.expense_date, d.category, d.amount,
       s.mu AS expected_amount,
       SAFE_DIVIDE(d.amount - s.mu, s.sd) AS z_score,
       CURRENT_TIMESTAMP() AS detected_at
FROM daily d JOIN stats s USING (store_id, category)
WHERE d.expense_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)
  AND SAFE_DIVIDE(d.amount - s.mu, s.sd) > 3;
