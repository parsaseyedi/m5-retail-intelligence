"""Bounded SQL readers for historical features and fixed-origin forecasting."""
import pandas as pd
from sqlalchemy import text

LAST_OBSERVED_DAY = 1941
LAST_CALENDAR_DAY = 1969
HORIZON = 28
BACKTEST_CUTOFFS = (1801, 1829, 1857, 1885)
HOLDOUT_CUTOFF = 1913
LAGS = (1, 7, 14, 28, 56)
WINDOWS = (7, 28, 56)
ROLLING_STATS = ("mean", "std", "min", "max", "zero_rate")
DEMAND_FEATURES = [f"lag_{n}" for n in LAGS] + [
    f"rolling_{stat}_{n}" for n in WINDOWS for stat in ROLLING_STATS
] + ["days_since_first_sale", "days_since_last_sale"]
CATEGORICAL_FEATURES = ["item_id", "store_id", "dept_id", "cat_id", "state_id",
                        "event_name_1", "event_type_1", "event_name_2", "event_type_2"]
NUMERIC_EXOGENOUS = ["wday", "month", "year", "quarter", "is_weekend", "is_event", "snap",
                     "known_price", "previous_known_price", "known_price_change", "target_week_price"]
MODEL_FEATURES = DEMAND_FEATURES + CATEGORICAL_FEATURES + NUMERIC_EXOGENOUS


def _bounds(cutoff, first_series, last_series):
    if not 1 <= cutoff <= LAST_OBSERVED_DAY:
        raise ValueError("Cutoff must be an observed M5 day.")
    if not 1 <= first_series <= last_series <= 30490:
        raise ValueError("Invalid series bounds.")
    return dict(cutoff=cutoff, first_series=first_series, last_series=last_series)


def read_training_batch(conn, cutoff, first_series, last_series, first_day=1):
    """The label is units_sold; select MODEL_FEATURES only for X."""
    params = _bounds(cutoff, first_series, last_series)
    if not 1 <= first_day <= cutoff:
        raise ValueError("Invalid first training day.")
    return pd.read_sql_query(text("""
        select * from ml.fct_forecast_features
        where series_id between :first_series and :last_series
          and day_num between :first_day and :cutoff
        order by series_id, day_num
    """), conn, params={**params, "first_day": first_day})


def iter_training_batches(conn, cutoff, batch_size=100, first_day=1):
    if batch_size <= 0:
        raise ValueError("Batch size must be positive.")
    for first in range(1, 30491, batch_size):
        yield read_training_batch(conn, cutoff, first, min(first + batch_size - 1, 30490), first_day)


def read_future_exogenous(conn, cutoff, first_series, last_series, horizon=HORIZON):
    """Return only fixed-origin known covariates, never future sales or demand lags."""
    params = _bounds(cutoff, first_series, last_series)
    if not 1 <= horizon <= HORIZON or cutoff + horizon > LAST_CALENDAR_DAY:
        raise ValueError("Horizon exceeds supported calendar range.")
    return pd.read_sql_query(text("""
        select s.series_id, t.day_num, :cutoff as as_of_day,
            s.item_id, s.store_id, s.dept_id, s.cat_id, s.state_id,
            t.calendar_date as sales_date, t.wm_yr_wk, t.wday, t.month, t.year,
            t.quarter, t.is_weekend, t.is_event,
            t.event_name_1, t.event_type_1, t.event_name_2, t.event_type_2,
            case s.state_id when 'CA' then t.snap_ca when 'TX' then t.snap_tx
                when 'WI' then t.snap_wi end as snap,
            a.wm_yr_wk as known_price_week,
            a.week_start_day as known_price_week_start,
            k.sell_price::double precision as known_price,
            p.sell_price::double precision as previous_known_price,
            (k.sell_price / nullif(p.sell_price, 0) - 1)::double precision as known_price_change,
            case when t.wm_yr_wk = a.wm_yr_wk then k.sell_price::double precision end as target_week_price
        from ml.int_forecast_series s
        cross join ml.int_forecast_calendar t
        join ml.int_forecast_calendar a on a.day_num = :cutoff
        left join core.fact_weekly_price k on k.series_id = s.series_id and k.wm_yr_wk = a.wm_yr_wk
        left join core.fact_weekly_price p on p.series_id = s.series_id and p.wm_yr_wk = a.previous_week
        where s.series_id between :first_series and :last_series
          and t.day_num between :cutoff + 1 and :cutoff + :horizon
        order by s.series_id, t.day_num
    """), conn, params={**params, "horizon": horizon})


def read_origin_history(conn, cutoff, first_series, last_series):
    """Last 56 observed days plus first/last positive-sale dates as of origin.

    Future recursive lags must be updated using predictions, not actual holdout sales.
    """
    params = _bounds(cutoff, first_series, last_series)
    recent = pd.read_sql_query(text("""
        select series_id, day_num, units_sold from raw.sales_long
        where series_id between :first_series and :last_series
          and day_num between greatest(1, :cutoff - 55) and :cutoff
        order by series_id, day_num
    """), conn, params=params)
    state = pd.read_sql_query(text("""
        select series_id, min(day_num) filter (where units_sold > 0) as first_sale_day,
               max(day_num) filter (where units_sold > 0) as last_sale_day
        from raw.sales_long where series_id between :first_series and :last_series
          and day_num <= :cutoff group by series_id order by series_id
    """), conn, params=params)
    return recent, state
