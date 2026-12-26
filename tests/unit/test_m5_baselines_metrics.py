import numpy as np
import pytest

from m5_retail.evaluation.data import dollar_weights
from m5_retail.evaluation.hierarchy import make_hierarchy
from m5_retail.evaluation.metrics import evaluate_fold, rmsse_scale, score_level
from m5_retail.forecasting.baselines import make_baselines


def test_fixed_origin_baselines():
    history = np.arange(1, 29)[None, :]
    models = make_baselines(history)
    np.testing.assert_array_equal(models["naive_1"], np.full((1, 28), 28))
    np.testing.assert_array_equal(models["seasonal_naive_7"], np.tile(np.arange(22, 29), (1, 4)))
    np.testing.assert_array_equal(models["seasonal_naive_28"], history)
    np.testing.assert_allclose(models["recent_mean_28"], 14.5)


def test_scale_excludes_launch_jump():
    x = np.array([[0, 2, 4, 6], [0, 0, 1, 1], [0, 0, 0, 0], [0, 0, 0, 4]])
    np.testing.assert_allclose(rmsse_scale(x), [4, 0, np.nan, np.nan], equal_nan=True)


def test_weighted_metric_hand_calculation():
    actual = np.array([[2, 2], [4, 4]])
    pred = np.array([[4, 4], [3, 3]])
    row, scores, weights = score_level(actual, pred, [4, 4], [1, 3])
    np.testing.assert_allclose(scores, [1, .5])
    np.testing.assert_allclose(weights, [.25, .75])
    assert row["wrmsse"] == pytest.approx(.625)
    assert row["strict_wrmsse"] == pytest.approx(.625)
    assert row["mae"] == pytest.approx(1.5)
    assert row["rmse"] == pytest.approx(np.sqrt(2.5))
    assert row["bias"] == pytest.approx(.5)


def test_undefined_scale_policy():
    actual = np.array([[0, 0], [1, 1]])
    pred = np.array([[2, 2], [2, 2]])
    row, _, _ = score_level(actual, pred, [np.nan, 0], [0, 1])
    assert row["wrmsse"] == 1
    assert np.isnan(row["strict_wrmsse"])
    assert row["n_positive_weight_invalid_scale"] == 1
    assert row["invalid_scale_weight"] == 1
    row, _, _ = score_level(actual, pred, [np.nan, 1], [0, 1])
    assert row["strict_wrmsse"] == 1


def test_hierarchy_and_equal_level_weights():
    # Deliberately reverse item order, so bottom-level matrix is not identity.
    meta = [dict(item_id="B", store_id="S1", state_id="X", cat_id="C", dept_id="D"),
            dict(item_id="A", store_id="S1", state_id="X", cat_id="C", dept_id="D")]
    levels = make_hierarchy(meta, require_m5=False)
    assert len(levels) == 12
    train = np.array([[0, 2, 4, 6], [1, 2, 3, 4]], dtype=np.int32)
    actual = np.array([[5, 6], [4, 5]], dtype=np.int32)
    pred = {"perfect": actual.astype(float), "biased": actual + 1.0}
    rows, scales = evaluate_fold(train, actual, pred, levels, np.array([3., 1.]))
    np.testing.assert_allclose(scales, [4, 1])
    assert len(rows) == 26
    overall = next(r for r in rows if r["model"] == "perfect" and r["level"] == "overall")
    assert overall["wrmsse"] == 0
    overall = next(r for r in rows if r["model"] == "biased" and r["level"] == "overall")
    # Eight pooled levels; item, item_state and item_store are separate, plus department is pooled.
    expected = np.mean([r["wrmsse"] for r in rows if r["model"] == "biased" and r["level"] != "overall"])
    assert overall["wrmsse"] == pytest.approx(expected)


def test_complete_m5_hierarchy_cardinality():
    # Synthetic hierarchy with real M5 cardinalities; no competition data required.
    stores = [(f"{state}_{i}", state) for state, n in [("CA", 4), ("TX", 3), ("WI", 3)] for i in range(n)]
    dept_cat = [("F1", "F"), ("F2", "F"), ("F3", "F"), ("H1", "H"), ("H2", "H"), ("A1", "A"), ("A2", "A")]
    meta = []
    for i in range(3049):
        dept, cat = dept_cat[i % 7]
        for store, state in stores:
            meta.append(dict(item_id=f"I{i}", store_id=store, state_id=state, cat_id=cat, dept_id=dept))
    levels = make_hierarchy(meta)
    assert sum(len(level.keys) for level in levels) == 42840


def test_weights_use_cutoff_and_missing_prices():
    history = np.ones((2, 35))
    history[1, :28] = 0
    weeks = np.arange(35) // 7
    prices = {i: np.array([float(i+1), np.nan]) for i in range(5)}
    result = dollar_weights(history, weeks, prices, 28)
    np.testing.assert_allclose(result, [70, 0])
    with pytest.raises(ValueError, match="Positive units"):
        dollar_weights(history, weeks, prices, 35)
