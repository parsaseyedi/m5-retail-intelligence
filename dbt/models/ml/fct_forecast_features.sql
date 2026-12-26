{{ config(materialized='view') }}
-- One-step training features: as_of_day = target day - 1. Never use target sales in feature calculations.
with history as (
    select series_id, day_num, units_sold,
        {{ m5_demand_columns() }}
    from {{ ref('fact_daily_sales') }}
    window {{ m5_demand_windows() }}
)
select h.series_id, h.day_num, h.day_num - 1 as as_of_day, h.units_sold,
    h.lag_1,
    h.lag_7,
    h.lag_14,
    h.lag_28,
    h.lag_56,
    h.rolling_mean_7::double precision as rolling_mean_7,
    h.rolling_std_7::double precision as rolling_std_7,
    h.rolling_min_7::double precision as rolling_min_7,
    h.rolling_max_7::double precision as rolling_max_7,
    h.rolling_zero_rate_7::double precision as rolling_zero_rate_7,
    h.rolling_mean_28::double precision as rolling_mean_28,
    h.rolling_std_28::double precision as rolling_std_28,
    h.rolling_min_28::double precision as rolling_min_28,
    h.rolling_max_28::double precision as rolling_max_28,
    h.rolling_zero_rate_28::double precision as rolling_zero_rate_28,
    h.rolling_mean_56::double precision as rolling_mean_56,
    h.rolling_std_56::double precision as rolling_std_56,
    h.rolling_min_56::double precision as rolling_min_56,
    h.rolling_max_56::double precision as rolling_max_56,
    h.rolling_zero_rate_56::double precision as rolling_zero_rate_56,
    h.first_sale_day,
    h.last_sale_day,
    h.day_num - h.first_sale_day as days_since_first_sale,
    h.day_num - h.last_sale_day as days_since_last_sale,
    s.item_id, s.store_id, s.dept_id, s.cat_id, s.state_id,
    t.calendar_date as sales_date, t.wm_yr_wk, t.wday, t.month, t.year,
    t.quarter, t.is_weekend, t.is_event,
    t.event_name_1, t.event_type_1, t.event_name_2, t.event_type_2,
    case s.state_id when 'CA' then t.snap_ca when 'TX' then t.snap_tx
        when 'WI' then t.snap_wi end as snap,
    a.wm_yr_wk as known_price_week,
    a.week_start_day as known_price_week_start,
    k.sell_price::double precision as known_price,
    p.sell_price::double precision as previous_known_price,
    (k.sell_price / nullif(p.sell_price, 0) - 1)::double precision as known_price_change,
    case when t.wm_yr_wk = a.wm_yr_wk then k.sell_price::double precision end as target_week_price
from history h
join {{ ref('int_forecast_series') }} s using (series_id)
join {{ ref('int_forecast_calendar') }} t on t.day_num = h.day_num
left join {{ ref('int_forecast_calendar') }} a on a.day_num = h.day_num - 1
left join {{ ref('fact_weekly_price') }} k on k.series_id = s.series_id and k.wm_yr_wk = a.wm_yr_wk
left join {{ ref('fact_weekly_price') }} p on p.series_id = s.series_id and p.wm_yr_wk = a.previous_week
