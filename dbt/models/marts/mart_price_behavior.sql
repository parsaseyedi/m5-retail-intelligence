{{ config(materialized='table', indexes=[{'columns': ['series_id'], 'unique': true}]) }}
-- Compare adjacent observed weeks only. Demand comparison requires two full weeks.
with weeks as (
    select wm_yr_wk, min(calendar_date) as week_start
    from {{ ref('dim_date') }} group by wm_yr_wk
), priced as (
    select p.series_id, w.week_start, p.sell_price, a.units, a.observed_days,
        lag(w.week_start) over win as prev_week,
        lag(p.sell_price) over win as prev_price,
        lag(a.units) over win as prev_units,
        lag(a.observed_days) over win as prev_days,
        row_number() over (partition by p.series_id order by w.week_start desc) as recent_rank
    from {{ ref('fact_weekly_price') }} p
    join {{ ref('int_series_weekly') }} a using (series_id, wm_yr_wk)
    join weeks w using (wm_yr_wk)
    window win as (partition by p.series_id order by w.week_start)
), changes as (
    select *,
        week_start - prev_week = 7 as adjacent,
        (units - prev_units)::double precision / nullif(prev_units, 0) as demand_change
    from priced
), summary as (
    select series_id, count(*) as priced_weeks,
        max(sell_price) filter (where recent_rank = 1) as latest_price,
        max(week_start) as latest_price_week,
        percentile_cont(0.5) within group (order by sell_price::double precision) as median_price,
        count(*) filter (where adjacent and sell_price > prev_price) as increases,
        count(*) filter (where adjacent and sell_price < prev_price) as decreases,
        count(demand_change) filter (where adjacent and observed_days = 7 and prev_days = 7
            and sell_price > prev_price) as increase_comparisons,
        count(demand_change) filter (where adjacent and observed_days = 7 and prev_days = 7
            and sell_price < prev_price) as decrease_comparisons,
        avg(demand_change) filter (where adjacent and observed_days = 7 and prev_days = 7
            and sell_price > prev_price) as avg_demand_change_increase,
        avg(demand_change) filter (where adjacent and observed_days = 7 and prev_days = 7
            and sell_price < prev_price) as avg_demand_change_decrease
    from changes group by series_id
)
select s.series_id, s.item_id, s.store_id, p.cat_id, p.dept_id, l.state_id,
    coalesce(a.priced_weeks, 0) as priced_weeks, a.latest_price, a.latest_price_week,
    a.median_price, a.latest_price / nullif(a.median_price, 0) - 1 as latest_vs_median,
    coalesce(a.increases, 0) as increases, coalesce(a.decreases, 0) as decreases,
    coalesce(a.increase_comparisons, 0) as increase_comparisons,
    coalesce(a.decrease_comparisons, 0) as decrease_comparisons,
    a.avg_demand_change_increase, a.avg_demand_change_decrease
from {{ ref('dim_series') }} s
join {{ ref('dim_product') }} p using (item_id)
join {{ ref('dim_store') }} l using (store_id)
left join summary a using (series_id)
