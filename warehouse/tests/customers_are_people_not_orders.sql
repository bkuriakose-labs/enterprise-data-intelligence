-- Guards the most common counting mistake: one customer row per order instead of per person.
select 1
where (select count(*) from {{ ref('dim_customers') }})
   <> (select count(distinct customer_unique_id) from {{ ref('stg_customers') }})
