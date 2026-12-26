"""Build and validate the dbt warehouse using local .env credentials."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from m5_retail.database.connection import get_engine

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt"


def main():
    load_dotenv(ROOT / ".env")
    required = ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD")
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise RuntimeError(f"Missing environment variables: {', '.join(missing)}")
    env = os.environ.copy()
    env["DBT_ENV_SECRET_POSTGRES_PASSWORD"] = env["POSTGRES_PASSWORD"]
    env.pop("POSTGRES_PASSWORD", None)
    dbt = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
    executable = str(dbt) if dbt.is_file() else shutil.which("dbt")
    if not executable:
        raise RuntimeError("dbt CLI not found in the project virtual environment.")
    profile = DBT / "profiles.yml"
    if not profile.exists():
        shutil.copyfile(DBT / "profiles.example.yml", profile)
    engine = get_engine()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                select sales_rows, price_rows from raw.load_audit
                order by completed_at desc limit 1
            """)).one()
            if tuple(result) != (59181090, 6841121):
                raise RuntimeError("Raw ingestion audit does not match expected full dataset.")
    finally:
        engine.dispose()
    print("Raw ingestion audit verified.", flush=True)
    for action in ("debug", "run", "test", "docs generate"):
        print(f"\n=== dbt {action} ===", flush=True)
        subprocess.run(
            [executable, *action.split(), "--project-dir", str(DBT), "--profiles-dir", str(DBT)],
            env=env, cwd=DBT, check=True,
        )
    engine = get_engine()
    try:
        with engine.connect() as conn:
            print("\nWarehouse relations:")
            rows = conn.execute(text("""
                select table_schema, table_name, table_type
                from information_schema.tables
                where table_schema in ('staging', 'core')
                order by table_schema, table_name
            """))
            for row in rows:
                print(f"{row[0]}.{row[1]} | {row[2]}")
            print("\nCore physical table and index sizes:")
            rows = conn.execute(text("""
                select relname, pg_size_pretty(pg_total_relation_size(relid))
                from pg_statio_user_tables where schemaname = 'core'
                order by pg_total_relation_size(relid) desc
            """))
            for name, size in rows:
                print(f"{name}: {size}")
    finally:
        engine.dispose()
    print("\nWAREHOUSE BUILD AND DATA TESTS COMPLETED SUCCESSFULLY")


if __name__ == "__main__":
    main()
