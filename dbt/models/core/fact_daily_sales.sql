{{ config(materialized='view') }}
select
    f.series_id, f.day_num, f.item_id, f.store_id,
    d.calendar_date as sales_date, f.units_sold
from {{ ref('stg_sales_long') }} as f
join {{ ref('dim_date') }} as d using (day_num)
