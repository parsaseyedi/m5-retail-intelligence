insert into ml.forecast_experiment(experiment_id,baseline_artifact_id,ingestion_run_id,artifact_path,
 artifact_sha256,manifest,baseline_manifest) values
 ('00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003',
 '00000000-0000-4000-8000-000000000001','synthetic-fixture','fixture-only',
 '{"selected_lightgbm":"fixture","selected_overall":"fixture"}','{}');
insert into ml.forecast_run(run_id,experiment_id,source_artifact_id,model_name,model_version,
 feature_version,fold,scope,cutoff_day,training_cutoff,train_start_day,horizon,parameters,created_at)
 select rid,'00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003',
 'fixture_naive','fixture','fixture',fold,scope,cutoff,date '2011-01-29'+(cutoff-1),1,28,'{}',now()
 from (values ('00000000-0000-4000-8000-000000000004'::uuid,'fold_1','backtest',56),
 ('00000000-0000-4000-8000-000000000005'::uuid,'holdout','holdout',84)) v(rid,fold,scope,cutoff);
-- Deliberate constant +1 error, for independent reconciliation checks.
insert into ml.forecast_prediction
 select r.run_id,s.series_id,s.day_num,s.units_sold,s.units_sold+1
 from ml.forecast_run r join raw.sales_long s on s.day_num between r.cutoff_day+1 and r.cutoff_day+28;
insert into ml.forecast_metric
 select run_id,'hierarchy','overall',metric,value
 from ml.forecast_run cross join (values ('mae',1.0),('rmse',1.0),('bias',1.0),
 ('wrmsse',null::double precision),('strict_wrmsse',null::double precision),('rmsse',null::double precision)) v(metric,value);
