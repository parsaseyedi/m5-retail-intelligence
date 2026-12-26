import pandas as pd
import plotly.express as px
import streamlit as st
from ui_common import page, query, number, export

page('Executive Overview', 'M5 Walmart historical sales | Portfolio decision-support application')
bounds = query('select min(sales_date) as lo, max(sales_date) as hi from analytics.mart_store_daily').iloc[0]
stores = query('select store_id, state_id from core.dim_store order by store_id')
state = st.sidebar.selectbox('State', ['All'] + sorted(stores.state_id.unique().tolist()))
options = stores if state == 'All' else stores[stores.state_id == state]
store = st.sidebar.selectbox('Store', ['All'] + options.store_id.tolist())
dates = st.sidebar.date_input('Historical dates', value=(bounds.lo, bounds.hi), min_value=bounds.lo, max_value=bounds.hi)
if not isinstance(dates, (tuple, list)) or len(dates) != 2:
    st.info('Choose a start and end date.'); st.stop()
params = {'lo': dates[0], 'hi': dates[1], 'state': state, 'store': store}
daily = query('''select sales_date, state_id, store_id, units, revenue_proxy, observations,
    priced_observations, unpriced_units, active_items from analytics.mart_store_daily
    where sales_date between :lo and :hi and (:state = 'All' or state_id = :state)
    and (:store = 'All' or store_id = :store) order by sales_date''', params)
if daily.empty:
    st.warning('No observations for the selection.'); st.stop()
cols = st.columns(4)
cols[0].metric('Units sold', number(daily.units.sum()))
cols[1].metric('Revenue proxy (USD)', '$'+number(daily.revenue_proxy.sum(), 2))
cols[2].metric('Priced observations', number(100*daily.priced_observations.sum()/daily.observations.sum(), 1)+'%')
cols[3].metric('Stores', number(daily.store_id.nunique()))
st.caption(f'{number(daily.unpriced_units.sum())} units have no matching price. Revenue proxy = units × listed price, not reported revenue.')
daily['month'] = pd.to_datetime(daily.sales_date).dt.to_period('M').dt.to_timestamp()
monthly = daily.groupby(['month','state_id'], as_index=False)[['units','revenue_proxy']].sum()
a,b = st.columns(2)
a.plotly_chart(px.line(monthly,x='month',y='units',color='state_id',title='Monthly demand by state'), use_container_width=True)
by_store = daily.groupby('store_id',as_index=False)[['units','revenue_proxy']].sum().sort_values('revenue_proxy',ascending=False)
b.plotly_chart(px.bar(by_store,x='store_id',y='revenue_proxy',title='Store revenue proxy'), use_container_width=True)
cat = query('''select cat_id, sum(units) as units, sum(revenue_proxy) as revenue_proxy
    from analytics.int_store_department_daily where sales_date between :lo and :hi
    and (:state = 'All' or state_id = :state) and (:store = 'All' or store_id = :store)
    group by cat_id order by units desc''', params)
st.plotly_chart(px.bar(cat,x='cat_id',y='units',color='cat_id',title='Category demand'),use_container_width=True)
st.dataframe(by_store,hide_index=True,use_container_width=True)
export(by_store,'store_summary')
