-- A single full-grain scan reconciles counts, coverage, duplicates and total units.
with per_series as (
    select
        series_id, count(*) as n, count(distinct day_num) as distinct_days,
        min(day_num) as first_day, max(day_num) as last_day,
        sum(units_sold) as units,
        count(*) filter (where units_sold is null or units_sold < 0
            or sales_date is null or item_id is null or store_id is null) as invalid_rows
    from {{ ref('fact_daily_sales') }}
    group by series_id
), summary as (
    select
        coalesce(sum(p.n), 0) as n,
        coalesce(sum(p.units), 0) as units,
        count(*) filter (where d.series_id is null or p.n is distinct from 1941
            or p.distinct_days is distinct from 1941
            or p.first_day is distinct from 1 or p.last_day is distinct from 1941
            or p.invalid_rows is distinct from 0) as invalid_series
    from {{ ref('dim_series') }} d full join per_series p using (series_id)
), audit as (
    select sales_rows, source_sales_units
    from {{ source('raw', 'load_audit') }}
    order by completed_at desc, run_id desc limit 1
)
select s.* from summary s left join audit a on true
where s.n <> 59181090 or s.invalid_series <> 0
    or s.n is distinct from a.sales_rows
    or s.units is distinct from a.source_sales_units
