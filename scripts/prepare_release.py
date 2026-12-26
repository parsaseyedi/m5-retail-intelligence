"""Generate release evidence from the persisted experiment; no data reload or model fitting."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import pandas as pd
from sqlalchemy import text
from m5_retail.database.connection import get_engine

ROOT = Path(__file__).resolve().parents[1]

def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)

def save(path, content):
    p = ROOT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and p.read_text(encoding='utf-8-sig').strip() != content.strip():
        backup = ROOT / 'artifacts' / 'release_backups' / path
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.exists():
            shutil.copy2(p, backup)
    p.write_text(content.rstrip()+'\n', encoding='utf-8')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment-id')
    args = parser.parse_args()
    engine = get_engine()
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            exp = conn.execute(text("SELECT experiment_id::text, ingestion_run_id::text, manifest, artifact_path FROM ml.forecast_experiment WHERE (CAST(:eid AS text) IS NULL OR experiment_id::text = :eid) ORDER BY persisted_at DESC LIMIT 1"), {'eid':args.experiment_id}).mappings().one()
            rows = pd.read_sql_query(text("SELECT r.model_name,r.fold,r.scope,r.cutoff_day,r.train_start_day,m.metric_name,m.metric_value FROM ml.forecast_run r JOIN ml.forecast_metric m USING(run_id) WHERE r.experiment_id=CAST(:eid AS uuid) AND m.segment_type='hierarchy' AND m.segment='overall' "), conn, params={'eid':exp['experiment_id']})
            audit = conn.execute(text("SELECT calendar_rows,series_rows,price_rows,sales_rows,source_sales_units,loaded_sales_units FROM raw.load_audit WHERE run_id=CAST(:rid AS uuid)"), {'rid':exp['ingestion_run_id']}).mappings().one()
            business = conn.execute(text("SELECT sum(units) AS units, sum(revenue_proxy) AS revenue, sum(unpriced_units) AS unpriced FROM analytics.mart_store_daily")).mappings().one()
    finally:
        engine.dispose()
    if audit['sales_rows'] != 59181090 or audit['source_sales_units'] != audit['loaded_sales_units'] or business['units'] != audit['loaded_sales_units']:
        raise RuntimeError('Release reconciliation failed')
    pivot = rows.pivot(index=['model_name','fold','scope','cutoff_day','train_start_day'],columns='metric_name',values='metric_value').reset_index()
    val = pivot[pivot.scope=='backtest'].groupby('model_name').agg(wrmsse=('wrmsse','mean'),sd=('wrmsse','std'),mae=('mae','mean'),rmse=('rmse','mean'),bias=('bias','mean'),folds=('fold','count')).sort_values('wrmsse')
    hold = pivot[pivot.scope=='holdout'].set_index('model_name').sort_values('wrmsse')
    winner = exp['manifest']['selected_lightgbm']
    baseline = val[~val.index.str.startswith('lightgbm')].iloc[0].wrmsse
    hbase = hold[~hold.index.str.startswith('lightgbm')].iloc[0].wrmsse
    if len(val)!=6 or not (val.folds==4).all() or len(hold)!=5 or winner not in hold.index:
        raise RuntimeError('Unexpected incomplete experiment')
    improvement = 100*(1-val.loc[winner,'wrmsse']/baseline)
    himprovement = 100*(1-hold.loc[winner,'wrmsse']/hbase)
    def table(frame, cols):
        header = '| Model | '+' | '.join(cols)+' |\n|---|'+'---:|'*len(cols)
        return header+'\n'+'\n'.join('| '+str(name)+' | '+' | '.join(f'{r[c]:.4f}' for c in cols)+' |' for name,r in frame.iterrows())
    result_dir=ROOT/'docs'/'results'; result_dir.mkdir(parents=True,exist_ok=True)
    val.to_csv(result_dir/'validation_summary.csv',float_format='%.8f')
    hold[['cutoff_day','wrmsse','strict_wrmsse','mae','rmse','bias']].to_csv(result_dir/'holdout_summary.csv',float_format='%.8f')
    # Copy only aggregate visual evidence; no row-level arrays or manifests.
    src=(ROOT/exp['artifact_path']).resolve()
    if not src.is_relative_to((ROOT/'artifacts'/'lightgbm').resolve()):
        raise RuntimeError('Unexpected artifact location')
    for name in ('model_comparison.png','model_by_fold.png'):
        if (src/name).is_file():
            shutil.copy2(src/name,result_dir/name)
    charts='\n'.join(f'![{name}](docs/results/{name})' for name in ('model_comparison.png','model_by_fold.png') if (result_dir/name).is_file())
    shots='\n'.join(f'![{name}](docs/screenshots/app/{name}.png)' for name in ('executive','demand','forecast','runs','quality') if (ROOT/'docs/screenshots/app'/f'{name}.png').is_file())
    if not shots: shots='Dashboard screenshots: capture using the [demo walkthrough](docs/demo.md). Aggregate model charts are included above.'
    plan_path=ROOT/'artifacts'/'engineering'/'query_plans.json'
    plans='Local query-plan timings have not been exported.'
    if plan_path.is_file():
        q=json.loads(plan_path.read_text(encoding='utf-8'))
        plans='\n'.join(f'- `{n}`: {q[n][0]["Execution Time"]:.3f} ms (one local EXPLAIN ANALYZE measurement, not a benchmark distribution).' for n in ('series_history','store_daily','forecast_monitoring') if n in q)
    metadata=exp['manifest']
    train_days=metadata.get('train_days','see manifest')
    sha=metadata.get('git_sha') or 'not recorded at training time'
    if sha!='not recorded at training time' and not re.fullmatch(r'[0-9a-f]{7,64}',str(sha)): raise RuntimeError('Unexpected training revision')
    readme = TEMPLATE.replace('@VALIDATION@',table(val,['wrmsse','sd','mae','rmse','bias'])).replace('@HOLDOUT@',table(hold,['wrmsse','strict_wrmsse','mae','rmse','bias'])).replace('@WINNER@',winner).replace('@IMPROVE@',f'{improvement:.2f}').replace('@HIMPROVE@',f'{himprovement:.2f}').replace('@UNITS@',f"{audit['loaded_sales_units']:,}").replace('@REVENUE@',f"{business['revenue']:,.2f}").replace('@UNPRICED@',f"{business['unpriced']:,}").replace('@CHARTS@',charts).replace('@SHOTS@',shots).replace('@PLANS@',plans).replace('@TRAIN_DAYS@',str(train_days)).replace('@SHA@',str(sha)).replace('@RUNTIME@',f"{metadata['duration_seconds']/60:.2f}" if 'duration_seconds' in metadata else 'not recorded')
    save('README.md',readme)
    print(f'Release metrics: {winner}; validation improvement {improvement:.2f}%; holdout improvement {himprovement:.2f}%')
    print('Release documentation generated. GitHub CI and release remain pending.')

TEMPLATE = r"""# M5 Retail Intelligence

