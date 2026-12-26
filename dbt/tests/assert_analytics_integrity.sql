with audit as (
    select sales_rows, source_sales_units from {{ source('raw','load_audit') }}
    order by completed_at desc, run_id desc limit 1
), checks as (
    select 'store daily' as model, count(*) as n, sum(observations) as obs, sum(units) as units,
        count(*) filter (where units < 0 or revenue_proxy < 0 or active_items > 3049
            or priced_observations > observations or unpriced_units > units) as invalid
    from {{ ref('mart_store_daily') }}
    union all
    select 'category daily', count(*), sum(observations), sum(units),
        count(*) filter (where units < 0 or revenue_proxy < 0 or priced_observations > observations
            or unpriced_units > units)
    from {{ ref('mart_category_daily') }}
    union all
    select 'demand profile', count(*), sum(observed_days), sum(total_units),
        count(*) filter (where observed_days <> 1941 or zero_rate not between 0 and 1
            or active_days > observed_days or mean_units < 0 or recent_28_units < 0)
    from {{ ref('mart_demand_profile') }}
    union all
    select 'weekly helper', count(*), sum(observed_days), sum(units),
        count(*) filter (where observed_days not between 1 and 7 or units < 0)
    from {{ ref('int_series_weekly') }}
), expected as (
    select 'store daily' as model, 19410 as n
    union all select 'category daily', 13587
    union all select 'demand profile', 30490
    union all select 'weekly helper', 30490 * count(distinct wm_yr_wk)
        from {{ ref('dim_date') }} where day_num <= 1941
), price as (
    select count(*) as n, count(*) filter (where increase_comparisons > increases
        or decrease_comparisons > decreases or latest_price <= 0 or median_price <= 0) as invalid
    from {{ ref('mart_price_behavior') }}
), event as (
    select count(*) as n, count(*) filter (where event_days < 1 or matched_days <> event_days
        or event_units < 0 or expected_units <= 0 or relative_demand < -1
        or relative_demand is null) as invalid
    from {{ ref('mart_event_impact') }}
), revenue as (
    select (select sum(revenue_proxy) from {{ ref('mart_store_daily') }}) as store_revenue,
        (select sum(revenue_proxy) from {{ ref('mart_category_daily') }}) as category_revenue
)
select c.model from checks c join expected e using (model) left join audit a on true
where c.n <> e.n or c.obs is distinct from a.sales_rows
    or c.units is distinct from a.source_sales_units or c.invalid <> 0
union all select 'price' from price where n <> 30490 or invalid <> 0
union all select 'event' from event where n = 0 or invalid <> 0
union all select 'revenue reconciliation' from revenue where store_revenue is distinct from category_revenue
