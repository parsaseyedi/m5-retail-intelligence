# M5 Retail Intelligence
![CI](https://github.com/parsaseyedi/m5-retail-intelligence/actions/workflows/ci.yml/badge.svg)

End-to-end retail demand intelligence: PostgreSQL and dbt transform M5 historical sales into a tested analytical warehouse, SQL supplies cutoff-safe features, LightGBM forecasts demand, and Streamlit exposes persisted business and forecasting results.

![Architecture](docs/architecture.svg)

## Results at a glance

**26.18% lower mean validation WRMSSE** than the strongest baseline over four 28-day folds; **18.37% lower WRMSSE** than the strongest baseline on the separate final holdout. Selected model: `lightgbm_poisson`. These are forecast-error reductions, not realized financial savings.

| Model | wrmsse | sd | mae | rmse | bias |
|---|---:|---:|---:|---:|---:|
| lightgbm_poisson | 0.7280 | 0.0543 | 1.0161 | 2.3382 | -0.0071 |
| lightgbm_l2 | 0.7324 | 0.0240 | 1.0333 | 2.2933 | 0.0437 |
| seasonal_naive_7 | 0.9862 | 0.1009 | 1.2120 | 2.8556 | -0.0777 |
| seasonal_naive_28 | 0.9986 | 0.2653 | 1.2486 | 2.9700 | -0.0515 |
| recent_mean_28 | 1.1108 | 0.0552 | 1.0338 | 2.3405 | -0.0515 |
| naive_1 | 1.5753 | 0.1452 | 1.3526 | 3.2013 | 0.2224 |

Final holdout (cutoff d_1913; d_1914–d_1941):

| Model | wrmsse | strict_wrmsse | mae | rmse | bias |
|---|---:|---:|---:|---:|---:|
| lightgbm_poisson | 0.6838 | 0.6838 | 1.0426 | 2.2056 | -0.0178 |
| seasonal_naive_28 | 0.8377 | 0.8377 | 1.2840 | 2.8292 | -0.0564 |
| seasonal_naive_7 | 0.8697 | 0.8697 | 1.2440 | 2.6769 | -0.1062 |
| recent_mean_28 | 1.0823 | 1.0823 | 1.0657 | 2.2430 | -0.0564 |
| naive_1 | 1.4639 | 1.4639 | 1.3730 | 2.8936 | 0.1903 |

![model_comparison.png](docs/results/model_comparison.png)
![model_by_fold.png](docs/results/model_by_fold.png)

## Business problem and dataset

Retail planners need reliable demand estimates across items, stores and time. The M5 Accuracy competition dataset contains 3,049 items, 10 stores, 3 states, 30,490 item-store series, 59,181,090 observed daily sales rows, 6,841,121 weekly prices and 1,969 calendar dates. The observed period is d_1–d_1941; the last 28 calendar days have no observed target here. Total observed units: 66,927,173. Listed-price revenue proxy: $191,577,546.04. Sold units missing a matching price: 0. The proxy is not reported retailer revenue. See [data acquisition](data/README.md).

## Architecture and data model

Python streams raw CSV files via PostgreSQL COPY inside a validated transaction. Compact series/day keys preserve all observations including zeros. dbt owns staging, dimensions, facts, intermediate models, analytical marts and the SQL feature layer. The two large fact models are views to avoid unnecessary physical duplication. The ML schema stores experiment metadata, runs, predictions and metrics; the application reads curated database relations.

![Logical ERD](docs/erd.svg)

| Relation | Grain |
|---|---|
| `core.dim_date` | calendar day |
| `core.dim_product` | item |
| `core.dim_store` | store |
| `core.dim_series` | item-store |
| `core.fact_daily_sales` | series-day |
| `core.fact_weekly_price` | series-week |
| `ml.forecast_run` | experiment-model-fold |
| `ml.forecast_prediction` | run-series-forecast day |
| `ml.forecast_metric` | run-segment type-segment-metric |

SQL includes window functions, rolling frames ending one day before the target, conditional aggregation, price/calendar enrichment, reconciliation and six analytical marts. See [design decisions](docs/decisions/) and [analytical findings](docs/analytics_findings.md).

## Forecasting methodology

Four validation origins (1801, 1829, 1857, 1885) use identical 28-day horizons for four baselines and two global LightGBM configurations (Poisson and L2). Final selection is locked before evaluation at origin 1913. Label window: 180 days (0 denotes expanding); earlier history remains available for features and scoring. Recursive prediction updates demand history with forecasts, never future actuals. Prices are restricted to information available at cutoff. The evaluator implements M5-style RMSSE and dollar-weighted WRMSSE over all 12 levels / 42,840 series, with strict and fallback policies distinguished. Official scoring-code parity has not been independently established. Complete ML experiment runtime on the original machine: 228.98 minutes. Training revision: `not recorded at training time`.

## Business and model interpretation

Weekly seasonality makes Seasonal Naive-7 a strong validation benchmark; Poisson reduces the primary score and has low mean signed bias. L2 provides a useful alternative with different fold variability and RMSE. Compare results by hierarchy and horizon in the dashboard. The monthly demand series includes partial boundary months; do not interpret those as full-month collapses. Price/event relationships are associations, not causal estimates.

## Application

Five pages: Executive Overview, Demand Explorer, Forecast Quality, Model Runs and Data Quality. The app uses parameterized SQL, read-only transactions and caching. [Demo walkthrough](docs/demo.md).

![executive](docs/screenshots/app/executive.png)
![demand](docs/screenshots/app/demand.png)
![forecast](docs/screenshots/app/forecast.png)
![runs](docs/screenshots/app/runs.png)
![quality](docs/screenshots/app/quality.png)

## Quality, Performance and Reproducibility

The project includes automated quality checks through GitHub Actions. The CI pipeline builds the Linux Docker image and uses an isolated PostgreSQL database with synthetic fixtures to execute Python unit tests, critical Ruff checks, dbt transformations, data validation tests and database integration tests.

All release-time CI workflows passed successfully. Full-dataset cardinality and reconciliation checks are performed separately on the original M5 dataset.

Further details are documented in the [engineering design decisions](docs/decisions/010-engineering.md).

### Query Performance

Selected analytical queries were evaluated locally using PostgreSQL's `EXPLAIN ANALYZE`.

| Query | Execution Time |
|---|---:|
| Series History | 4.849 ms |
| Store Daily | 1.270 ms |
| Forecast Monitoring | 0.674 ms |

These measurements represent individual local executions rather than comprehensive performance benchmarks. Results may vary depending on hardware, database configuration and caching conditions..

## Run locally from a fresh clone

Requires Docker with Compose, Python 3.12 and adequate disk/RAM (75–100 GiB free planning budget for the full workflow). On Windows, from the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock.txt
python -m pip install -e ".[dev]"
if (-not (Test-Path .env)) {
    $password = [guid]::NewGuid().ToString('N')
    (Get-Content .env.example -Raw).Replace('change_me_local',$password) | Set-Content -Encoding ascii .env
}
docker compose up -d --wait postgres
python scripts/check_connection.py
```

Download and extract the source files as described in `data/README.md`. Run these once, in order (stop on any error):

```powershell
python scripts/audit_sources.py
python -m m5_retail.ingestion.load_m5
python scripts/run_dbt_stage.py warehouse
python scripts/run_dbt_stage.py analytics
python scripts/report_analytics.py
python scripts/run_dbt_stage.py features
python scripts/validate_features.py
python scripts/run_baselines.py
python scripts/run_lightgbm.py --train-days 180
python scripts/persist_forecasts.py
python scripts/build_monitoring.py
python scripts/verify_production.py
```

Use the recorded training label window above if it differs from 180. Do not rerun training to tune against the already-seen holdout. Do not use `--replace` or `down -v` on an existing database unless deliberately replacing it. Launch the local application with `python -m streamlit run app/Home.py`, or the container app with `docker compose -f compose.yaml -f compose.stack.yaml up -d --build --wait app` (http://localhost:8502). Stop with `docker compose -f compose.yaml -f compose.stack.yaml stop app`.

### Fixture tests without M5 data

```powershell
docker compose -p m5-ci-review -f compose.ci.yaml build quality
docker compose -p m5-ci-review -f compose.ci.yaml up -d --wait postgres
docker compose -p m5-ci-review -f compose.ci.yaml run --rm --no-deps quality
docker compose -p m5-ci-review -f compose.ci.yaml down --remove-orphans
```

GitHub Actions uses the same isolated fixture. Windows and Linux dependency locks are separate. Docker base image tags and apt dependencies are not digest pinned. The fixture is a test dataset, not a full dashboard demo.

## Repository structure

`src/` Python modules; `dbt/` SQL and data tests; `scripts/` orchestration; `app/` Streamlit; `tests/` Python tests; `ci/` fixture CI; `data/fixtures/` synthetic data; `docs/` architecture, decisions and aggregate evidence. Raw data and large generated artifacts remain local.

## Limitations and future work

Historical retail sales are a proxy for demand and may be censored by unavailable inventory. The capped-history model trades older labels for computational feasibility. Unknown future prices are not leaked; the conservative price policy can cause train/inference shift. Recursive forecasting can compound errors; fractional predicted demand requires approximations for zero-rate and recency features. No prediction intervals, live future production forecast, inventory optimization or causal price inference are claimed. Further work: independently verify official metric parity, test longer training windows using new evaluation periods, add uncertainty intervals, scheduled ingestion and retraining, and production monitoring. See [design decisions](docs/decisions/).

Data access and redistribution remain subject to the M5 competition terms; any code license does not grant rights to the data.
