# Historical retail analytics: measured findings

Source ingestion run: `60308088-71db-4939-8c93-a5200253e532`.
Period: 2011-01-29 to 2016-05-22.
Observed sales: 66,927,173 units across 30,490 item-store series.

## Findings

- Largest store by recorded revenue proxy: CA_3 ($32,699,137.67).
- Largest category by units: FOODS (45,922,427 units).
- Total recorded revenue proxy: $191,577,546.04; 0 units have no recorded weekly price and are excluded from this proxy.
- 23,852 series (78.2%) have at least 50% zero-demand days, including pre-launch days; 0 never sold; 0 first sold within the last 90 days.
- Aggregate lag-7 and lag-28 correlations: 0.816, 0.844. These correlations can reflect trend as well as seasonal effects.
- Adjacent priced weeks: 44,696 increases, 33,361 decreases. Among full weeks with positive prior demand, mean relative demand change was 58.8% after increases (n=33,795) and 41.8% after decreases (n=21,511).
- Largest absolute event deviation among events observed at least three times: Christmas (-100.0% versus weekday-matched non-event days).

Price and event associations are not causal estimates. Forecast monitoring will be added after forecasts are persisted.
See `decisions/004-analytics-methodology.md` for definitions and limitations.

## Charts

![01_state_monthly](screenshots/analytics/01_state_monthly.png)

![02_store_revenue](screenshots/analytics/02_store_revenue.png)

![03_weekday_demand](screenshots/analytics/03_weekday_demand.png)

![04_zero_rate](screenshots/analytics/04_zero_rate.png)

![05_high_zero_by_category](screenshots/analytics/05_high_zero_by_category.png)

![06_price_association](screenshots/analytics/06_price_association.png)

![07_event_impact](screenshots/analytics/07_event_impact.png)

![08_lag_correlation](screenshots/analytics/08_lag_correlation.png)

