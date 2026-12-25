{{ config(indexes=[{'columns': ['customer_key'], 'unique': True}]) }}

{{ config(post_hook="{{ grant_columns_except(['edi_analyst', 'edi_finance'], ['zip_prefix', 'city']) }}") }}

-- One row per person (customer_unique_id), not per order. Location is the one on their most
-- recent order: 39 people ordered from more than one state.
with orders as (
    select
        c.customer_unique_id,
        c.zip_prefix,
        c.city,
        c.state,
        o.purchased_at,
        row_number() over (
            partition by c.customer_unique_id order by o.purchased_at desc, o.order_id
        ) as recency
    from {{ ref('stg_orders') }} as o
    join {{ ref('stg_customers') }} as c on c.customer_id = o.customer_id
)

select
    customer_unique_id as customer_key,
    max(zip_prefix) filter (where recency = 1) as zip_prefix,
    max(city) filter (where recency = 1) as city,
    max(state) filter (where recency = 1) as state,
    count(*) as order_count,
    min(purchased_at) as first_order_at,
    max(purchased_at) as last_order_at
from orders
group by customer_unique_id
