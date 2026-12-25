{{ config(indexes=[{'columns': ['product_id'], 'unique': True}]) }}

{{ config(post_hook="{{ grant_select(['edi_analyst', 'edi_finance', 'edi_regional_sp']) }}") }}

select * from {{ ref('stg_products') }}
