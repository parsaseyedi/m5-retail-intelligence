{{ config(materialized='table', indexes=[{'columns': ['series_id'], 'unique': true}]) }}
with cutoff as (
    select max(day_num) as last_day from {{ ref('fact_daily_sales') }}
), profiles as (
    select f.series_id, count(*) as observed_days,
        sum(f.units_sold)::bigint as total_units,
        count(*) filter (where f.units_sold > 0) as active_days,
        avg((f.units_sold = 0)::integer)::double precision as zero_rate,
        avg(f.units_sold)::double precision as mean_units,
        stddev_samp(f.units_sold)::double precision as std_units,
        min(f.sales_date) filter (where f.units_sold > 0) as first_sale,
        max(f.sales_date) filter (where f.units_sold > 0) as last_sale,
        min(f.day_num) filter (where f.units_sold > 0) as first_sale_day,
        max(f.day_num) filter (where f.units_sold > 0) as last_sale_day,
        sum(f.units_sold) filter (where f.day_num > c.last_day - 28) as recent_28_units,
        max(c.last_day) as last_observed_day
    from {{ ref('fact_daily_sales') }} f cross join cutoff c
    group by f.series_id
)
select a.*, s.item_id, s.store_id, p.dept_id, p.cat_id, l.state_id,
    a.std_units / nullif(a.mean_units, 0) as cv,
    a.last_observed_day - a.last_sale_day as recency_days,
    a.last_observed_day - a.first_sale_day + 1 as age_days,
    case when a.active_days = 0 then 'never sold'
        when a.zero_rate >= 0.5 then 'high zero rate'
        else 'lower zero rate' end as demand_segment
from profiles a join {{ ref('dim_series') }} s using (series_id)
join {{ ref('dim_product') }} p using (item_id)
join {{ ref('dim_store') }} l using (store_id)
