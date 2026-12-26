{% macro m5_demand_columns() %}
    lag(units_sold, 1) over base as lag_1,
    lag(units_sold, 7) over base as lag_7,
    lag(units_sold, 14) over base as lag_14,
    lag(units_sold, 28) over base as lag_28,
    lag(units_sold, 56) over base as lag_56,
    avg(units_sold) over w7 as rolling_mean_7,
    stddev_samp(units_sold) over w7 as rolling_std_7,
    min(units_sold) over w7 as rolling_min_7,
    max(units_sold) over w7 as rolling_max_7,
    avg((units_sold = 0)::integer) over w7 as rolling_zero_rate_7,
    avg(units_sold) over w28 as rolling_mean_28,
    stddev_samp(units_sold) over w28 as rolling_std_28,
    min(units_sold) over w28 as rolling_min_28,
    max(units_sold) over w28 as rolling_max_28,
    avg((units_sold = 0)::integer) over w28 as rolling_zero_rate_28,
    avg(units_sold) over w56 as rolling_mean_56,
    stddev_samp(units_sold) over w56 as rolling_std_56,
    min(units_sold) over w56 as rolling_min_56,
    max(units_sold) over w56 as rolling_max_56,
    avg((units_sold = 0)::integer) over w56 as rolling_zero_rate_56,
    min(day_num) filter (where units_sold > 0) over past as first_sale_day,
    max(day_num) filter (where units_sold > 0) over past as last_sale_day
{% endmacro %}

{% macro m5_demand_windows() %}
base as (partition by series_id order by day_num),
w7 as (base rows between 7 preceding and 1 preceding),
w28 as (base rows between 28 preceding and 1 preceding),
w56 as (base rows between 56 preceding and 1 preceding),
past as (base rows between unbounded preceding and 1 preceding)
{% endmacro %}
