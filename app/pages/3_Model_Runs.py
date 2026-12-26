import plotly.express as px
import streamlit as st
from ui_common import page, query, experiment, runs, export

page('Model Runs', 'Compare models on identical origins and inspect reproducibility metadata')
eid=experiment()
p={'eid':eid}
frame=query('''select r.model_name,r.fold,r.scope,r.cutoff_day,r.run_id::text as run_id,
    m.metric_name,m.metric_value from ml.forecast_run r join ml.forecast_metric m using(run_id)
    where r.experiment_id=cast(:eid as uuid) and m.segment_type='hierarchy' and m.segment='overall'
    and m.metric_name in ('wrmsse','strict_wrmsse','mae','rmse','rmsse','bias')''',p)
if frame.empty:
    st.warning('No metrics for experiment.'); st.stop()
wide=frame.pivot(index=['model_name','fold','scope','cutoff_day','run_id'],columns='metric_name',values='metric_value').reset_index()
back=wide[wide.scope=='backtest']
if not back.empty:
    st.subheader('Four validation folds')
    summary=back.groupby('model_name',as_index=False).agg(mean_wrmsse=('wrmsse','mean'),fold_std=('wrmsse','std'),folds=('wrmsse','count'),mean_mae=('mae','mean'),mean_rmse=('rmse','mean'),mean_bias=('bias','mean')).sort_values('mean_wrmsse')
    st.dataframe(summary,hide_index=True,use_container_width=True)
    a,b=st.columns(2)
    a.plotly_chart(px.bar(summary,x='mean_wrmsse',y='model_name',error_x='fold_std',orientation='h',title='Mean WRMSSE and fold standard deviation'),use_container_width=True)
    b.plotly_chart(px.line(back.sort_values('cutoff_day'),x='cutoff_day',y='wrmsse',color='model_name',markers=True,title='WRMSSE by validation origin'),use_container_width=True)
    export(summary,'backtest_comparison')
st.subheader('Final holdout (separate evaluation)')
held=wide[wide.scope=='holdout'].sort_values('wrmsse')
st.dataframe(held.drop(columns=['run_id']),hide_index=True,use_container_width=True)
st.caption('Holdout results must not be used to retune configurations.')
all_runs=query('''select run_id::text as run_id,model_name,fold,scope,cutoff_day,training_cutoff,
    train_start_day,horizon,model_version,feature_version,git_sha,created_at
    from ml.forecast_run where experiment_id=cast(:eid as uuid) order by scope,cutoff_day,model_name''',p)
st.subheader('Run registry')
st.dataframe(all_runs,hide_index=True,use_container_width=True)
labels={r.run_id:f'{r.model_name} | {r.fold} | d_{r.cutoff_day}' for r in all_runs.itertuples()}
rid=st.selectbox('Inspect configuration',all_runs.run_id.tolist(),format_func=labels.get)
meta=query('select parameters from ml.forecast_run where run_id=cast(:rid as uuid)',{'rid':rid})
st.json(meta.parameters.iloc[0])
manifest=query('select manifest,baseline_manifest from ml.forecast_experiment where experiment_id=cast(:eid as uuid)',p).iloc[0]
with st.expander('Experiment manifests'):
    st.json(manifest.manifest)
    st.json(manifest.baseline_manifest)
export(all_runs,'model_runs')
