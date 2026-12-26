{{ config(indexes=[{'columns': ['store_id'], 'unique': true}]) }}
select distinct store_id, state_id
from {{ ref('stg_series') }}
