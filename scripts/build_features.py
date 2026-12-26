"""Build and validate the SQL feature layer without materializing the full history."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt"


def main():
    load_dotenv(ROOT / ".env")
    env = os.environ.copy()
    env["DBT_ENV_SECRET_POSTGRES_PASSWORD"] = env.pop("POSTGRES_PASSWORD")
    dbt = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
    executable = str(dbt) if dbt.is_file() else shutil.which("dbt")
    if not executable:
        raise RuntimeError("dbt CLI not found.")
    for args in (["run", "--select", "int_forecast_calendar", "int_forecast_series", "fct_forecast_features"],
                 ["test", "--select", "int_forecast_calendar", "int_forecast_series", "assert_m5_feature_window_fixture"],
                 ["docs", "generate", "--no-compile"]):
        subprocess.run([executable, *args, "--project-dir", str(DBT), "--profiles-dir", str(DBT)],
                       cwd=DBT, env=env, check=True)
    subprocess.run([sys.executable, str(ROOT / "scripts/validate_features.py")], cwd=ROOT, check=True)
    print("PHASE 5 FEATURE LAYER COMPLETED SUCCESSFULLY")
    print("Full-history SQL feature view built; synthetic and real-series checks passed.")
    print("No full-history feature table or forecast has been materialized.")


if __name__ == "__main__":
    main()
