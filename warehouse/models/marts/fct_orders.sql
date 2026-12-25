{{ config(indexes=[{'columns': ['order_id'], 'unique': True}]) }}

{{ config(post_hook=["{{ grant_columns_except(['edi_analyst'], ['payments_value', 'payment_count']) }}", "{{ grant_select(['edi_finance']) }}"]) }}

-- One row per order, with its items, payments and delivery in one place. Money is kept in its
-- parts (items, freight, payments) because "revenue" can mean more than one of them; the
-- semantic layer decides which.
with items as (
    select order_id, count(*) as item_count, sum(price) as items_value, sum(freight) as freight_value
    from {{ ref('stg_order_items') }}
    group by order_id
),

payments as (
    select order_id, count(*) as payment_count, sum(amount) as payments_value
    from {{ ref('stg_payments') }}
    group by order_id
),

reviews as (
    select order_id, count(*) as review_count
    from {{ ref('stg_reviews') }}
    group by order_id
)

select
    o.order_id,
    c.customer_unique_id as customer_key,
    c.state as customer_state,
    o.status,
    o.purchased_at,
    o.approved_at,
    o.handed_to_carrier_at,
    o.delivered_at,
    o.estimated_delivery_date,
    coalesce(i.item_count, 0) as item_count,
    coalesce(i.items_value, 0) as items_value,
    coalesce(i.freight_value, 0) as freight_value,
    coalesce(p.payment_count, 0) as payment_count,
    coalesce(p.payments_value, 0) as payments_value,
    coalesce(r.review_count, 0) as review_count,
    o.status = 'delivered' and o.delivered_at is not null as is_delivered,
    o.delivered_at::date > o.estimated_delivery_date as is_late,
    extract(epoch from o.delivered_at - o.purchased_at) / 86400.0 as delivery_days,
    -- within one centavo; payments can include instalment interest or vouchers
    i.order_id is not null and p.order_id is not null
        and abs(i.items_value + i.freight_value - p.payments_value) <= 0.01 as payments_match_items
from {{ ref('stg_orders') }} as o
join {{ ref('stg_customers') }} as c on c.customer_id = o.customer_id
left join items as i on i.order_id = o.order_id
left join payments as p on p.order_id = o.order_id
left join reviews as r on r.order_id = o.order_id
