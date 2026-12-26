{{ config(materialized='table', indexes=[{'columns': ['store_id','sales_date'], 'unique': true}]) }}
with daily as (
    select day_num, sales_date, state_id, store_id,
        sum(units)::bigint as units, sum(revenue_proxy) as revenue_proxy,
        sum(active_items)::integer as active_items,
        sum(observations)::bigint as observations,
        sum(priced_observations)::bigint as priced_observations,
        sum(unpriced_positive_rows)::bigint as unpriced_positive_rows,
        sum(unpriced_units)::bigint as unpriced_units,
        sum(price_sum) / nullif(sum(priced_observations), 0) as avg_price
    from {{ ref('int_store_department_daily') }}
    group by day_num, sales_date, state_id, store_id
)
select a.*, d.wday, d.weekday, d.is_event, d.event_name_1, d.event_name_2,
    case a.state_id when 'CA' then d.snap_ca when 'TX' then d.snap_tx
        when 'WI' then d.snap_wi end as snap
from daily a join {{ ref('dim_date') }} d using (day_num)
