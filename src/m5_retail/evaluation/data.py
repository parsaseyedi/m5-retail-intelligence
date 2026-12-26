"""Read complete M5 series histories and cutoff-specific dollar weights from PostgreSQL."""
import numpy as np
from sqlalchemy import text

N_SERIES = 30490


def read_history(conn, end_day):
    """Fetch one ordered PostgreSQL array per series to avoid 58M Python tuples."""
    meta = [dict(row) for row in conn.execute(text("""
        select series_id, item_id, store_id, dept_id, cat_id, state_id
        from ml.int_forecast_series order by series_id
    """)).mappings()]
    ids = np.asarray([r["series_id"] for r in meta], dtype=np.int32)
    if len(ids) != N_SERIES or not np.array_equal(ids, np.arange(1, N_SERIES + 1)):
        raise ValueError("Unexpected series IDs or coverage.")
    print(f"Reading {N_SERIES:,} complete series through day {end_day}...", flush=True)
    history = np.empty((N_SERIES, end_day), dtype=np.int32)
    result = conn.execution_options(stream_results=True).execute(text("""
        select series_id, min(day_num), max(day_num),
               array_agg(units_sold order by day_num)
        from raw.sales_long where day_num <= :end_day
        group by series_id order by series_id
    """), {"end_day": end_day})
    count = 0
    try:
        for sid, first, last, values in result:
            if sid != count + 1 or first != 1 or last != end_day or len(values) != end_day:
                raise ValueError(f"Incomplete history for series {sid}.")
            history[count] = values
            count += 1
            if count % 5000 == 0:
                print(f"  Read {count:,}/{N_SERIES:,} series", flush=True)
    finally:
        result.close()
        conn.execution_options(stream_results=False)
    if count != N_SERIES or (history < 0).any():
        raise ValueError("Invalid history matrix.")
    return ids, meta, history


def dollar_weights(history, day_weeks, prices, cutoff):
    """Use prices and actual units from the last 28 training days only."""
    units = history[:, cutoff - 28:cutoff]
    days = day_weeks[cutoff - 28:cutoff]
    if units.shape[1] != 28 or len(days) != 28:
        raise ValueError("Insufficient training history for weights.")
    daily_prices = np.column_stack([prices[int(w)] for w in days])
    missing = ~np.isfinite(daily_prices)
    if (missing & (units > 0)).any():
        raise ValueError(f"Positive units without a known historical price at cutoff {cutoff}.")
    dollars = np.sum(units * np.where(missing, 0.0, daily_prices), axis=1)
    if dollars.sum() <= 0 or (dollars < 0).any():
        raise ValueError("Invalid dollar weights.")
    return dollars


def read_price_weights(conn, history, cutoffs):
    """Read just the historical weeks necessary to construct all fold weights."""
    max_cutoff = max(cutoffs)
    min_day = min(cutoffs) - 27
    rows = conn.execute(text("""
        select day_num, wm_yr_wk from core.dim_date
        where day_num <= :last order by day_num
    """), {"last": max_cutoff}).all()
    if [r[0] for r in rows] != list(range(1, max_cutoff + 1)):
        raise ValueError("Incomplete calendar for weights.")
    day_weeks = np.array([r[1] for r in rows], dtype=np.int32)
    weeks = sorted(set(day_weeks[min_day - 1:].tolist()))
    prices = {week: np.full(len(history), np.nan, dtype=np.float64) for week in weeks}
    result = conn.execution_options(stream_results=True).execute(text("""
        select series_id, wm_yr_wk, sell_price::double precision
        from core.fact_weekly_price where wm_yr_wk = any(:weeks)
    """), {"weeks": weeks})
    try:
        for sid, week, price in result:
            if not 1 <= sid <= len(history) or not np.isfinite(price) or price <= 0:
                raise ValueError("Invalid historical price.")
            if np.isfinite(prices[week][sid - 1]):
                raise ValueError("Duplicate weekly price.")
            prices[week][sid - 1] = price
    finally:
        result.close()
        conn.execution_options(stream_results=False)
    return {c: dollar_weights(history, day_weeks, prices, c) for c in cutoffs}
