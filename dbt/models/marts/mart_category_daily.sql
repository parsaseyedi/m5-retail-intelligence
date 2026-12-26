{{ config(materialized='table', indexes=[{'columns': ['dept_id','sales_date'], 'unique': true}]) }}
select day_num, sales_date, cat_id, dept_id,
    sum(units)::bigint as units, sum(revenue_proxy) as revenue_proxy,
    sum(price_sum) / nullif(sum(priced_observations), 0) as avg_price,
    sum(observations)::bigint as observations,
    sum(priced_observations)::bigint as priced_observations,
    sum(unpriced_units)::bigint as unpriced_units
from {{ ref('int_store_department_daily') }}
group by day_num, sales_date, cat_id, dept_id
