import os
import math
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from m5_retail.database.connection import get_engine

pytestmark = pytest.mark.skipif(os.environ.get('M5_FIXTURE_TEST') != '1',
                                reason='Only run on isolated synthetic database')

@pytest.fixture(scope='module')
def engine():
    assert os.environ.get('POSTGRES_DB') == 'm5_ci'
    e = get_engine()
    with e.connect() as c:
        assert c.execute(text('select current_database()')).scalar_one() == 'm5_ci'
    yield e
    e.dispose()

def test_warehouse_grain_and_reconciliation(engine):
    with engine.connect() as c:
        for table,n in [('core.dim_date',140),('core.dim_series',2),('core.dim_product',2),
                        ('core.dim_store',2),('core.fact_daily_sales',224),('core.fact_weekly_price',40)]:
            assert c.execute(text(f'select count(*) from {table}')).scalar_one() == n
        row=c.execute(text('select sum(units),sum(observations),sum(unpriced_units) from analytics.mart_store_daily')).one()
        audit=c.execute(text('select loaded_sales_units,sales_rows from raw.load_audit')).one()
        assert tuple(row)==(*audit,0)
        assert c.execute(text('select sum(units) from analytics.mart_category_daily')).scalar_one()==audit[0]
        assert c.execute(text('select count(*) from analytics.mart_event_impact where matched_days=event_days')).scalar_one()==2

def test_sql_features(engine):
    with engine.connect() as c:
        row=c.execute(text('select lag_1,rolling_mean_7,known_price,target_week_price from ml.fct_forecast_features where series_id=1 and day_num=8')).one()
        assert row[0]==3
        assert math.isclose(row[1],sum((d+1)%5 for d in range(1,8))/7)
        assert row[2] is not None and row[3] is None

def test_forecast_monitoring_and_duplicate_protection(engine):
    with engine.begin() as c:
        rows=c.execute(text("""
            select run_id,sum(n_observations),min(horizon_day),max(horizon_day),
             sum(absolute_error_sum)/sum(n_observations),
             sqrt(sum(squared_error_sum)/sum(n_observations)),sum(signed_error_sum)/sum(n_observations)
            from analytics.mart_forecast_monitoring group by run_id
        """)).all()
        assert len(rows)==2
        for row in rows:
            assert tuple(row[1:])==(56,1,28,1,1,1)
        with pytest.raises(IntegrityError):
            with c.begin_nested():
                c.execute(text('insert into ml.forecast_prediction select * from ml.forecast_prediction limit 1'))
        assert c.execute(text('select count(*) from ml.forecast_prediction')).scalar_one()==112

def test_actual_copy_loader_and_rollback(engine, tmp_path, monkeypatch):
    import csv
    from m5_retail.ingestion import load_m5
    monkeypatch.setattr(load_m5,'RAW_DATA_DIR',tmp_path)
    monkeypatch.setattr(load_m5,'N_SERIES',2)
    monkeypatch.setattr(load_m5,'N_DAYS',3)
    header=load_m5.SALES_HEADER[:6]+['d_1','d_2','d_3']
    monkeypatch.setattr(load_m5,'SALES_HEADER',header)
    with (tmp_path/'sales_train_evaluation.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f)
        writer.writerow(header)
        writer.writerow(['food_CA_1','FOODS_1_001','FOODS_1','FOODS','CA_1','CA',0,2,3])
        writer.writerow(['hobby_TX_1','HOBBIES_1_001','HOBBIES_1','HOBBIES','TX_1','TX',4,0,1])
    conn=engine.raw_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('truncate raw.sales_long, raw.sales_series')
            assert load_m5.load_sales(cur,batch_size=1)==10
            cur.execute('select count(*),sum(units_sold),count(*) filter (where units_sold=0) from raw.sales_long')
            assert cur.fetchone()==(6,10,2)
    finally:
        conn.rollback()
        conn.close()
    with engine.connect() as c:
        assert c.execute(text('select count(*) from raw.sales_long')).scalar_one()==224
