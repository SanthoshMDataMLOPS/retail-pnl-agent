# Retail Store P&L Analytics & Conversational Agent (GCP)

Store-level Profit & Loss analytics, automated expense anomaly detection, BigQuery ML sales forecasting, and a **Google ADK** assistant scoped strictly to each authenticated manager's assigned store.

## Architecture

```mermaid
flowchart LR
  subgraph INGEST["1. Ingestion & Orchestration"]
    POS["POS Events (Pub/Sub)"] --> DF["Dataflow Streaming"] --> RAW[("BigQuery: retail_raw")]
    ERP["ERP / Payroll CSVs (GCS)"] --> COMP["Cloud Composer (Airflow)"]
    RAW --> COMP
  end

  subgraph GOLD["2. Warehouse & ML (BigQuery + Vertex AI)"]
    COMP --> DW[("BigQuery: retail_gold<br/>fact_sales_daily, fact_expenses,<br/>budget_monthly, v_store_pnl_*")]
    COMP --> ANOM["Expense Anomaly SQL<br/>(z-score > 3)"] --> DW
    COMP --> KFP["Vertex AI Pipeline (KFP)<br/>ARIMA_PLUS + Backtest Gate"] --> DW
  end

  subgraph AGENT["3. Store Finance Assistant (Cloud Run + Google ADK)"]
    USER["Store Manager"] --> IAP["Identity-Aware Proxy (IAP)"]
    IAP --> API["FastAPI (/chat)<br/>Resolves email -> store_id in session state"]
    API --> ADK["ADK Agent (Gemini 2.5 Flash)"]
    ADK --> TOOLS["Parameterized SQL Tools + Vertex AI Search"]
    TOOLS --> DW
  end
```

## Repository Structure

| Path | Description |
| :--- | :--- |
| `sql/` | BigQuery DDL (`01_schema.sql`), daily/monthly P&L views (`02_pnl_views.sql`), anomaly detection (`03_expense_anomalies.sql`), BQML `ARIMA_PLUS` forecast (`04_forecast.sql`), and row-access policy example (`05_row_access.sql`). |
| `ingestion/dataflow_pos_stream.py` | Apache Beam streaming pipeline reading POS events from Pub/Sub, validating required fields, and routing malformed payloads to `retail_raw.pos_dead_letter`. |
| `dags/` | Cloud Composer DAG (`store_pnl_daily.py`) handling daily ERP loads, idempotent POS `MERGE`, BigQuery data-quality checks, anomaly detection, and Vertex AI pipeline submission. |
| `ml/forecast_pipeline.py` | KFP v2 pipeline that trains a holdout `ARIMA_PLUS` model, evaluates 14-day backtest MAPE (`< 0.25` quality gate), registers the production model in Vertex AI Model Registry, and writes forecasts to `retail_gold.forecast_sales`. |
| `store_agent/` | Google ADK agent (`agent.py`), session-scoped BigQuery tools (`tools.py`), parameterized client (`bq_client.py`), period parser (`periods.py`), and security callbacks (`callbacks.py`). |
| `app/main.py` | FastAPI service verifying IAP JWT headers, resolving `store_id` from `retail_gold.store_users`, managing ADK session state, and returning structured tool traces. |
| `data_generator/generate_sample_data.py` | Populates `retail_gold` with synthetic stores, sales, expenses, monthly budgets, and an injected electricity anomaly at `S0003`. |
| `tests/` & `eval/` | Unit tests (`test_periods.py`, `test_tools.py`) and golden-set evaluation runner (`eval/run_eval.py`). |
| `terraform/` & `.github/workflows/` | GCP infrastructure provisioning (APIs, BigQuery datasets, Pub/Sub, Artifact Registry, GCS, IAM) and GitHub Actions CI. |

## Security & Tenant Isolation

1. **Identity-Bound Store Scoping:** `store_id` is never accepted from user prompts or LLM tool arguments. `app/main.py` verifies the IAP JWT (or `X-Dev-User` when `DEV_MODE=true`), looks up the user's assigned `store_id` in `retail_gold.store_users`, and writes it to ADK session state.
2. **Callback Enforcement:** `before_agent_callback` (`require_store`) blocks execution if `store_id` is missing from session state. `before_tool_callback` (`audit_tool_call`) logs every tool invocation and strips any `store_id` argument if the model attempts to pass one.
3. **Parameterized Queries & Cost Guardrails:** `store_agent/bq_client.py` executes parameterized queries (`ScalarQueryParameter`) strictly against approved `retail_gold` tables/views with a `MAX_BYTES_BILLED` cap (default `1 GB`).
4. **Least-Privilege IAM & Warehouse Policies:** Cloud Run runs under `store-agent-sa` with `roles/bigquery.dataViewer` scoped only to `retail_gold`, complemented by optional BigQuery Row Access Policies (`sql/05_row_access.sql`).

## Local Setup & Testing

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && set -a && source .env && set +a
gcloud auth application-default login

# Create BigQuery datasets/views, load synthetic data, and run SQL ML jobs
make setup-bq
make sample-data
make ml

# Run unit tests
make test

# Start FastAPI server locally (DEV_MODE=true bypasses IAP JWT verification)
make serve

# Query the chat endpoint as Store S0003's manager
curl -s http://localhost:8080/chat \
  -H 'Content-Type: application/json' \
  -H 'X-Dev-User: manager3@example.com' \
  -d '{"message":"Any unusual expenses recently?"}'
```

To run the ADK web interface (`make run-local`), open the UI, select `store_finance_assistant`, and initialize session state with `{"store_id": "S0003"}` before sending messages.

## GCP Deployment

1. **Provision Infrastructure:**
   ```bash
   cd terraform
   terraform init
   terraform apply -var="project_id=$PROJECT_ID"
   ```
2. **Configure Policy Search (Optional):** Create a Vertex AI Search data store named `store-policies-ds` and index store SOP PDFs from GCS so `search_policies` returns citations.
3. **Build & Deploy Cloud Run:**
   ```bash
   gcloud builds submit --config cloudbuild.yaml .
   ```
   Enable Identity-Aware Proxy (IAP) on the `store-agent` Cloud Run backend service and set `IAP_AUDIENCE` in Cloud Run environment variables.
4. **Deploy Pipelines & DAGs:**
   ```bash
   python ml/forecast_pipeline.py
   gsutil cp forecast_pipeline.json gs://$BUCKET/pipelines/
   gsutil cp dags/store_pnl_daily.py dags/sql_anomalies.sql gs://$COMPOSER_DAGS_BUCKET/
   ```

## Production Hardening Checklist

* Replace `FLOAT64` currency columns in `sql/01_schema.sql` with `NUMERIC` or `BIGNUMERIC`.
* Switch `InMemorySessionService` in `app/main.py` to `VertexAiSessionService` before scaling Cloud Run beyond one instance.
* Automate `CREATE ROW ACCESS POLICY` generation (`sql/05_row_access.sql`) from `retail_gold.store_users` during user onboarding.
