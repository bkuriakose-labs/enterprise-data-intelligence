select
    i.order_id,
    i.item_number,
    i.product_id,
    i.seller_id,
    c.customer_unique_id as customer_key,
    o.status as order_status,
    o.purchased_at,
    i.price,
    i.freight
from {{ ref('stg_order_items') }} as i
join {{ ref('stg_orders') }} as o on o.order_id = i.order_id
join {{ ref('stg_customers') }} as c on c.customer_id = o.customer_id
