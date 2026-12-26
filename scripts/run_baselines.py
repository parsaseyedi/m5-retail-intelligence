"""Run four expanding M5 backtests and persist reproducible local artifacts."""
import argparse
import csv
import json
import platform
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy
from sqlalchemy import text

from m5_retail.config import PROJECT_ROOT
from m5_retail.database.connection import get_engine
from m5_retail.evaluation.data import read_history, read_price_weights
from m5_retail.evaluation.hierarchy import make_hierarchy
from m5_retail.evaluation.metrics import evaluate_fold
from m5_retail.forecasting.baselines import (
    BACKTEST_CUTOFFS, HOLDOUT_CUTOFF, HORIZON, make_baselines,
)


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def extra_metrics(actual, predictions, metadata):
    """Bottom-level segments and horizon diagnostics; not hierarchical WRMSSE."""
    records = []
    for name, pred in predictions.items():
        error = pred - actual
        for column in ("state_id", "store_id", "cat_id", "dept_id"):
            labels = np.asarray([row[column] for row in metadata])
            for key in sorted(set(labels)):
                x = error[labels == key]
                records.append({"model": name, "segment_type": column, "segment": key,
                                "n_observations": x.size, "mae": float(np.abs(x).mean()),
                                "rmse": float(np.sqrt(np.mean(x ** 2))), "bias": float(x.mean())})
        for day in range(error.shape[1]):
            x = error[:, day]
            records.append({"model": name, "segment_type": "horizon", "segment": str(day + 1),
                            "n_observations": x.size, "mae": float(np.abs(x).mean()),
                            "rmse": float(np.sqrt(np.mean(x ** 2))), "bias": float(x.mean())})
    return records


def charts(frame, summary, folder):
    fig, ax = plt.subplots(figsize=(10, 5))
    ordered = summary.sort_values("mean_wrmsse")
    ax.barh(ordered.model, ordered.mean_wrmsse, xerr=ordered.std_wrmsse.fillna(0))
    ax.invert_yaxis()
    ax.set_xlabel("WRMSSE (lower is better)")
    ax.set_title("M5 baseline comparison | mean and fold standard deviation")
    fig.tight_layout()
    fig.savefig(folder / "baseline_comparison.png", dpi=160)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 5))
    for model, group in frame.groupby("model"):
        group = group.sort_values("cutoff")
        ax.plot(group.cutoff, group.wrmsse, marker="o", label=model)
    ax.set_xlabel("Training cutoff (M5 day)")
    ax.set_ylabel("WRMSSE")
    ax.set_title("Forecast performance by origin")
    ax.set_xticks(sorted(frame.cutoff.unique()))
    ax.legend()
    fig.tight_layout()
    fig.savefig(folder / "baseline_by_fold.png", dpi=160)
    plt.close(fig)