End-to-end retail demand intelligence: PostgreSQL and dbt transform M5 historical sales into a tested analytical warehouse, SQL supplies cutoff-safe features, LightGBM forecasts demand, and Streamlit exposes persisted business and forecasting results.

![Architecture](docs/architecture.svg)

## Results at a glance

**@IMPROVE@% lower mean validation WRMSSE** than the strongest baseline over four 28-day folds; **@HIMPROVE@% lower WRMSSE** than the strongest baseline on the separate final holdout. Selected model: `@WINNER@`. These are forecast-error reductions, not realized financial savings.

@VALIDATION@

Final holdout (cutoff d_1913; d_1914–d_1941):

@HOLDOUT@

@CHARTS@

## Business problem and dataset

Retail planners need reliable demand estimates across items, stores and time. The M5 Accuracy competition dataset contains 3,049 items, 10 stores, 3 states, 30,490 item-store series, 59,181,090 observed daily sales rows, 6,841,121 weekly prices and 1,969 calendar dates. The observed period is d_1–d_1941; the last 28 calendar days have no observed target here. Total observed units: @UNITS@. Listed-price revenue proxy: $@REVENUE@. Sold units missing a matching price: @UNPRICED@. The proxy is not reported retailer revenue. See [data acquisition](data/README.md).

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

Four validation origins (1801, 1829, 1857, 1885) use identical 28-day horizons for four baselines and two global LightGBM configurations (Poisson and L2). Final selection is locked before evaluation at origin 1913. Label window: @TRAIN_DAYS@ days (0 denotes expanding); earlier history remains available for features and scoring. Recursive prediction updates demand history with forecasts, never future actuals. Prices are restricted to information available at cutoff. The evaluator implements M5-style RMSSE and dollar-weighted WRMSSE over all 12 levels / 42,840 series, with strict and fallback policies distinguished. Official scoring-code parity has not been independently established. Complete ML experiment runtime on the original machine: @RUNTIME@ minutes. Training revision: `@SHA@`.

## Business and model interpretation

Weekly seasonality makes Seasonal Naive-7 a strong validation benchmark; Poisson reduces the primary score and has low mean signed bias. L2 provides a useful alternative with different fold variability and RMSE. Compare results by hierarchy and horizon in the dashboard. The monthly demand series includes partial boundary months; do not interpret those as full-month collapses. Price/event relationships are associations, not causal estimates.

## Application

Five pages: Executive Overview, Demand Explorer, Forecast Quality, Model Runs and Data Quality. The app uses parameterized SQL, read-only transactions and caching. [Demo walkthrough](docs/demo.md).

@SHOTS@

## Quality, performance and reproducibility

Local Phase 10 was reported completed; remote GitHub Actions must be checked after publication. The fixture CI uses a separate PostgreSQL database, tiny synthetic records, Python unit tests, critical Ruff checks, dbt models/tests and integration tests. Full-M5 cardinality tests run locally rather than against the tiny fixture. See [engineering decision](docs/decisions/010-engineering.md). No claim of comprehensive style lint or independently measured speedup is made.

@PLANS@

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
"""

if __name__ == '__main__':
    main()
