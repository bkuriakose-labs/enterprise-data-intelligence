select
    order_id,
    payment_sequential::int as payment_number,
    payment_type,
    payment_installments::int as installments,
    payment_value::numeric(12, 2) as amount
from {{ source('raw', 'order_payments') }}
