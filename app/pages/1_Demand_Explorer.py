import plotly.express as px
import streamlit as st
from ui_common import page, query, number, export

page('Demand Explorer', 'Intermittency, seasonality, prices and event associations')
cat = st.sidebar.selectbox('Category', ['All']+query('select distinct cat_id from core.dim_product order by cat_id').cat_id.tolist())
stores = query('select store_id from core.dim_store order by store_id').store_id.tolist()
store = st.sidebar.selectbox('Store', ['All']+stores)
p = {'cat':cat,'store':store}
profiles = query('''select series_id,item_id,store_id,cat_id,dept_id,total_units,zero_rate,mean_units,
    std_units,cv,first_sale,last_sale,recency_days,recent_28_units,demand_segment
    from analytics.mart_demand_profile where (:cat='All' or cat_id=:cat)
    and (:store='All' or store_id=:store) order by total_units desc''',p)
if profiles.empty:
    st.warning('No matching series.'); st.stop()
c = st.columns(3)
c[0].metric('Series',number(len(profiles)))
c[1].metric('Mean zero-demand rate',number(100*profiles.zero_rate.mean(),1)+'%')
c[2].metric('Series with ≥50% zeros',number(100*(profiles.zero_rate>=.5).mean(),1)+'%')
a,b=st.columns(2)
a.plotly_chart(px.histogram(profiles,x='zero_rate',nbins=25,color='cat_id',title='Zero-demand distribution'),use_container_width=True)
weekday=query('''select d.wday,d.weekday,a.cat_id,avg(a.units) as avg_store_department_units
    from analytics.int_store_department_daily a join core.dim_date d using(day_num)
    where (:cat='All' or a.cat_id=:cat) and (:store='All' or a.store_id=:store)
    group by 1,2,3 order by 1,3''',p)
b.plotly_chart(px.line(weekday,x='weekday',y='avg_store_department_units',color='cat_id',markers=True,title='Mean store-department demand by weekday'),use_container_width=True)
price=query('''select cat_id, sum(increases) as price_increases,sum(decreases) as price_decreases,
    sum(avg_demand_change_increase*increase_comparisons)/nullif(sum(increase_comparisons),0) as demand_change_after_increase,
    sum(avg_demand_change_decrease*decrease_comparisons)/nullif(sum(decrease_comparisons),0) as demand_change_after_decrease
    from analytics.mart_price_behavior where (:cat='All' or cat_id=:cat) and (:store='All' or store_id=:store) group by cat_id''',p)
st.subheader('Price changes and demand')
st.dataframe(price,hide_index=True,use_container_width=True)
st.caption('Relative demand changes use adjacent full observed weeks and nonzero prior demand; associations are not causal estimates.')
events=query('''select event_name,event_type,sum(matched_days) as matched_cells,
    sum(event_units)/nullif(sum(expected_units),0)-1 as relative_demand
    from analytics.mart_event_impact where (:cat='All' or cat_id=:cat) and (:store='All' or store_id=:store)
    group by 1,2 having sum(expected_units)>0 order by relative_demand desc''',p)
st.plotly_chart(px.bar(events,x='relative_demand',y='event_name',color='event_type',orientation='h',title='Event demand vs weekday-matched non-event baseline'),use_container_width=True)
st.subheader('Item-store drill-down')
labels={r.series_id:f'{r.item_id} | {r.store_id}' for r in profiles.itertuples()}
sid=st.selectbox('Series',profiles.series_id.tolist(),format_func=labels.get)
series=query('''select sales_date,units_sold,sell_price from analytics.int_daily_enriched
    where series_id=:sid order by sales_date''',{'sid':int(sid)})
a,b=st.columns(2)
a.plotly_chart(px.line(series,x='sales_date',y='units_sold',title='Historical daily units'),use_container_width=True)
b.plotly_chart(px.line(series,x='sales_date',y='sell_price',title='Listed price'),use_container_width=True)
st.dataframe(profiles,hide_index=True,use_container_width=True)
export(profiles,'demand_profiles')
