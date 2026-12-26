"""Run integration tests only against a fresh, explicitly isolated synthetic DB."""
import os
import subprocess
import sys
from pathlib import Path
from m5_retail.database.connection import get_engine
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]

def run(*args, env=None):
    subprocess.run(args, cwd=ROOT, env=env, check=True)

def main():
    if os.environ.get('M5_FIXTURE_TEST') != '1' or os.environ.get('POSTGRES_DB') != 'm5_ci':
        raise RuntimeError('Fixture execution requires the isolated m5_ci database.')
    engine = get_engine()
    try:
        with engine.begin() as conn:
            if conn.execute(text('select current_database()')).scalar_one() != 'm5_ci':
                raise RuntimeError('Refusing to seed a non-fixture database.')
            if conn.execute(text("select to_regnamespace('raw') is not null")).scalar_one():
                raise RuntimeError('Fixture database is not fresh.')
            for path in ('src/m5_retail/ingestion/schema.sql','data/fixtures/seed.sql',
                         'scripts/forecast_schema.sql','data/fixtures/forecast.sql'):
                conn.exec_driver_sql((ROOT/path).read_text(encoding='utf-8'), execution_options={'no_parameters': True})
    finally:
        engine.dispose()
    run(sys.executable,'-m','ruff','check','--select','E9,F63,F7,F82','src','scripts','app','tests')
    run(sys.executable,'-m','pytest','-q','tests/unit')
    env = os.environ.copy()
    env['DBT_ENV_SECRET_POSTGRES_PASSWORD'] = env.pop('POSTGRES_PASSWORD')
    # Full competition cardinality tests remain unchanged and run on the actual local data.
    exclude = ['assert_analytics_integrity','assert_daily_fact_integrity','assert_dimension_coverage',
               'assert_forecast_monitoring','assert_weekly_fact_integrity']
    run('dbt','build','--project-dir','dbt','--profiles-dir','ci','--target','ci',
        '--exclude',*exclude,env=env)
    run(sys.executable,'-m','pytest','-q','tests/integration')
    print('FIXTURE CI PASSED',flush=True)

if __name__ == '__main__':
    main()
