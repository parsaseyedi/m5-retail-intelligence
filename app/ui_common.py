"""Shared, read-only database access and presentation for M5 Retail Intelligence."""
import pandas as pd
import streamlit as st
from sqlalchemy import text
from m5_retail.database.connection import get_engine


@st.cache_resource
def engine():
    return get_engine()


@st.cache_data(ttl=300, max_entries=128, show_spinner=False)
def query(sql, params=None):
    with engine().connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        conn.execute(text("SET LOCAL statement_timeout = '120s'"))
        return pd.read_sql_query(text(sql), conn, params=params or {})


def page(title, subtitle):
    st.set_page_config(page_title=f'{title} | M5 Retail Intelligence', page_icon='📊', layout='wide')
    st.sidebar.title('M5 | Retail intelligence')
    st.sidebar.caption('Historical retail analytics · Forecast evaluation')
    if st.sidebar.button('Refresh database queries'):
        query.clear()
    st.title(title)
    st.caption(subtitle)


def experiment():
    choices = query('''select e.experiment_id::text as id, e.persisted_at,
        e.manifest->>'selected_overall' as selected_overall,
        e.manifest->>'selected_lightgbm' as selected_lightgbm
        from ml.forecast_experiment e
        where e.ingestion_run_id = (select run_id from raw.load_audit order by completed_at desc limit 1)
        order by e.persisted_at desc''')
    if choices.empty:
        st.warning('No persisted experiment matches the latest ingestion. Run Phase 8.')
        st.stop()
    labels = {r.id: f'{r.persisted_at:%Y-%m-%d %H:%M} | {r.id[:8]}' for r in choices.itertuples()}
    selected = st.sidebar.selectbox('Experiment', choices.id.tolist(), format_func=labels.get)
    return selected


def runs(eid, scope):
    return query('''select run_id::text as run_id, model_name, fold, training_cutoff, cutoff_day,
        model_version, feature_version, train_start_day, horizon, git_sha, created_at
        from ml.forecast_run where experiment_id = cast(:eid as uuid) and scope = :scope
        order by cutoff_day, model_name''', {'eid': eid, 'scope': scope})


def number(value, digits=0):
    return '—' if pd.isna(value) else f'{value:,.{digits}f}'


def export(frame, name):
    st.download_button('Download table (CSV)', frame.to_csv(index=False).encode('utf-8'),
                       file_name=f'{name}.csv', mime='text/csv', key=f'csv_{name}')
