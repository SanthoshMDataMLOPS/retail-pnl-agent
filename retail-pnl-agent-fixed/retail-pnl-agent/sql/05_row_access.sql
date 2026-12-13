-- Defense in depth: even if app code had a bug, a store user's identity can be limited at the warehouse.
-- Example for one manager; automate per store_users row with Terraform/script.
CREATE OR REPLACE ROW ACCESS POLICY store_0001_only
ON `${PROJECT_ID}.retail_gold.fact_expenses`
GRANT TO ('user:manager1@example.com')
FILTER USING (store_id = 'S0001');
