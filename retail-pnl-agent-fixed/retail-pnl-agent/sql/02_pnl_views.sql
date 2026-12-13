-- Daily P&L per store. FULL JOIN so days with expenses but no sales (e.g. rent) still count.
CREATE OR REPLACE VIEW `${PROJECT_ID}.retail_gold.v_store_pnl_daily` AS
WITH sales AS (
  SELECT store_id, sale_date AS d,
         gross_sales - returns - discounts AS revenue, cogs
  FROM `${PROJECT_ID}.retail_gold.fact_sales_daily`
), exp AS (
  SELECT store_id, expense_date AS d, SUM(amount) AS opex
  FROM `${PROJECT_ID}.retail_gold.fact_expenses` GROUP BY 1, 2
)
SELECT
  COALESCE(s.store_id, e.store_id) AS store_id,
  COALESCE(s.d, e.d)               AS pnl_date,
  IFNULL(s.revenue, 0)             AS revenue,
  IFNULL(s.cogs, 0)                AS cogs,
  IFNULL(s.revenue, 0) - IFNULL(s.cogs, 0)                        AS gross_profit,
  IFNULL(e.opex, 0)                AS opex,
  IFNULL(s.revenue, 0) - IFNULL(s.cogs, 0) - IFNULL(e.opex, 0)    AS operating_profit
FROM sales s
FULL OUTER JOIN exp e ON s.store_id = e.store_id AND s.d = e.d;

CREATE OR REPLACE VIEW `${PROJECT_ID}.retail_gold.v_store_pnl_monthly` AS
SELECT store_id, DATE_TRUNC(pnl_date, MONTH) AS month,
  SUM(revenue) revenue, SUM(cogs) cogs, SUM(gross_profit) gross_profit,
  SUM(opex) opex, SUM(operating_profit) operating_profit,
  SAFE_DIVIDE(SUM(gross_profit), SUM(revenue)) AS gross_margin,
  SAFE_DIVIDE(SUM(opex), SUM(revenue))         AS expense_to_sales
FROM `${PROJECT_ID}.retail_gold.v_store_pnl_daily`
GROUP BY 1, 2;
