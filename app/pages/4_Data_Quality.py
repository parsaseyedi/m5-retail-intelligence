import streamlit as st
from ui_common import page, query, number, export

page('Data Quality', 'Ingestion reconciliation, monitoring coverage and PostgreSQL storage')
audit=query('''select run_id::text as run_id, started_at, completed_at,calendar_rows,series_rows,price_rows,
    sales_rows,source_sales_units,loaded_sales_units,duration_seconds from raw.load_audit order by completed_at desc''')
if audit.empty:
    st.warning('No ingestion audits found.'); st.stop()
a=audit.iloc[0]
checks=[('Calendar rows',int(a.calendar_rows),1969),('Product-store series',int(a.series_rows),30490),('Price rows',int(a.price_rows),6841121),('Sales rows',int(a.sales_rows),59181090),('Unit reconciliation',int(a.loaded_sales_units),int(a.source_sales_units))]
for label,actual,expected in checks:
    st.write(f'{"PASS" if actual==expected else "FAIL"} | {label}: {number(actual)} / {number(expected)}')
st.caption('These checks describe the latest committed ingestion audit, not a new scan of raw data.')
current=query('''select sum(units) as units,sum(observations) as observations,
    sum(unpriced_units) as unpriced_units from analytics.mart_store_daily''').iloc[0]
consistent=int(current.units)==int(a.loaded_sales_units) and int(current.observations)==int(a.sales_rows)
(st.success if consistent else st.error)('Store mart reconciles to latest ingestion audit.' if consistent else 'Store mart does not reconcile to latest ingestion audit.')
st.metric('Units without listed price',number(current.unpriced_units))
st.subheader('Forecast monitoring coverage')
coverage=query('''select r.experiment_id::text as experiment_id,r.model_name,r.fold,
    count(m.run_id) as monitoring_cells,coalesce(sum(m.n_observations),0) as observations
    from ml.forecast_run r join ml.forecast_experiment e using(experiment_id)
    left join analytics.mart_forecast_monitoring m using(run_id)
    where e.ingestion_run_id=cast(:id as uuid) group by 1,2,3 order by 1,2,3''',{'id':a.run_id})
coverage['complete']=(coverage.monitoring_cells==840)&(coverage.observations==853720)
if coverage.empty:
    st.warning('No forecast monitoring records match latest ingestion.')
else:
    (st.success if coverage.complete.all() else st.error)(f'{int(coverage.complete.sum())} / {len(coverage)} runs have complete monitoring coverage.')
st.dataframe(coverage,hide_index=True,use_container_width=True)
st.subheader('Database footprint')
size=query('''select schemaname,relname,pg_total_relation_size(relid) as bytes,
    pg_size_pretty(pg_total_relation_size(relid)) as total_size from pg_statio_user_tables
    where schemaname in ('raw','staging','core','analytics','ml') order by bytes desc''')
st.metric('Physical relation sizes',number(size.bytes.sum()/1024**3,2)+' GiB')
st.dataframe(size.drop(columns=['bytes']),hide_index=True,use_container_width=True)
with st.expander('Ingestion audit history'):
    st.dataframe(audit,hide_index=True,use_container_width=True)
export(audit,'ingestion_audit')
