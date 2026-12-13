PROJECT_ID ?= $(shell gcloud config get-value project)

.PHONY: setup-bq sample-data ml test eval run-local serve

setup-bq:
	@for f in sql/01_schema.sql sql/02_pnl_views.sql; do PROJECT_ID=$(PROJECT_ID) envsubst < $$f | bq query --use_legacy_sql=false; done

sample-data:
	python data_generator/generate_sample_data.py

ml:
	PROJECT_ID=$(PROJECT_ID) envsubst < sql/03_expense_anomalies.sql | bq query --use_legacy_sql=false
	PROJECT_ID=$(PROJECT_ID) envsubst < sql/04_forecast.sql | bq query --use_legacy_sql=false

test:
	PYTHONPATH=. pytest -q

eval:
	DEV_MODE=true PYTHONPATH=. python eval/run_eval.py manager1@example.com

run-local:
	adk web

serve:
	uvicorn app.main:app --reload --port 8080
