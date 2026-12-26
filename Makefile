PYTHON ?= python
STACK = docker compose -f compose.yaml -f compose.stack.yaml
.PHONY: up load dbt-build analyze backtest train-final forecast test app down ci
up:
	$(STACK) up -d --wait postgres
load:
	$(PYTHON) -m m5_retail.ingestion.load_m5
# Run only after ingestion; the selectors avoid forecast sources before persistence.
dbt-build:
	$(PYTHON) scripts/run_dbt_stage.py warehouse
analyze:
	$(PYTHON) scripts/run_dbt_stage.py analytics
	$(PYTHON) scripts/report_analytics.py
	$(PYTHON) scripts/run_dbt_stage.py features
	$(PYTHON) scripts/validate_features.py
backtest:
	$(PYTHON) scripts/run_baselines.py
# Existing ML runner performs selection and final fit together; this command includes backtests.
train-final:
	$(PYTHON) scripts/run_lightgbm.py
forecast:
	$(PYTHON) scripts/persist_forecasts.py
	$(PYTHON) scripts/build_monitoring.py
test:
	$(PYTHON) -m pytest -q tests/unit
	$(PYTHON) scripts/verify_production.py
app:
	$(STACK) up -d --build --wait app
ci:
	set -e; trap 'docker compose -p m5-ci-make -f compose.ci.yaml down --remove-orphans' EXIT; docker compose -p m5-ci-make -f compose.ci.yaml up -d --wait postgres; docker compose -p m5-ci-make -f compose.ci.yaml run --rm --build quality
down:
	$(STACK) down
