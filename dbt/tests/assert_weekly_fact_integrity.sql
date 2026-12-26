with valid_weeks as (
    select distinct wm_yr_wk from {{ ref('dim_date') }}
), per_series as (
    select p.series_id, count(*) as n, count(distinct p.wm_yr_wk) as distinct_weeks,
        count(*) filter (where w.wm_yr_wk is null or p.sell_price is null
            or p.sell_price <= 0 or p.sell_price = 'NaN'::numeric) as invalid_rows
    from {{ ref('fact_weekly_price') }} p
    left join valid_weeks w using (wm_yr_wk)
    group by p.series_id
), summary as (
    select coalesce(sum(n), 0) as n,
        count(*) filter (where n <> distinct_weeks or invalid_rows > 0) as invalid_series
    from per_series
), audit as (
    select price_rows from {{ source('raw', 'load_audit') }}
    order by completed_at desc, run_id desc limit 1
)
select s.* from summary s left join audit a on true
where s.n <> 6841121 or s.invalid_series <> 0 or s.n is distinct from a.price_rows
