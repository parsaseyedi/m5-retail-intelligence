with counts as (
    select 'dates' as entity, count(*) as actual, 1969 as expected from {{ ref('dim_date') }}
    union all select 'products', count(*), 3049 from {{ ref('dim_product') }}
    union all select 'stores', count(*), 10 from {{ ref('dim_store') }}
    union all select 'series', count(*), 30490 from {{ ref('dim_series') }}
), missing_series as (
    select s.series_id
    from {{ ref('stg_series') }} s
    left join {{ ref('dim_series') }} d using (series_id)
    where d.series_id is null or d.item_id is distinct from s.item_id
        or d.store_id is distinct from s.store_id
), invalid_dates as (
    select day_num from {{ ref('dim_date') }}
    where calendar_date is distinct from date '2011-01-29' + (day_num::integer - 1)
)
select entity, actual, expected from counts where actual <> expected
union all select 'missing series', count(*), 0 from missing_series having count(*) > 0
union all select 'invalid dates', count(*), 0 from invalid_dates having count(*) > 0
