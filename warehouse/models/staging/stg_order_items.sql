select
    order_id,
    order_item_id::int as item_number,
    product_id,
    seller_id,
    shipping_limit_date::timestamp as ship_by,
    price::numeric(12, 2) as price,
    freight_value::numeric(12, 2) as freight
from {{ source('raw', 'order_items') }}
