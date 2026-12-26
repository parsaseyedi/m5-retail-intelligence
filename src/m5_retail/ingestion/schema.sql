CREATE SCHEMA IF NOT EXISTS raw;
CREATE TABLE IF NOT EXISTS raw.calendar (
    d_key TEXT NOT NULL UNIQUE,
    day_num SMALLINT GENERATED ALWAYS AS (substring(d_key FROM 3)::SMALLINT) STORED PRIMARY KEY,
    calendar_date DATE NOT NULL UNIQUE,
    wm_yr_wk INTEGER NOT NULL, weekday TEXT NOT NULL,
    wday SMALLINT NOT NULL CHECK (wday BETWEEN 1 AND 7),
    month SMALLINT NOT NULL CHECK (month BETWEEN 1 AND 12), year SMALLINT NOT NULL,
    event_name_1 TEXT, event_type_1 TEXT, event_name_2 TEXT, event_type_2 TEXT,
    snap_ca SMALLINT NOT NULL CHECK (snap_ca IN (0,1)),
    snap_tx SMALLINT NOT NULL CHECK (snap_tx IN (0,1)),
    snap_wi SMALLINT NOT NULL CHECK (snap_wi IN (0,1)),
    CHECK (day_num BETWEEN 1 AND 1969)
);
CREATE TABLE IF NOT EXISTS raw.sales_series (
    series_id INTEGER PRIMARY KEY, source_id TEXT NOT NULL UNIQUE,
    item_id TEXT NOT NULL, dept_id TEXT NOT NULL, cat_id TEXT NOT NULL,
    store_id TEXT NOT NULL, state_id TEXT NOT NULL,
    UNIQUE (store_id,item_id),
    CHECK (cat_id IN ('FOODS','HOBBIES','HOUSEHOLD')),
    CHECK (state_id IN ('CA','TX','WI'))
);
CREATE TABLE IF NOT EXISTS raw.sell_prices (
    store_id TEXT NOT NULL, item_id TEXT NOT NULL, wm_yr_wk INTEGER NOT NULL,
    sell_price NUMERIC NOT NULL CHECK (sell_price > 0),
    PRIMARY KEY (store_id,item_id,wm_yr_wk)
);
CREATE TABLE IF NOT EXISTS raw.sales_long (
    series_id INTEGER NOT NULL,
    day_num SMALLINT NOT NULL CHECK (day_num BETWEEN 1 AND 1941),
    units_sold INTEGER NOT NULL CHECK (units_sold >= 0),
    PRIMARY KEY (series_id,day_num)
);
CREATE TABLE IF NOT EXISTS raw.load_audit (
    run_id UUID PRIMARY KEY, started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    calendar_rows BIGINT NOT NULL, series_rows BIGINT NOT NULL,
    price_rows BIGINT NOT NULL, sales_rows BIGINT NOT NULL,
    source_sales_units BIGINT NOT NULL, loaded_sales_units BIGINT NOT NULL,
    duration_seconds DOUBLE PRECISION NOT NULL
);