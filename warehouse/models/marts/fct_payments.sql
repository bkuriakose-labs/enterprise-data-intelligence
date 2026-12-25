{{ config(indexes=[{'columns': ['order_id']}]) }}

{{ config(post_hook="{{ grant_select(['edi_finance']) }}") }}

select
    p.order_id,
    p.payment_number,
    p.payment_type,
    p.installments,
    p.amount,
    o.status as order_status,
    o.purchased_at
from {{ ref('stg_payments') }} as p
join {{ ref('stg_orders') }} as o on o.order_id = p.order_id
