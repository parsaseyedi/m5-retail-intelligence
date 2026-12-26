"""Compare SQL features with independent NumPy calculations on real source series."""
import math
import numpy as np
import pandas as pd
from sqlalchemy import text
from m5_retail.database.connection import get_engine
from m5_retail.forecasting.features import (
    LAGS, WINDOWS, MODEL_FEATURES, BACKTEST_CUTOFFS, HOLDOUT_CUTOFF,
    read_training_batch, read_future_exogenous, read_origin_history,
)


def equal(actual, expected, label):
    if pd.isna(expected):
        if not pd.isna(actual):
            raise AssertionError(f"{label}: expected NULL, got {actual}")
    elif pd.isna(actual) or not math.isclose(float(actual), float(expected), rel_tol=1e-8, abs_tol=1e-8):
        raise AssertionError(f"{label}: expected {expected}, got {actual}")


def validate(conn):
    count = conn.execute(text("select count(*) from ml.int_forecast_series")).scalar_one()
    days = conn.execute(text("select count(*) from ml.int_forecast_calendar")).scalar_one()
    if (count, days) != (30490, 1969):
        raise AssertionError("Unexpected feature dimensions")
    for sid in (1, 15245, 30490):
        cutoff = HOLDOUT_CUTOFF
        raw = pd.read_sql_query(text("""
            select day_num, units_sold from raw.sales_long where series_id = :sid
              and day_num <= :cutoff order by day_num
        """), conn, params={"sid": sid, "cutoff": cutoff})
        f = read_training_batch(conn, cutoff, sid, sid)
        if len(f) != cutoff or not set(MODEL_FEATURES).issubset(f.columns):
            raise AssertionError("Feature coverage or columns incorrect")
        if not np.array_equal(f.day_num.to_numpy(), np.arange(1, cutoff + 1)):
            raise AssertionError("Unexpected feature grain")
        if not np.array_equal(f.units_sold.to_numpy(), raw.units_sold.to_numpy()):
            raise AssertionError("Label mismatch")
        x = raw.units_sold.to_numpy(dtype=float)
        for day in (1, 2, 7, 8, 29, 57, 100, 1000, cutoff):
            r = f.iloc[day - 1]
            history = x[:day - 1]
            for n in LAGS:
                equal(r[f"lag_{n}"], history[-n] if len(history) >= n else np.nan, f"lag {n}")
            for n in WINDOWS:
                w = history[-n:]
                expected = dict(mean=np.mean(w) if len(w) else np.nan,
                    std=np.std(w, ddof=1) if len(w) > 1 else np.nan,
                    min=np.min(w) if len(w) else np.nan, max=np.max(w) if len(w) else np.nan,
                    zero_rate=np.mean(w == 0) if len(w) else np.nan)
                for name, value in expected.items():
                    equal(r[f"rolling_{name}_{n}"], value, f"{name} {n}")
            positive = np.flatnonzero(history > 0) + 1
            first = positive[0] if len(positive) else np.nan
            last = positive[-1] if len(positive) else np.nan
            equal(r.days_since_first_sale, day - first, "age")
            equal(r.days_since_last_sale, day - last, "recency")
        if not (f.as_of_day == f.day_num - 1).all():
            raise AssertionError("Invalid historical as-of dates")
        if (f.known_price_week_start.dropna() > f.loc[f.known_price_week_start.notna(), "as_of_day"]).any():
            raise AssertionError("Historical future price leak")
        # Verify that a restricted training-day read preserves full earlier history.
        one = read_training_batch(conn, cutoff, sid, sid, first_day=cutoff)
        for col in MODEL_FEATURES:
            a, b = one.iloc[0][col], f.iloc[-1][col]
            if pd.isna(a) and pd.isna(b):
                continue
            if a != b:
                raise AssertionError(f"Restricted read changed feature {col}")
    for cutoff in (*BACKTEST_CUTOFFS, HOLDOUT_CUTOFF, 1941):
        recent, state = read_origin_history(conn, cutoff, 1, 3)
        future = read_future_exogenous(conn, cutoff, 1, 3)
        if len(recent) != 3 * 56 or recent.day_num.max() != cutoff or len(state) != 3:
            raise AssertionError("Origin history mismatch")
        if len(future) != 3 * 28 or future.day_num.min() != cutoff + 1 or future.day_num.max() != cutoff + 28:
            raise AssertionError("Origin horizon mismatch")
        if "units_sold" in future or not (future.as_of_day == cutoff).all():
            raise AssertionError("Future actuals or invalid as-of dates")
        if (future.known_price_week_start.dropna() > cutoff).any():
            raise AssertionError("Future price leakage")
        if future.loc[future.wm_yr_wk != future.known_price_week, "target_week_price"].notna().any():
            raise AssertionError("Unknown target week price exposed")
        # Day one exogenous fields agree with historical as-of logic (when observed).
        if cutoff < 1941:
            h = read_training_batch(conn, cutoff + 1, 1, 3, first_day=cutoff + 1)
            b = future[future.day_num == cutoff + 1].reset_index(drop=True)
            for col in ("known_price", "previous_known_price", "known_price_change", "target_week_price", "snap"):
                for left, right in zip(h[col], b[col]):
                    equal(left, right, f"origin parity {col}")
    print("Real-series feature, cutoff, price availability and recursive input checks passed.")


def main():
    engine = get_engine()
    try:
        with engine.connect() as conn:
            validate(conn)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
