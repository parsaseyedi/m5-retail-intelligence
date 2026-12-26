{{ config(materialized='table', indexes=[{'columns': ['day_num'], 'unique': true}]) }}
with weeks as (
    select wm_yr_wk, min(day_num) as week_start_day
    from {{ ref('dim_date') }} group by wm_yr_wk
), week_history as (
    select *, lag(wm_yr_wk) over (order by week_start_day) as previous_week
    from weeks
)
select d.*, w.week_start_day, w.previous_week
from {{ ref('dim_date') }} d join week_history w using (wm_yr_wk)
