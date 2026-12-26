-- Synthetic data only: 2 item-store series, 112 observed days, 140 calendar days.
insert into raw.calendar (d_key,calendar_date,wm_yr_wk,weekday,wday,month,year,
 event_name_1,event_type_1,snap_ca,snap_tx,snap_wi)
select 'd_'||d, date '2011-01-29'+(d-1), 11101+(d-1)/7,
 trim(to_char(date '2011-01-29'+(d-1),'Day')), (d-1)%7+1,
 extract(month from date '2011-01-29'+(d-1)),2011,
 case when d=15 then 'Fixture event' end, case when d=15 then 'Cultural' end,
 d%2, (d+1)%2,0 from generate_series(1,140) d;
insert into raw.sales_series values
 (1,'fixture_food_CA_1','FOODS_1_001','FOODS_1','FOODS','CA_1','CA'),
 (2,'fixture_hobby_TX_1','HOBBIES_1_001','HOBBIES_1','HOBBIES','TX_1','TX');
insert into raw.sales_long select s.series_id,d,(d+s.series_id)%5
 from raw.sales_series s cross join generate_series(1,112) d;
insert into raw.sell_prices select s.store_id,s.item_id,w, 2+(w%3)*0.25
 from raw.sales_series s cross join generate_series(11101,11120) w;
insert into raw.load_audit(run_id,started_at,calendar_rows,series_rows,price_rows,sales_rows,
 source_sales_units,loaded_sales_units,duration_seconds)
 select '00000000-0000-4000-8000-000000000001',now(),140,2,40,count(*),sum(units_sold),sum(units_sold),0
 from raw.sales_long;
