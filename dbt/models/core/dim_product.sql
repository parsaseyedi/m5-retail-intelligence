{{ config(indexes=[{'columns': ['item_id'], 'unique': true}]) }}
select distinct item_id, dept_id, cat_id
from {{ ref('stg_series') }}
