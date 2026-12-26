"""Fixed-origin M5 benchmarks, using observed data only."""
import numpy as np

HORIZON = 28
BACKTEST_CUTOFFS = (1801, 1829, 1857, 1885)
HOLDOUT_CUTOFF = 1913
MODELS = ("naive_1", "seasonal_naive_7", "seasonal_naive_28", "recent_mean_28")


def make_baselines(history, horizon=HORIZON):
    """Rows are series, columns are consecutive days through the origin."""
    history = np.asarray(history)
    if history.ndim != 2 or history.shape[1] < 28 or horizon < 1:
        raise ValueError("Expected a series-by-day matrix with at least 28 days.")
    last = history[:, -1:].astype(np.float64)
    mean = history[:, -28:].mean(axis=1, keepdims=True, dtype=np.float64)
    return {
        "naive_1": np.repeat(last, horizon, axis=1),
        "seasonal_naive_7": history[:, -7:][:, np.arange(horizon) % 7].astype(np.float64),
        "seasonal_naive_28": history[:, -28:][:, np.arange(horizon) % 28].astype(np.float64),
        "recent_mean_28": np.repeat(mean, horizon, axis=1),
    }
