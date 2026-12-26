"""Read small SQL aggregates and create reproducible charts and actual findings."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from sqlalchemy import text
from m5_retail.database.connection import get_engine

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots" / "analytics"
REPORT = ROOT / "docs" / "analytics_findings.md"


def query(conn, sql):
    return pd.read_sql_query(text(sql), conn)


def save(ax, title, ylabel, name, xlabel=""):
    ax.set_title(title, loc="left", fontweight="bold")
    ax.set_ylabel(ylabel)
    ax.set_xlabel(xlabel)
    ax.grid(axis="y", alpha=0.2)
    fig = ax.get_figure()
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=160, bbox_inches="tight")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    engine = get_engine()
    try:
        with engine.connect() as conn:
            daily = query(conn, """
                select sales_date, state_id, sum(units) as units
                from analytics.mart_store_daily group by 1,2 order by 1,2
            """)
            store = query(conn, """
                select store_id, sum(units) as units, sum(revenue_proxy) as revenue,
                    sum(unpriced_units) as unpriced_units
                from analytics.mart_store_daily group by 1 order by revenue desc
            """)
            category = query(conn, """
                select cat_id, sum(units) as units, sum(revenue_proxy) as revenue
                from analytics.mart_category_daily group by 1 order by units desc
            """)
            weekday = query(conn, """
                with daily as (
                    select sales_date, cat_id, sum(units) as units
                    from analytics.mart_category_daily group by 1,2
                )
                select cat_id, extract(isodow from sales_date)::int as weekday,
                    avg(units) as mean_units from daily group by 1,2 order by 1,2
            """)
            demand = query(conn, """
                select series_id, cat_id, zero_rate, cv, age_days, active_days
                from analytics.mart_demand_profile
            """)
            prices = query(conn, """
                select sum(increases) as increases, sum(decreases) as decreases,
                    sum(increase_comparisons) as n_up, sum(decrease_comparisons) as n_down,
                    sum(avg_demand_change_increase * increase_comparisons) /
                        nullif(sum(increase_comparisons), 0) as up,
                    sum(avg_demand_change_decrease * decrease_comparisons) /
                        nullif(sum(decrease_comparisons), 0) as down
                from analytics.mart_price_behavior
            """).iloc[0]
            events = query(conn, """
                select event_name, min(event_days) as min_days,
                    sum(event_units) / nullif(sum(expected_units), 0) - 1 as relative_demand
                from analytics.mart_event_impact group by 1
                having min(event_days) >= 3 and sum(expected_units) > 0
                order by abs(sum(event_units) / sum(expected_units) - 1) desc, event_name
                limit 10
            """)
            audit = query(conn, """
                select run_id::text, source_sales_units from raw.load_audit
                order by completed_at desc limit 1
            """).iloc[0]
    finally:
        engine.dispose()

    daily["sales_date"] = pd.to_datetime(daily["sales_date"])
    wide = daily.pivot(index="sales_date", columns="state_id", values="units").sort_index()
    monthly = wide.resample("MS").mean()
    save(monthly.plot(figsize=(10, 4.8)), "Average daily demand by month and state",
         "Mean daily units", "01_state_monthly.png", "Month (partial months included)")
    save(store.set_index("store_id")["revenue"].div(1e6).plot.bar(figsize=(9, 4.8)),
         "Store revenue proxy over observed history", "USD millions", "02_store_revenue.png", "Store")
    w = weekday.pivot(index="weekday", columns="cat_id", values="mean_units")
    w.index = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    save(w.plot(figsize=(9, 4.8), marker="o"), "Typical weekday demand by category",
         "Mean daily units", "03_weekday_demand.png", "Weekday")
    save(demand["zero_rate"].mul(100).plot.hist(bins=25, figsize=(9, 4.8)),
         "Distribution of series zero-demand rates", "Item-store series", "04_zero_rate.png", "Zero-demand days (%)")
    seg = demand.assign(high_zero=demand.zero_rate >= 0.5).groupby("cat_id")["high_zero"].mean() * 100
    save(seg.plot.bar(figsize=(8, 4.8)), "High-zero-rate series by category", "Share of series (%)",
         "05_high_zero_by_category.png", "Category")
    comparison = pd.Series({"Price increase": prices["up"], "Price decrease": prices["down"]}, dtype=float) * 100
    save(comparison.plot.bar(figsize=(8, 4.8), rot=0), "Mean demand change in adjacent priced weeks",
         "Mean relative change (%)", "06_price_association.png", "Descriptive comparison; prior units > 0")
    if events.empty:
        raise RuntimeError("No events with at least three observed occurrences.")
    save(events.sort_values("relative_demand").set_index("event_name")["relative_demand"].mul(100).plot.barh(figsize=(9, 6)),
         "Largest event-day demand deviations (at least 3 occurrences)", "Event", "07_event_impact.png",
         "Relative to same-weekday non-event baseline (%)")
    system = wide.sum(axis=1)
    correlations = pd.Series({lag: system.autocorr(lag=lag) for lag in range(1, 57)})
    save(correlations.plot(figsize=(9, 4.8)), "Aggregate demand autocorrelation",
         "Pearson lag correlation", "08_lag_correlation.png", "Lag (days)")

    n = len(demand)
    high = int((demand.zero_rate >= 0.5).sum())
    recent = int((demand.age_days <= 90).sum())
    never = int((demand.active_days == 0).sum())
    units = int(store.units.sum())
    if units != int(audit.source_sales_units):
        raise RuntimeError("Report totals differ from the ingestion audit.")
    unpriced = int(store.unpriced_units.sum())
    top = store.iloc[0]
    cat = category.iloc[0]
    event = events.iloc[0]
    lines = [
        "# Historical retail analytics: measured findings", "",
        f"Source ingestion run: `{audit.run_id}`.",
        f"Period: {wide.index.min().date()} to {wide.index.max().date()}.",
        f"Observed sales: {units:,} units across {n:,} item-store series.", "",
        "## Findings", "",
        f"- Largest store by recorded revenue proxy: {top.store_id} (${top.revenue:,.2f}).",
        f"- Largest category by units: {cat.cat_id} ({cat.units:,.0f} units).",
        f"- Total recorded revenue proxy: ${store.revenue.sum():,.2f}; {unpriced:,} units "
        "have no recorded weekly price and are excluded from this proxy.",
        f"- {high:,} series ({high/n:.1%}) have at least 50% zero-demand days, "
        f"including pre-launch days; {never:,} never sold; {recent:,} first sold within the last 90 days.",
        f"- Aggregate lag-7 and lag-28 correlations: {correlations[7]:.3f}, {correlations[28]:.3f}. "
        "These correlations can reflect trend as well as seasonal effects.",
        f"- Adjacent priced weeks: {int(prices.increases):,} increases, {int(prices.decreases):,} decreases. "
        f"Among full weeks with positive prior demand, mean relative demand change was "
        f"{prices.up:.1%} after increases (n={int(prices.n_up):,}) and "
        f"{prices.down:.1%} after decreases (n={int(prices.n_down):,}).",
        f"- Largest absolute event deviation among events observed at least three times: "
        f"{event.event_name} ({event.relative_demand:+.1%} versus weekday-matched non-event days).", "",
        "Price and event associations are not causal estimates. Forecast monitoring will be added after forecasts are persisted.",
        "See `decisions/004-analytics-methodology.md` for definitions and limitations.", "",
        "## Charts", "",
    ]
    for name in sorted(OUT.glob("[0-9][0-9]_*.png")):
        lines.append(f"![{name.stem}](screenshots/analytics/{name.name})")
        lines.append("")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:16]))
    print(f"\nFindings: {REPORT}\nCharts: {OUT}")


if __name__ == "__main__":
    main()