def git_revision():
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT,
                          capture_output=True, text=True, check=False)
    if proc.returncode:
        return None
    return proc.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout", action="store_true", help="Score ONLY final holdout after model selection.")
    args = parser.parse_args()
    cutoffs = (HOLDOUT_CUTOFF,) if args.holdout else BACKTEST_CUTOFFS
    scope = "holdout" if args.holdout else "backtest"
    started = time.perf_counter()
    engine = get_engine()
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
            with conn.begin():
                conn.execute(text("SET TRANSACTION READ ONLY"))
                audit = conn.execute(text("""
                    select run_id::text, sales_rows, source_sales_units, loaded_sales_units
                    from raw.load_audit order by completed_at desc limit 1
                """)).mappings().one()
                if audit["sales_rows"] != 59181090 or audit["source_sales_units"] != audit["loaded_sales_units"]:
                    raise RuntimeError("Raw ingestion audit did not pass.")
                ids, metadata, history = read_history(conn, max(cutoffs) + HORIZON)
                dollars = read_price_weights(conn, history, cutoffs)
    finally:
        engine.dispose()
    hierarchy = make_hierarchy(metadata)
    print("Hierarchy verified:", ", ".join(f"{l.name}={len(l.keys):,}" for l in hierarchy))
    run_id = str(uuid.uuid4())
    root = PROJECT_ROOT / "artifacts" / "baselines"
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = f"{scope}_{stamp}_{run_id[:8]}"
    temporary = root / (name + ".partial")
    destination = root / name
    temporary.mkdir()
    write_csv(temporary / "series.csv", metadata)
    metrics = []
    segments = []
    for index, cutoff in enumerate(cutoffs, start=1):
        fold = "holdout" if args.holdout else f"fold_{index}"
        print(f"\n{fold}: training d_1..d_{cutoff}, evaluation d_{cutoff+1}..d_{cutoff+HORIZON}", flush=True)
        train = np.ascontiguousarray(history[:, :cutoff])
        predictions = make_baselines(train)
        actual = np.ascontiguousarray(history[:, cutoff:cutoff + HORIZON])
        rows, _ = evaluate_fold(train, actual, predictions, hierarchy, dollars[cutoff])
        del train
        metrics.extend({"fold": fold, "cutoff": cutoff, **row} for row in rows)
        segments.extend({"fold": fold, "cutoff": cutoff, **row}
                        for row in extra_metrics(actual, predictions, metadata))
        np.savez_compressed(temporary / f"{fold}.npz", series_id=ids,
                            forecast_day=np.arange(cutoff+1, cutoff+HORIZON+1, dtype=np.int16),
                            actual=actual, dollar_sales_28=dollars[cutoff], **predictions)
        for row in sorted((r for r in rows if r["level"] == "overall"), key=lambda r: r["wrmsse"]):
            print(f"  {row['model']:20s} WRMSSE={row['wrmsse']:.6f}  MAE={row['mae']:.4f}  "
                  f"RMSE={row['rmse']:.4f}  Bias={row['bias']:+.4f}  "
                  f"Scale fallback={row['n_positive_weight_invalid_scale']}", flush=True)
        if any(r["n_positive_weight_invalid_scale"] for r in rows):
            print("  NOTE: operational WRMSSE uses the documented scale fallback; strict score is undefined.")
    write_csv(temporary / "metrics.csv", metrics)
    write_csv(temporary / "segment_metrics.csv", segments)
    overall = pd.DataFrame(metrics).query("level == 'overall'").copy()
    summary = overall.groupby("model", as_index=False).agg(
        mean_wrmsse=("wrmsse", "mean"), std_wrmsse=("wrmsse", "std"),
        mean_strict_wrmsse=("strict_wrmsse", "mean"),
        strict_fold_count=("strict_wrmsse", "count"),
        mean_mae=("mae", "mean"), mean_rmse=("rmse", "mean"),
        mean_rmsse=("rmsse", "mean"), mean_bias=("bias", "mean"),
        fallback_series_fold_count=("n_positive_weight_invalid_scale", "sum"),
        folds=("fold", "count"),
    ).sort_values("mean_wrmsse")
    summary.loc[summary.strict_fold_count != summary.folds, "mean_strict_wrmsse"] = np.nan
    summary.to_csv(temporary / "summary.csv", index=False)
    charts(overall, summary, temporary)
    manifest = {
        "run_id": run_id, "scope": scope, "cutoffs": cutoffs, "horizon": HORIZON,
        "series_count": len(ids), "hierarchy_count": sum(len(l.keys) for l in hierarchy),
        "input_ingestion_run_id": audit["run_id"], "git_sha": git_revision(),
        "python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
        "metric_policy": "m5-style-v1; scale after first positive; weights last 28 training days; 1 unit^2 fallback if positive-weight scale undefined; strict score reported separately",
        "holdout_scored": args.holdout, "duration_seconds": time.perf_counter() - started,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    (temporary / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary.rename(destination)
    print("\n" + summary.to_string(index=False, float_format=lambda x: f"{x:.6f}"))
    print(f"\nBest baseline by mean WRMSSE: {summary.iloc[0].model}")
    print(f"Results: {destination}")
    print(f"Elapsed: {manifest['duration_seconds']:.1f} seconds")
    print("PHASE 6 BASELINE EVALUATION COMPLETED SUCCESSFULLY" if not args.holdout else "FINAL HOLDOUT BASELINES COMPLETED SUCCESSFULLY")
    if not args.holdout:
        print("Final holdout d_1914..d_1941 was not read or scored.")


if __name__ == "__main__":
    main()
