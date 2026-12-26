import math
import plotly.express as px
import streamlit as st
from ui_common import page, query, experiment, runs, number, export

page('Forecast Quality', 'Persisted 28-day forecasts | Historical evaluation, not live future predictions')
eid=experiment()
scope=st.sidebar.radio('Evaluation scope',['backtest','holdout'])
r=runs(eid,scope)
if r.empty:
    st.warning('No runs for this scope.'); st.stop()
fold=st.sidebar.selectbox('Fold',r.fold.unique().tolist())
r=r[r.fold==fold]
model=st.sidebar.selectbox('Model',r.model_name.tolist())
run=r[r.model_name==model].iloc[0]
params={'rid':run.run_id}
metrics=query('''select segment,metric_name,metric_value from ml.forecast_metric
    where run_id=cast(:rid as uuid) and segment_type='hierarchy' ''',params)
wide=metrics.pivot(index='segment',columns='metric_name',values='metric_value')
if 'overall' not in wide.index:
    st.error('Overall metrics missing.'); st.stop()
all_metrics=wide.loc['overall']
cols=st.columns(3)
cols[0].metric('Overall WRMSSE',number(all_metrics.get('wrmsse',float('nan')),4))
cols[1].metric('Strict WRMSSE',number(all_metrics.get('strict_wrmsse',float('nan')),4))
cols[2].metric('Cutoff',str(run.training_cutoff))
st.caption('WRMSSE is a full-hierarchy score for this run, independent of the store/category filters below.')
store=st.sidebar.selectbox('Store',['All']+query('select store_id from core.dim_store order by store_id').store_id.tolist())
cat=st.sidebar.selectbox('Category',['All']+query('select distinct cat_id from core.dim_product order by cat_id').cat_id.tolist())
p={**params,'store':store,'cat':cat}
mon=query('''select forecast_date,horizon_day,store_id,cat_id,n_observations,actual_units,predicted_units,
    absolute_error_sum,squared_error_sum,signed_error_sum from analytics.mart_forecast_monitoring
    where run_id=cast(:rid as uuid) and (:store='All' or store_id=:store) and (:cat='All' or cat_id=:cat)
    order by horizon_day,store_id,cat_id''',p)
if mon.empty:
    st.warning('No monitoring data for selection.'); st.stop()
n=mon.n_observations.sum()
cols=st.columns(4)
cols[0].metric('Filtered MAE',number(mon.absolute_error_sum.sum()/n,4))
cols[1].metric('Filtered RMSE',number(math.sqrt(mon.squared_error_sum.sum()/n),4))
cols[2].metric('Filtered bias',number(mon.signed_error_sum.sum()/n,4))
cols[3].metric('Observations',number(n))
cols_sum=['n_observations','actual_units','predicted_units','absolute_error_sum','squared_error_sum','signed_error_sum']
daily=mon.groupby(['forecast_date','horizon_day'],as_index=False)[cols_sum].sum()
daily['mae']=daily.absolute_error_sum/daily.n_observations
daily['bias']=daily.signed_error_sum/daily.n_observations
st.plotly_chart(px.line(daily,x='forecast_date',y=['actual_units','predicted_units'],markers=True,title='Actual vs forecast demand'),use_container_width=True)
a,b=st.columns(2)
a.plotly_chart(px.line(daily,x='horizon_day',y='mae',markers=True,title='Bottom-level MAE by horizon'),use_container_width=True)
b.plotly_chart(px.bar(daily,x='horizon_day',y='bias',title='Bias by horizon (forecast − actual)'),use_container_width=True)
seg=mon.groupby(['store_id','cat_id'],as_index=False)[cols_sum].sum()
seg['mae']=seg.absolute_error_sum/seg.n_observations
seg['rmse']=(seg.squared_error_sum/seg.n_observations)**.5
seg['bias']=seg.signed_error_sum/seg.n_observations
st.plotly_chart(px.density_heatmap(seg,x='cat_id',y='store_id',z='bias',histfunc='avg',color_continuous_scale='RdBu',color_continuous_midpoint=0,title='Store/category signed error'),use_container_width=True)
st.subheader('Full hierarchy metrics (unfiltered)')
st.dataframe(wide.reset_index(),hide_index=True,use_container_width=True)
export(daily,'forecast_by_day')
