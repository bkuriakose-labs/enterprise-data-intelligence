{{ config(indexes=[{'columns': ['order_id']}, {'columns': ['product_id']}, {'columns': ['seller_id']}]) }}

{{ config(post_hook="{{ seller_region_policy(['edi_regional_sp'], ['edi_analyst', 'edi_finance']) }}") }}

select
    i.order_id,
    i.item_number,
    i.product_id,
    i.seller_id,
    s.state as seller_state,
    c.customer_unique_id as customer_key,
    o.status as order_status,
    o.purchased_at,
    i.price,
    i.freight
from {{ ref('stg_order_items') }} as i
join {{ ref('stg_orders') }} as o on o.order_id = i.order_id
join {{ ref('stg_customers') }} as c on c.customer_id = o.customer_id
join {{ ref('stg_sellers') }} as s on s.seller_id = i.seller_id
