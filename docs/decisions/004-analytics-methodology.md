# Historical analytics methodology

All sales days, including zeros and pre-launch observations, are retained. The daily
price join is left-sided; revenue is a proxy (units multiplied by recorded weekly price),
not audited revenue. Unpriced positive rows and units are explicitly reported. Average
price is an unweighted mean over priced item-store-days. Active item = positive daily sales.
The store-department-day aggregate is reused for store, department and event marts.
The compact weekly aggregate is materialized to reduce repeated scans. The full enriched
fact remains a view. Demand profile is historical, not a feature as of an earlier cutoff.

High zero rate means at least 50% zero-demand days, including pre-launch days; this is a
transparent descriptive threshold, not a formal intermittent-demand classification.
Recent launch means first positive sale within the last 90 observed days. Price comparisons
use adjacent priced weeks, both with seven observed days and previous demand > 0 for
percentage change. They are descriptive and susceptible to confounding. Event comparisons
use non-event days in the same store, department and weekday, without controlling for trend,
season or other confounders. Dates with two distinct events contribute to both event groups.
Neither price nor event associations establish causality. Weekly/28-day lag correlations
are measured at aggregate level and may reflect trend, not just seasonal effects.

The forecast-monitoring mart is intentionally deferred until actual forecasts are persisted;
no fake predictions or errors are generated. The report and plots are rebuilt from PostgreSQL.
Review applicable M5 data terms before publishing derived outputs.
