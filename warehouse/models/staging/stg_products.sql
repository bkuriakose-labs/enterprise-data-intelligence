-- Category in English where the translation file has it; two categories have no English name,
-- and 610 products have no category at all.
select
    p.product_id,
    p.product_category_name as category_pt,
    coalesce(t.product_category_name_english, p.product_category_name) as category,
    p.product_name_lenght::int as name_length,  -- misspelt in the source
    p.product_description_lenght::int as description_length,
    p.product_photos_qty::int as photo_count,
    p.product_weight_g::int as weight_g,
    p.product_length_cm::int as length_cm,
    p.product_height_cm::int as height_cm,
    p.product_width_cm::int as width_cm
from {{ source('raw', 'products') }} as p
left join {{ source('raw', 'product_category_name_translation') }} as t
    on t.product_category_name = p.product_category_name
