"""M5-style point evaluation with explicit undefined-scale handling."""
import numpy as np


def rmsse_scale(history, block_size=256):
    """Mean squared one-day differences AFTER the first positive observation.

    All-zero and one-observation histories have undefined (NaN) scales.
    Constant launched histories have zero scale. No pre-launch jump is included.
    """
    history = np.asarray(history)
    if history.ndim != 2 or history.shape[1] < 2:
        raise ValueError("Expected at least two historical days.")
    result = np.full(history.shape[0], np.nan, dtype=np.float64)
    for start in range(0, len(history), block_size):
        x = history[start:start + block_size]
        positive = x > 0
        first = positive.argmax(axis=1)
        n = x.shape[1] - first - 1
        valid = positive.any(axis=1) & (n > 0)
        delta = np.diff(x.astype(np.float64), axis=1)
        delta *= np.arange(delta.shape[1])[None, :] >= first[:, None]
        sums = np.einsum("ij,ij->i", delta, delta)
        result[start:start + len(x)] = np.divide(
            sums, n, out=np.full(len(x), np.nan), where=valid
        )
    return result


def score_level(actual, predicted, scale, dollars):
    """Return summary plus per-series strict RMSSE and effective weights.

    Positive-weight undefined/zero scales use a disclosed 1 unit^2 fallback
    for a finite operational score, never silently reported as exact WRMSSE.
    Zero-weight series never contribute to WRMSSE.
    """
    actual = np.asarray(actual, dtype=np.float64)
    predicted = np.asarray(predicted, dtype=np.float64)
    scale = np.asarray(scale, dtype=np.float64)
    dollars = np.asarray(dollars, dtype=np.float64)
    if actual.ndim != 2 or actual.shape != predicted.shape:
        raise ValueError("Forecast and actual matrices must have equal shape.")
    if scale.shape != (len(actual),) or dollars.shape != scale.shape:
        raise ValueError("Weights/scales must align with evaluation series.")
    if (not np.isfinite(actual).all() or not np.isfinite(predicted).all()
            or (actual < 0).any() or (predicted < 0).any()):
        raise ValueError("Invalid actual or forecast values.")
    if not np.isfinite(dollars).all() or (dollars < 0).any() or dollars.sum() <= 0:
        raise ValueError("Invalid dollar-sales weights.")
    weights = dollars / dollars.sum()
    error = predicted - actual
    mse = np.mean(error ** 2, axis=1)
    valid = np.isfinite(scale) & (scale > 0)
    strict = np.sqrt(np.divide(mse, scale, out=np.full_like(mse, np.nan), where=valid))
    fallback = ~valid & (weights > 0)
    effective = np.sqrt(mse / np.where(valid, scale, 1.0))
    weighted = float(np.dot(weights, effective))
    summary = {
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt(mse.mean())),
        "bias": float(error.mean()),
        "rmsse": float(strict[valid].mean()) if valid.any() else float("nan"),
        "wrmsse": weighted,
        "strict_wrmsse": weighted if not fallback.any() else float("nan"),
        "n_series": len(actual),
        "n_valid_scale": int(valid.sum()),
        "n_positive_weight_invalid_scale": int(fallback.sum()),
        "invalid_scale_weight": float(weights[fallback].sum()),
    }
    return summary, strict, weights


def evaluate_fold(history, actual, predictions, hierarchy, dollars, block_size=256):
    """Score all 12 levels; history and dollar weights must end at the cutoff.

    MAE/RMSE/bias on the overall row describe bottom-level observations;
    overall WRMSSE gives every hierarchy level equal weight.
    """
    history = np.ascontiguousarray(history)
    actual = np.ascontiguousarray(actual)
    dollars = np.asarray(dollars)
    if history.ndim != 2 or actual.ndim != 2 or len(history) != len(actual):
        raise ValueError("History and actual series must align.")
    if (history < 0).any() or (actual < 0).any():
        raise ValueError("Negative observed units.")
    if dollars.shape != (len(history),):
        raise ValueError("Dollar weights must align with bottom series.")
    if len(hierarchy) != 12 or hierarchy[-1].name != "item_store":
        raise ValueError("Expected all 12 hierarchy levels.")
    for model, p in predictions.items():
        if p.shape != actual.shape:
            raise ValueError(f"Prediction shape mismatch: {model}")
    records = []
    bottom_scales = None
    for level in hierarchy:
        matrix = level.matrix
        if matrix.shape[1] != len(history):
            raise ValueError("Hierarchy and history do not align.")
        # Compute historical scales in blocks, never allocate a full 42,840 x T matrix.
        scales = np.empty(matrix.shape[0], dtype=np.float64)
        for start in range(0, matrix.shape[0], block_size):
            stop = min(start + block_size, matrix.shape[0])
            grouped = matrix[start:stop] @ history
            scales[start:stop] = rmsse_scale(grouped, block_size=block_size)
        grouped_actual = matrix @ actual
        grouped_dollars = matrix @ dollars
        if not np.isclose(grouped_dollars.sum(), dollars.sum()):
            raise ValueError(f"Dollar weight reconciliation failed: {level.name}")
        if level.name == "item_store":
            # Map scales back to input series order, not alphabetical hierarchy order.
            bottom_scales = np.asarray(matrix.T @ scales).ravel()
        for name, pred in predictions.items():
            row, _, _ = score_level(grouped_actual, matrix @ pred, scales, grouped_dollars)
            records.append({"model": name, "level": level.name, **row})
    for model in predictions:
        rows = [r for r in records if r["model"] == model]
        bottom = next(r for r in rows if r["level"] == "item_store")
        adjusted = any(r["n_positive_weight_invalid_scale"] for r in rows)
        records.append({
            **bottom, "level": "overall", "n_series": sum(r["n_series"] for r in rows),
            "n_valid_scale": sum(r["n_valid_scale"] for r in rows),
            "n_positive_weight_invalid_scale": sum(r["n_positive_weight_invalid_scale"] for r in rows),
            "invalid_scale_weight": float(np.mean([r["invalid_scale_weight"] for r in rows])),
            "wrmsse": float(np.mean([r["wrmsse"] for r in rows])),
            "strict_wrmsse": float("nan") if adjusted else float(np.mean([r["wrmsse"] for r in rows])),
        })
    return records, bottom_scales
