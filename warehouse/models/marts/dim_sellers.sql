{{ config(indexes=[{'columns': ['seller_id'], 'unique': True}]) }}

{{ config(post_hook="{{ seller_region_policy(['edi_regional_sp'], ['edi_analyst', 'edi_finance'], column='state') }}") }}

select seller_id, zip_prefix, city, state
from {{ ref('stg_sellers') }}
