select order_id from {{ ref('fct_order_items') }} where price < 0 or freight < 0
union all
select order_id from {{ ref('fct_payments') }} where amount < 0
