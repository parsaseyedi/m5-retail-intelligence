"""Read-only full-data checks, query-plan evidence and dashboard smoke tests."""
import os
import subprocess
import sys
import json
from pathlib import Path
from sqlalchemy import text
from m5_retail.database.connection import get_engine

ROOT=Path(__file__).resolve().parents[1]

def main():
    env=os.environ.copy()
    env['DBT_ENV_SECRET_POSTGRES_PASSWORD']=env.pop('POSTGRES_PASSWORD')
    profile=ROOT/'dbt'/'profiles.yml'
    if not profile.exists():
        profile.write_text((ROOT/'dbt'/'profiles.example.yml').read_text(encoding='utf-8'),encoding='utf-8')
    dbt=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt')
    subprocess.run([str(dbt),'test','--project-dir','dbt','--profiles-dir','dbt'],cwd=ROOT,env=env,check=True)
    subprocess.run([sys.executable,'scripts/check_app.py'],cwd=ROOT,check=True)
    engine=get_engine()
    output={}
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            plans={
                'series_history': 'select day_num,units_sold from raw.sales_long where series_id=100 order by day_num',
                'store_daily': "select sales_date,units from analytics.mart_store_daily where store_id='CA_1' and sales_date between date '2016-01-01' and date '2016-04-30' order by sales_date",
                'forecast_monitoring': 'select * from analytics.mart_forecast_monitoring where run_id=(select run_id from ml.forecast_run order by run_id limit 1) order by horizon_day',
            }
            for name,query in plans.items():
                plan=conn.execute(text('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+query)).scalar_one()
                output[name]=plan
                print(name,'execution ms:',plan[0]['Execution Time'])
            indexes=conn.execute(text("select schemaname,tablename,indexname,indexdef from pg_indexes where schemaname in ('raw','core','analytics','ml') order by 1,2,3")).mappings().all()
            output['indexes']=[dict(x) for x in indexes]
            output['relation_sizes']=[dict(x) for x in conn.execute(text("select schemaname,relname,pg_total_relation_size(relid) as bytes from pg_statio_user_tables where schemaname in ('raw','core','analytics','ml') order by bytes desc")).mappings()]
    finally:
        engine.dispose()
    out=ROOT/'artifacts'/'engineering'; out.mkdir(parents=True,exist_ok=True)
    (out/'query_plans.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    print('FULL-DATA DBT TESTS, APP SMOKE AND QUERY PLANS PASSED')

if __name__=='__main__':
    main()
