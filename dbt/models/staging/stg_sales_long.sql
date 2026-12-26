select
    f.series_id, f.day_num, 'd_' || f.day_num::text as d_key,
    s.item_id, s.store_id, f.units_sold
from {{ source('raw', 'sales_long') }} as f
join {{ ref('stg_series') }} as s using (series_id)
