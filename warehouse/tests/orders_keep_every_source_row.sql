-- The joins in fct_orders must neither drop nor duplicate orders.
select 1
where (select count(*) from {{ ref('fct_orders') }})
   <> (select count(*) from {{ source('raw', 'orders') }})
