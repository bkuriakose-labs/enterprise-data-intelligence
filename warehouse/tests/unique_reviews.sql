select review_id, order_id from {{ ref('fct_reviews') }}
group by 1, 2 having count(*) > 1
