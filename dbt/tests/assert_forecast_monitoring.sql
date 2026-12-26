with rollup as (
    select run_id, count(*) as n_cells, sum(n_observations) as n,
           min(horizon_day) as min_h, max(horizon_day) as max_h,
           sum(absolute_error_sum)/nullif(sum(n_observations),0) as mae,
           sqrt(sum(squared_error_sum)/nullif(sum(n_observations),0)) as rmse,
           sum(signed_error_sum)/nullif(sum(n_observations),0) as bias,
           sum(actual_units) as actual_units, sum(predicted_units) as predicted_units
    from {{ ref('mart_forecast_monitoring') }} group by run_id
), metric as (
    select run_id,
           max(metric_value) filter (where metric_name='mae') as mae,
           max(metric_value) filter (where metric_name='rmse') as rmse,
           max(metric_value) filter (where metric_name='bias') as bias
    from {{ source('forecast_persistence', 'forecast_metric') }}
    where segment_type='hierarchy' and segment='overall'
    group by run_id
)
select r.run_id
from {{ source('forecast_persistence', 'forecast_run') }} r
left join rollup g using (run_id)
left join metric m using (run_id)
where g.n is distinct from 853720 or g.n_cells is distinct from 840
   or g.min_h is distinct from 1 or g.max_h is distinct from 28
   or m.mae is null or m.rmse is null or m.bias is null
   or abs(g.mae-m.mae)>0.00001*greatest(1,abs(m.mae))
   or abs(g.rmse-m.rmse)>0.00001*greatest(1,abs(m.rmse))
   or abs(g.bias-m.bias)>0.00001*greatest(1,abs(m.bias))
   or abs(g.predicted_units-g.actual_units-g.bias*g.n)>0.00001*greatest(1,g.predicted_units)
