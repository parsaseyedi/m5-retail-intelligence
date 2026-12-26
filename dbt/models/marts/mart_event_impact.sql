{{ config(materialized='table', indexes=[{'columns': ['store_id','dept_id','event_name','event_type'], 'unique': true}]) }}
-- Compare event days to non-event days in the same store, department and weekday.
with daily as (
    select a.*, d.wday, d.is_event, d.event_name_1, d.event_type_1,
        d.event_name_2, d.event_type_2
    from {{ ref('int_store_department_daily') }} a
    join {{ ref('dim_date') }} d using (day_num)
), baseline as (
    select store_id, dept_id, wday, avg(units) as baseline_units
    from daily where not is_event group by store_id, dept_id, wday
), events as (
    select d.day_num, d.store_id, d.state_id, d.cat_id, d.dept_id,
        e.event_name, e.event_type, d.units, b.baseline_units
    from daily d
    cross join lateral (
        select distinct event_name, event_type
        from (values (d.event_name_1, d.event_type_1),
                     (d.event_name_2, d.event_type_2)) v(event_name, event_type)
        where event_name is not null
    ) e
    left join baseline b using (store_id, dept_id, wday)
)
select store_id, state_id, cat_id, dept_id, event_name, event_type,
    count(*) as event_days, count(baseline_units) as matched_days,
    sum(units) filter (where baseline_units is not null) as event_units,
    sum(baseline_units) as expected_units,
    sum(units) filter (where baseline_units is not null) /
        nullif(sum(baseline_units), 0) - 1 as relative_demand
from events group by store_id, state_id, cat_id, dept_id, event_name, event_type
