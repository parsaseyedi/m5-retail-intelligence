"""Build Phase 4 dbt models, validate and produce historical business reporting."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from m5_retail.database.connection import get_engine

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt"


def main():
    started = time.perf_counter()
    load_dotenv(ROOT / ".env")
    env = os.environ.copy()
    env["DBT_ENV_SECRET_POSTGRES_PASSWORD"] = env.pop("POSTGRES_PASSWORD")
    dbt = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
    executable = str(dbt) if dbt.is_file() else shutil.which("dbt")
    if not executable:
        raise RuntimeError("dbt CLI not found.")
    engine = get_engine()
    try:
        with engine.connect() as conn:
            audit = conn.execute(text("""
                select sales_rows, source_sales_units from raw.load_audit
                order by completed_at desc limit 1
            """)).one()
            if audit[0] != 59181090:
                raise RuntimeError("Full source ingestion not confirmed.")
            conn.execute(text("select series_id from core.fact_daily_sales limit 1"))
    finally:
        engine.dispose()
    selected = ["path:models/intermediate", "path:models/marts"]
    for args in (["run", "--select", *selected],
                 ["test", "--select", *selected, "assert_analytics_integrity"],
                 ["docs", "generate"]):
        print("\n=== dbt " + " ".join(args) + " ===", flush=True)
        subprocess.run([executable, *args, "--project-dir", str(DBT),
                        "--profiles-dir", str(DBT)], env=env, cwd=DBT, check=True)
    subprocess.run([sys.executable, str(ROOT / "scripts/report_analytics.py")],
                   cwd=ROOT, check=True)
    engine = get_engine()
    try:
        with engine.connect() as conn:
            print("\nAnalytics physical table and index sizes:")
            for name, size in conn.execute(text("""
                select relname, pg_size_pretty(pg_total_relation_size(relid))
                from pg_statio_user_tables where schemaname = 'analytics'
                order by pg_total_relation_size(relid) desc
            """)):
                print(f"{name}: {size}")
    finally:
        engine.dispose()
    print(f"\nElapsed: {(time.perf_counter() - started)/60:.2f} minutes")
    print("PHASE 4 HISTORICAL ANALYTICS COMPLETED SUCCESSFULLY")
    print("Forecast monitoring remains deferred until persisted forecasts exist.")


if __name__ == "__main__":
    main()
