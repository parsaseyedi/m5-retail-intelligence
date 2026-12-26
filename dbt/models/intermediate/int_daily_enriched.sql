{{ config(materialized='view') }}
select f.series_id, f.day_num, f.sales_date, f.item_id, f.store_id,
    p.dept_id, p.cat_id, s.state_id, d.wm_yr_wk, d.wday, d.weekday,
    d.is_event, d.event_name_1, d.event_type_1, d.event_name_2, d.event_type_2,
    case s.state_id when 'CA' then d.snap_ca when 'TX' then d.snap_tx
        when 'WI' then d.snap_wi end as snap,
    f.units_sold, w.sell_price,
    f.units_sold * w.sell_price as revenue_proxy
from {{ ref('fact_daily_sales') }} f
join {{ ref('dim_date') }} d using (day_num)
join {{ ref('dim_product') }} p using (item_id)
join {{ ref('dim_store') }} s using (store_id)
left join {{ ref('fact_weekly_price') }} w
    on f.series_id = w.series_id and d.wm_yr_wk = w.wm_yr_wk
