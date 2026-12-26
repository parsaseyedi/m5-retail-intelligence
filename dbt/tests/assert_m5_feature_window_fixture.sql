-- Synthetic multi-series test; mutate current/future sales without changing features at day 4.
with fixture as (
    select * from (values (1,1,0),(1,2,2),(1,3,4),(1,4,999),(1,5,1000),
                          (2,1,8),(2,2,0),(2,3,0),(2,4,7)) v(series_id,day_num,units_sold)
), history as (
    select *, {{ m5_demand_columns() }} from fixture window {{ m5_demand_windows() }}
), changed as (
    select series_id, day_num, case when day_num >= 4 then 12345 else units_sold end as units_sold
    from fixture
), changed_history as (
    select *, {{ m5_demand_columns() }} from changed window {{ m5_demand_windows() }}
)
select h.series_id, h.day_num from history h join changed_history c using (series_id,day_num)
where h.day_num = 4 and (
    h.lag_1 is distinct from c.lag_1 or h.rolling_mean_7 is distinct from c.rolling_mean_7
    or h.first_sale_day is distinct from c.first_sale_day
    or h.last_sale_day is distinct from c.last_sale_day
    or h.lag_7 is not null
    or h.lag_1 is distinct from case h.series_id when 1 then 4 else 0 end
    or abs(h.rolling_mean_7 - case h.series_id when 1 then 2.0 else 8.0/3 end) > 0.000001
    or abs(h.rolling_zero_rate_7 - case h.series_id when 1 then 1.0/3 else 2.0/3 end) > 0.000001
    or h.first_sale_day is distinct from case h.series_id when 1 then 2 else 1 end
    or h.last_sale_day is distinct from case h.series_id when 1 then 3 else 1 end
)
