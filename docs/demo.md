# 3-minute demo walkthrough

1. (0:00–0:25) Show Executive Overview: units, revenue proxy, date/store filters. Explain that listed price times units is not reported revenue.
2. (0:25–0:55) Show Demand Explorer: zero-demand rate, weekly seasonality, one item-store, price/event associations (not causality).
3. (0:55–1:35) Show Model Runs: four fixed origins, two LightGBM configurations and four baselines. Explain the 180-day label window, earlier feature history, and why WRMSSE matters.
4. (1:35–2:10) Show Forecast Quality: select the Poisson holdout, compare actual versus forecast, horizon error and segment bias. Explain recursive forecasts and why holdout was not used for model selection.
5. (2:10–2:40) Show Data Quality and architecture: reconciled counts, dbt lineage, run registry, isolated fixture CI.
6. (2:40–3:00) Explain limitations and what you would add in production. Close with the measured performance improvement.

Save a recording externally and link it from README after verifying the link. Add actual dashboard screenshots to `docs/screenshots/app/` (executive.png, demand.png, forecast.png, runs.png, quality.png). Do not include passwords, personal paths, or raw row-level exports. The walkthrough is not a recorded demo.
