{{ config(materialized='table') }}
-- Compact weekly helper; no future calendar days are included.
select f.series_id, d.wm_yr_wk,
    sum(f.units_sold)::bigint as units,
    count(*)::smallint as observed_days
from {{ ref('fact_daily_sales') }} f
join {{ ref('dim_date') }} d using (day_num)
group by f.series_id, d.wm_yr_wk
