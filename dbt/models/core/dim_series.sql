{{ config(indexes=[{'columns': ['series_id'], 'unique': true}, {'columns': ['store_id', 'item_id'], 'unique': true}]) }}
select s.series_id, s.source_id, s.item_id, s.store_id
from {{ ref('stg_series') }} as s
join {{ ref('dim_product') }} as p using (item_id)
join {{ ref('dim_store') }} as l using (store_id)
