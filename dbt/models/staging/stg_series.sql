select series_id, source_id, item_id, dept_id, cat_id, store_id, state_id
from {{ source('raw', 'sales_series') }}
