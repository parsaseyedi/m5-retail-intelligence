{{ config(materialized='table', indexes=[{'columns': ['day_num','store_id','dept_id'], 'unique': true}]) }}
select day_num, sales_date, state_id, store_id, cat_id, dept_id,
    sum(units_sold)::bigint as units,
    coalesce(sum(revenue_proxy), 0) as revenue_proxy,
    count(*) as observations,
    count(*) filter (where units_sold > 0) as active_items,
    count(sell_price) as priced_observations,
    sum(sell_price) as price_sum,
    count(*) filter (where sell_price is null and units_sold > 0) as unpriced_positive_rows,
    coalesce(sum(units_sold) filter (where sell_price is null), 0) as unpriced_units
from {{ ref('int_daily_enriched') }}
group by day_num, sales_date, state_id, store_id, cat_id, dept_id
