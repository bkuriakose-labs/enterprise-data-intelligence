{{ config(indexes=[{'columns': ['order_id']}]) }}

{{ config(post_hook="{{ grant_select(['edi_analyst', 'edi_finance']) }}") }}

select
    r.review_id,
    r.order_id,
    r.score,
    r.created_at,
    r.answered_at,
    r.message is not null as has_comment
from {{ ref('stg_reviews') }} as r
