-- Many points per zip prefix, some far outside Brazil: keep the median point per prefix.
select
    geolocation_zip_code_prefix as zip_prefix,
    percentile_cont(0.5) within group (order by geolocation_lat::float) as lat,
    percentile_cont(0.5) within group (order by geolocation_lng::float) as lng,
    count(*) as source_points
from {{ source('raw', 'geolocation') }}
group by geolocation_zip_code_prefix
