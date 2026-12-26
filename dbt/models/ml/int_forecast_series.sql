{{ config(materialized='table', indexes=[{'columns': ['series_id'], 'unique': true}, {'columns': ['item_id', 'store_id'], 'unique': true}]) }}
select s.series_id, s.item_id, s.store_id, p.dept_id, p.cat_id, l.state_id
from {{ ref('dim_series') }} s
join {{ ref('dim_product') }} p using (item_id)
join {{ ref('dim_store') }} l using (store_id)
