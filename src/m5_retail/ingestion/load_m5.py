import argparse
import csv
import io
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from m5_retail.config import RAW_DATA_DIR
from m5_retail.database.connection import get_engine

N_SERIES, N_DAYS, N_PRICES, N_CALENDAR = 30490, 1941, 6841121, 1969
CAL_HEADER = ['date', 'wm_yr_wk', 'weekday', 'wday', 'month', 'year', 'd',
              'event_name_1', 'event_type_1', 'event_name_2', 'event_type_2',
              'snap_CA', 'snap_TX', 'snap_WI']
PRICE_HEADER = ['store_id', 'item_id', 'wm_yr_wk', 'sell_price']
SALES_HEADER = ['id', 'item_id', 'dept_id', 'cat_id', 'store_id', 'state_id'] + [
    f'd_{n}' for n in range(1, N_DAYS + 1)
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def copy_csv(cur, name, header, target):
    with (RAW_DATA_DIR / name).open(encoding='utf-8-sig', newline='') as f:
        require(next(csv.reader(f)) == header, f'Unexpected header: {name}')
        f.seek(0)
        cur.copy_expert(f'COPY {target} FROM STDIN WITH (FORMAT CSV, HEADER TRUE)', f)


def flush_batch(cur, series_buffer, sales_buffer):
    for buffer, table in [(series_buffer, 'raw.sales_series'), (sales_buffer, 'raw.sales_long')]:
        buffer.seek(0)
        cur.copy_expert(f'COPY {table} FROM STDIN WITH (FORMAT CSV)', buffer)
        buffer.seek(0)
        buffer.truncate(0)


def load_sales(cur, batch_size):
    count, units = 0, 0
    with (RAW_DATA_DIR / 'sales_train_evaluation.csv').open(
        encoding='utf-8-sig', newline=''
    ) as f, io.StringIO() as sb, io.StringIO() as db:
        reader = csv.reader(f)
        require(next(reader) == SALES_HEADER, 'Unexpected sales header')
        sw, dw = csv.writer(sb, lineterminator='\n'), csv.writer(db, lineterminator='\n')
        for count, row in enumerate(reader, 1):
            require(len(row) == len(SALES_HEADER), f'Invalid sales row {count}')
            values = [int(x) for x in row[6:]]
            require(min(values) >= 0, f'Negative sales in row {count}')
            units += sum(values)
            sw.writerow([count, *row[:6]])
            dw.writerows((count, day, value) for day, value in enumerate(values, 1))
            if count % batch_size == 0:
                flush_batch(cur, sb, db)
                if count % (batch_size * 5) == 0:
                    print(f'Sales: {count * N_DAYS:,} / {N_SERIES * N_DAYS:,}', flush=True)
        if count % batch_size:
            flush_batch(cur, sb, db)
    require(count == N_SERIES, f'Expected {N_SERIES} series, got {count}')
    return units


def validate(cur, source_units):
    cur.execute("""SELECT count(*), count(*) FILTER (WHERE calendar_date <>
        DATE '2011-01-29' + (day_num::integer - 1)) FROM raw.calendar""")
    cal, bad = cur.fetchone()
    require(cal == N_CALENDAR and bad == 0, 'Invalid calendar coverage')
    cur.execute('''SELECT count(*), count(DISTINCT item_id), count(DISTINCT store_id),
        count(DISTINCT state_id) FROM raw.sales_series''')
    require(cur.fetchone() == (N_SERIES, 3049, 10, 3), 'Invalid series hierarchy')
    cur.execute('''SELECT count(*), count(*) FILTER (WHERE s.series_id IS NULL OR w.wm_yr_wk IS NULL)
        FROM raw.sell_prices p LEFT JOIN raw.sales_series s USING (store_id,item_id)
        LEFT JOIN (SELECT DISTINCT wm_yr_wk FROM raw.calendar) w USING (wm_yr_wk)''')
    prices, orphan = cur.fetchone()
    require(prices == N_PRICES and orphan == 0, 'Invalid price count or orphan keys')
    cur.execute('''WITH counts AS (SELECT series_id, count(*) n, sum(units_sold) units
        FROM raw.sales_long GROUP BY series_id)
        SELECT coalesce(sum(n),0), coalesce(sum(units),0),
        count(*) FILTER (WHERE s.series_id IS NULL OR n IS DISTINCT FROM 1941)
        FROM raw.sales_series s FULL OUTER JOIN counts c USING (series_id)''')
    sales, units, invalid = map(int, cur.fetchone())
    require(sales == N_SERIES * N_DAYS and invalid == 0, 'Incomplete or orphan sales series')
    require(units == source_units, 'Source and loaded sales totals differ')
    return cal, N_SERIES, prices, sales, units


def run_ingestion(batch_size=100, replace=False):
    require(batch_size > 0, 'Batch size must be positive')
    engine = get_engine()
    started_at = datetime.now(timezone.utc)
    start = time.perf_counter()
    run_id = str(uuid.uuid4())
    try:
        with closing(engine.raw_connection()) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute('SELECT pg_try_advisory_xact_lock(514001)')
                    require(cur.fetchone()[0], 'Another ingestion run is active')
                    cur.execute(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
                    cur.execute('''SELECT EXISTS (SELECT 1 FROM raw.calendar) OR
                        EXISTS (SELECT 1 FROM raw.sales_series) OR EXISTS (SELECT 1 FROM raw.sell_prices)
                        OR EXISTS (SELECT 1 FROM raw.sales_long)''')
                    existing = cur.fetchone()[0]
                    if existing and not replace:
                        raise RuntimeError('Raw data already exists. Inspect raw.load_audit; no data replaced.')
                    if existing:
                        cur.execute('TRUNCATE raw.sales_long, raw.sell_prices, raw.sales_series, raw.calendar')
                    print('Loading calendar...', flush=True)
                    copy_csv(cur, 'calendar.csv', CAL_HEADER, '''raw.calendar (calendar_date,wm_yr_wk,
                        weekday,wday,month,year,d_key,event_name_1,event_type_1,event_name_2,event_type_2,
                        snap_ca,snap_tx,snap_wi)''')
                    print('Loading all daily sales, including zeros...', flush=True)
                    source_units = load_sales(cur, batch_size)
                    print('Loading prices...', flush=True)
                    copy_csv(cur, 'sell_prices.csv', PRICE_HEADER,
                             'raw.sell_prices (store_id,item_id,wm_yr_wk,sell_price)')
                    cur.execute('ANALYZE raw.calendar; ANALYZE raw.sales_series; ANALYZE raw.sales_long; ANALYZE raw.sell_prices;')
                    print('Validating counts, coverage and source totals...', flush=True)
                    cal, series, prices, sales, units = validate(cur, source_units)
                    cur.execute('''INSERT INTO raw.load_audit (run_id,started_at,calendar_rows,series_rows,
                        price_rows,sales_rows,source_sales_units,loaded_sales_units,duration_seconds)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                        (run_id, started_at, cal, series, prices, sales, source_units, units,
                         time.perf_counter() - start))
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        print('INGESTION COMPLETED SUCCESSFULLY')
        print(f'Calendar: {cal:,}; Series: {series:,}; Prices: {prices:,}; Sales: {sales:,}')
        print(f'Source and loaded units: {units:,}; Run: {run_id}')
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch-size', type=int, default=100)
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args()
    run_ingestion(args.batch_size, args.replace)


if __name__ == '__main__':
    main()