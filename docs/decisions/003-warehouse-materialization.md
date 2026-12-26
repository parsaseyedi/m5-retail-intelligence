# Warehouse materialization and grain

The raw COPY pipeline retains all historical sales observations in `raw.sales_long`.
The staging layer uses views. Core dimensions are physical tables with unique indexes;
core facts are views to avoid duplicating tens of millions of rows on a local Docker host.
This preserves the full logical star schema and avoids extra fact storage. Query plans
and actual timings will determine whether a later fact or feature should be materialized.
The raw source primary keys enforce the physical fact grain; singular dbt tests verify
logical fact grain, row coverage, domain validity and reconciled sales totals.
The custom dbt schema naming macro intentionally targets exact local schema names;
use an isolated database for CI or concurrent development, not this shared target.

```mermaid
erDiagram
    DIM_PRODUCT ||--o{ DIM_SERIES : item_id
    DIM_STORE ||--o{ DIM_SERIES : store_id
    DIM_SERIES ||--o{ FACT_DAILY_SALES : series_id
    DIM_DATE ||--o{ FACT_DAILY_SALES : day_num
    DIM_SERIES ||--o{ FACT_WEEKLY_PRICE : series_id
```

Weekly prices join to daily dates via `wm_yr_wk`; this is not a unique date key.
A daily enrichment model must use a left join so pre-launch observations with no
available price remain in the sales series. Never replace missing prices with zero
without an explicit business rule. The 28 future calendar dates are not historical sales.

Build: `python scripts/build_warehouse.py` (after successful raw ingestion).
The runner reads `.env`, passes secrets only in process environment, runs dbt debug,
run, test, and docs generate. Actual test results are generated locally.
