"""Global LightGBM training and fixed-origin recursive forecast helpers."""
import numpy as np
import pandas as pd
from sqlalchemy import text
from m5_retail.forecasting.features import (
    MODEL_FEATURES, CATEGORICAL_FEATURES, DEMAND_FEATURES, LAGS, WINDOWS,
    read_training_batch, read_future_exogenous,
)

SEED = 42
CONFIGS = {
    'lightgbm_poisson': dict(objective='poisson', num_leaves=31, learning_rate=.07, rounds=180),
    'lightgbm_l2': dict(objective='regression', num_leaves=63, learning_rate=.05, rounds=250),
}
CAT_INDEX = [MODEL_FEATURES.index(c) for c in CATEGORICAL_FEATURES]


def make_encoders(conn, metadata, cutoff):
    calendar = pd.read_sql_query(text('''select event_name_1, event_type_1,
        event_name_2, event_type_2 from ml.int_forecast_calendar where day_num <= :c'''),
        conn, params={'c': cutoff})
    meta = pd.DataFrame(metadata)
    return {c: {v: i for i, v in enumerate(sorted(set((meta if c in meta else calendar)[c].dropna())))}
            for c in CATEGORICAL_FEATURES}


def encode(frame, encoders):
    """Fixed training vocabulary; unseen categories map to LightGBM missing (-1)."""
    out = np.empty((len(frame), len(MODEL_FEATURES)), dtype=np.float32)
    for i, c in enumerate(MODEL_FEATURES):
        if c in encoders:
            out[:, i] = frame[c].map(encoders[c]).fillna(-1).to_numpy(dtype=np.float32)
        else:
            out[:, i] = pd.to_numeric(frame[c], errors='raise').to_numpy(dtype=np.float32, na_value=np.nan)
    if np.isinf(out).any():
        raise ValueError('Infinite feature encountered')
    return out


def fill_training(conn, cutoff, first_day, metadata, encoders, batch_size, directory):
    n = len(metadata) * (cutoff - first_day + 1)
    x = np.memmap(directory / 'x.dat', mode='w+', dtype='float32', shape=(n, len(MODEL_FEATURES)))
    y = np.memmap(directory / 'y.dat', mode='w+', dtype='float32', shape=(n,))
    pos = 0
    for first in range(1, len(metadata)+1, batch_size):
        last = min(first+batch_size-1, len(metadata))
        f = read_training_batch(conn, cutoff, first, last, first_day)
        expected = (last-first+1)*(cutoff-first_day+1)
        if len(f) != expected or not np.array_equal(f.series_id, np.repeat(np.arange(first,last+1),cutoff-first_day+1)) or not np.array_equal(f.day_num, np.tile(np.arange(first_day,cutoff+1),last-first+1)):
            raise ValueError('Missing or unordered training rows')
        if not (f.as_of_day == f.day_num-1).all():
            raise ValueError('Invalid feature as-of day')
        x[pos:pos+expected] = encode(f, encoders)
        y[pos:pos+expected] = f.units_sold.to_numpy(dtype=np.float32)
        pos += expected
        if first == 1 or last == len(metadata) or (first-1) % (batch_size*10) == 0:
            print(f'  SQL training features: {pos:,}/{n:,}', flush=True)
    if pos != n or (y < 0).any() or not np.isfinite(y).all():
        raise ValueError('Invalid training targets')
    x.flush(); y.flush()
    return x, y


def sale_state(history):
    positive = history > 0
    any_sale = positive.any(axis=1)
    first = np.where(any_sale, positive.argmax(axis=1)+1, np.nan)
    last = np.where(any_sale, history.shape[1]-positive[:, ::-1].argmax(axis=1), np.nan)
    return first, last


def demand_features(recent, first_sale, last_sale, day):
    result = {f'lag_{lag}': recent[:, -lag] for lag in LAGS}
    for window in WINDOWS:
        a = recent[:, -window:]
        result.update({f'rolling_mean_{window}': a.mean(axis=1),
                       f'rolling_std_{window}': a.std(axis=1, ddof=1),
                       f'rolling_min_{window}': a.min(axis=1),
                       f'rolling_max_{window}': a.max(axis=1),
                       f'rolling_zero_rate_{window}': (a < .5).mean(axis=1)})
    result['days_since_first_sale'] = day-first_sale
    result['days_since_last_sale'] = day-last_sale
    return result


def recursive_batch(model, history, exogenous, encoders, cutoff, threads=2, horizon=28):
    """No future targets accepted. Continuous predictions update lag/rolling state.
    Predicted demand >= 0.5 units counts as a sale for binary demand features.
    """
    if history.shape[1] != cutoff or cutoff < 56:
        raise ValueError('History must end at origin and contain at least 56 days')
    n = len(history)
    if len(exogenous) != n*horizon or not (exogenous.as_of_day == cutoff).all():
        raise ValueError('Invalid fixed-origin exogenous features')
    recent = history[:, -56:].astype(np.float64, copy=True)
    first, last = sale_state(history)
    predictions = np.empty((n, horizon), dtype=np.float64)
    for offset in range(horizon):
        day = cutoff+offset+1
        f = exogenous.iloc[offset::horizon].copy()
        if len(f) != n or not (f.day_num == day).all():
            raise ValueError('Exogenous row ordering mismatch')
        for key, value in demand_features(recent, first, last, day).items():
            f[key] = value
        pred = np.maximum(0, model.predict(encode(f, encoders), num_threads=threads))
        if pred.shape != (n,) or not np.isfinite(pred).all():
            raise ValueError('Invalid forecast')
        predictions[:, offset] = pred
        sold = pred >= .5
        first = np.where(sold & np.isnan(first), day, first)
        last = np.where(sold, day, last)
        recent[:, :-1] = recent[:, 1:]
        recent[:, -1] = pred
    return predictions


def forecast(conn, model, history, encoders, cutoff, batch_size=200, threads=2):
    result = np.empty((len(history), 28), dtype=np.float64)
    for first in range(1, len(history)+1, batch_size):
        last = min(first+batch_size-1, len(history))
        exog = read_future_exogenous(conn, cutoff, first, last)
        if not np.array_equal(exog.series_id, np.repeat(np.arange(first,last+1),28)):
            raise ValueError('Future series ordering mismatch')
        result[first-1:last] = recursive_batch(model, history[first-1:last], exog, encoders, cutoff, threads)
    return result
