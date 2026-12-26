"""Build forecast monitoring from validated predictions and print real experiment scores."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text
from m5_retail.config import PROJECT_ROOT
from m5_retail.database.connection import get_engine


def main():
    dbt = PROJECT_ROOT/'dbt'
    exe = Path(sys.executable).with_name('dbt.exe' if os.name == 'nt' else 'dbt')
    executable = str(exe) if exe.is_file() else shutil.which('dbt')
    if not executable:
        raise RuntimeError('dbt CLI not found')
    env = os.environ.copy()
    env['DBT_ENV_SECRET_POSTGRES_PASSWORD'] = env.pop('POSTGRES_PASSWORD')
    for args in (['run','--select','mart_forecast_monitoring'],
                 ['test','--select','mart_forecast_monitoring','assert_forecast_monitoring'],
                 ['docs','generate','--no-compile']):
        subprocess.run([executable,*args,'--project-dir',str(dbt),'--profiles-dir',str(dbt)],
                       cwd=dbt,env=env,check=True)
    engine = get_engine()
    try:
        with engine.connect() as conn:
            print('\nPersisted experiments:')
            for row in conn.execute(text('''select e.experiment_id, e.manifest->>'selected_lightgbm',
                e.manifest->>'selected_overall', count(*) from ml.forecast_experiment e
                join ml.forecast_run r using(experiment_id) group by 1,2,3 order by 1''')):
                print(*row,sep=' | ')
            print('\nMean WRMSSE by experiment, scope, and model:')
            for row in conn.execute(text('''select r.experiment_id,r.scope,r.model_name,
                count(*),round(avg(m.metric_value)::numeric,6) from ml.forecast_run r
                join ml.forecast_metric m using(run_id)
                where m.segment_type='hierarchy' and m.segment='overall' and m.metric_name='wrmsse'
                group by 1,2,3 order by 1,2,5''')):
                print(*row,sep=' | ')
            print('\nStorage:')
            for row in conn.execute(text("""select schemaname,relname,pg_size_pretty(pg_total_relation_size(relid))
                from pg_statio_user_tables where (schemaname='ml' and relname like 'forecast_%')
                or (schemaname='analytics' and relname='mart_forecast_monitoring') order by 1,2""")):
                print(*row,sep=' | ')
            print('Monitoring rows:',conn.execute(text('select count(*) from analytics.mart_forecast_monitoring')).scalar_one())
    finally:
        engine.dispose()
    print('\nPHASE 8 FORECAST PERSISTENCE AND MONITORING COMPLETED SUCCESSFULLY')


if __name__ == '__main__':
    main()
