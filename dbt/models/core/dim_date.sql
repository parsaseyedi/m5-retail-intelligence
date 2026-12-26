{{ config(indexes=[{'columns': ['day_num'], 'unique': true}, {'columns': ['calendar_date'], 'unique': true}, {'columns': ['wm_yr_wk']}]) }}
select
    day_num, d_key, calendar_date, wm_yr_wk,
    weekday, wday, month, year,
    extract(quarter from calendar_date)::smallint as quarter,
    extract(isodow from calendar_date)::smallint in (6, 7) as is_weekend,
    (event_name_1 is not null or event_name_2 is not null) as is_event,
    event_name_1, event_type_1, event_name_2, event_type_2,
    snap_ca, snap_tx, snap_wi
from {{ ref('stg_calendar') }}
