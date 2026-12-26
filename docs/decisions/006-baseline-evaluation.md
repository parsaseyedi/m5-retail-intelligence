# Fixed-origin baselines and M5-style evaluation

## Temporal protocol

Four expanding 28-day backtests end at training cutoffs 1801, 1829, 1857, 1885. The final holdout (cutoff 1913, target days 1914-1941) is not read or scored in the default run. Only invoke `python scripts/run_baselines.py --holdout` after freezing model selection. All 30,490 item-store series, including zero sales, participate. Training history begins at day 1.

Naive-1 repeats the last observed unit value; seasonal naive 7 and 28 repeat the last observed seasonal cycle; recent mean 28 repeats the arithmetic mean of the last 28 observed days. All are fixed-origin forecasts. No forecast uses actual values after its cutoff.

## Metric contract

The 12 official M5 aggregation levels comprise 42,840 series. Aggregate both actuals and forecasts before calculating each aggregate error. RMSSE uses the mean squared one-step difference after the first positive sale, excluding the pre-launch jump. Weight each series by its historical dollar sales (units times weekly price over the last 28 days of the fold's training period). Weights sum to one within each level; each level has weight 1/12 overall. Missing prices with positive sales trigger failure, not silent imputation. Missing prices on zero-unit days contribute zero dollars. MAE, RMSE and signed bias (forecast minus actual) on the overall row describe bottom-level daily observations; the unweighted RMSSE mean uses bottom-level series with positive finite scale. Level rows use their own aggregate grain.

Undefined or zero scales with zero dollar weight contribute nothing to WRMSSE. If any positive-weight series has an undefined or zero scale, report a clearly flagged operational WRMSSE using a 1 unit-squared scale fallback for that series, its weight mass, and a count; strict WRMSSE is then undefined (NaN). Never report a fallback-adjusted score as an exact competition score. Fold summary reports mean and sample standard deviation; strict mean is undefined if any fold is undefined. This implementation follows the published M5 metric structure, but is not yet independently benchmarked against organizer outputs.

Reference: M5 Competitors Guide, 10 March 2020, https://storage.googleapis.com/kaggle-forum-message-attachments/772349/15032/M5-Competitors-Guide-Final-10-March-2020.pdf

## Reproduction and artifacts

Run `python -m pytest tests/unit/test_m5_baselines_metrics.py -q` then `python scripts/run_baselines.py`. PostgreSQL reads use a repeatable-read read-only transaction. Integer historical matrix uses about 223 MiB at 1913 days; a contiguous cutoff slice is needed for sparse aggregation, and scales are computed in blocks. No new database copies of historical sales. Local gitignored `artifacts/baselines/backtest_*/` contains series IDs and metadata, fold NPZs with forecasts and actuals (one row per series, one column per horizon day), dollar weights, aggregate and segment metrics, summary, charts and manifest. A `.partial` folder indicates an unfinished run. Phase 8 will persist these results to PostgreSQL, using the same evaluator for LightGBM. The manifest references the ingestion audit and code revision if available. No raw-data redistribution.
