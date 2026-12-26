{{ config(materialized='table', indexes=[{'columns': ['run_id', 'forecast_day', 'store_id', 'cat_id'], 'unique': true}, {'columns': ['experiment_id', 'scope', 'model_name']}]) }}
-- Bottom-level errors are aggregated BEFORE calculating MAE/RMSE/bias.
-- WRMSSE cannot be recovered from these rollups; use the persisted hierarchy metrics.
with grouped as (
    select p.run_id, p.forecast_day, s.store_id, s.cat_id, s.state_id,
           count(*) as n_observations,
           sum(p.actual_units) as actual_units,
           sum(p.predicted_units) as predicted_units,
           sum(abs(p.predicted_units - p.actual_units)) as absolute_error_sum,
           sum(power(p.predicted_units - p.actual_units, 2)) as squared_error_sum,
           sum(p.predicted_units - p.actual_units) as signed_error_sum
    from {{ source('forecast_persistence', 'forecast_prediction') }} p
    join {{ ref('int_forecast_series') }} s using (series_id)
    group by 1,2,3,4,5
)
select g.*, r.experiment_id, r.model_name, r.fold, r.scope,
       r.cutoff_day, r.training_cutoff, d.calendar_date as forecast_date,
       (g.forecast_day-r.cutoff_day)::smallint as horizon_day,
       g.absolute_error_sum/g.n_observations as mae,
       sqrt(g.squared_error_sum/g.n_observations) as rmse,
       g.signed_error_sum/g.n_observations as bias
from grouped g
join {{ source('forecast_persistence', 'forecast_run') }} r using (run_id)
join {{ ref('dim_date') }} d on d.day_num=g.forecast_day
