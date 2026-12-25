select
    review_id,
    order_id,
    review_score::int as score,
    review_comment_title as title,
    review_comment_message as message,
    review_creation_date::timestamp as created_at,
    review_answer_timestamp::timestamp as answered_at
from {{ source('raw', 'order_reviews') }}
