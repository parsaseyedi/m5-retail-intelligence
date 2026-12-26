{{ config(materialized='view') }}
select s.series_id, p.item_id, p.store_id, p.wm_yr_wk, p.sell_price
from {{ ref('stg_prices') }} as p
join {{ ref('dim_series') }} as s using (item_id, store_id)
