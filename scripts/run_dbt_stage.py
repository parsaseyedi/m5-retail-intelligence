"""Rebuild each dependency layer without referencing not-yet-created forecast tables."""
import os
import sys
import subprocess
from pathlib import Path
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parents[1]
STAGES={
    'warehouse':['path:models/staging','path:models/core','assert_daily_fact_integrity','assert_dimension_coverage','assert_weekly_fact_integrity'],
    'analytics':['path:models/intermediate','path:models/marts','assert_analytics_integrity'],
    'features':['path:models/ml','assert_m5_feature_window_fixture'],
}

def main():
    stage=sys.argv[1]
    load_dotenv(ROOT/'.env')
    env=os.environ.copy()
    env['DBT_ENV_SECRET_POSTGRES_PASSWORD']=env.pop('POSTGRES_PASSWORD')
    profile=ROOT/'dbt'/'profiles.yml'
    if not profile.exists():
        profile.write_text((ROOT/'dbt'/'profiles.example.yml').read_text(encoding='utf-8'),encoding='utf-8')
    selected=STAGES[stage]
    exclude=['mart_forecast_monitoring','assert_forecast_monitoring'] if stage=='analytics' else []
    dbt=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt')
    args=[str(dbt),'build','--project-dir','dbt','--profiles-dir','dbt','--indirect-selection','cautious','--select',*selected]
    if exclude:
        args+=['--exclude',*exclude]
    subprocess.run(args,cwd=ROOT,env=env,check=True)

if __name__=='__main__':
    main()
