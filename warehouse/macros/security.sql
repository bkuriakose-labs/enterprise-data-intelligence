{#
  Grants and row policies, applied after each mart is built (dbt drops them with the old table).
  The database enforces these; the semantic layer and query checks only explain refusals early.
#}

{% macro grant_select(roles) -%}
    {% for role in roles %}grant select on {{ this }} to {{ role }};{% endfor %}
{%- endmacro %}

{# Grant every column except the listed ones: new columns stay hidden until granted. #}
{% macro grant_columns_except(roles, excluded) -%}
    {% set columns = adapter.get_columns_in_relation(this) | map(attribute='name')
       | reject('in', excluded) | list %}
    {% for role in roles %}
        grant select ({{ columns | join(', ') }}) on {{ this }} to {{ role }};
    {% endfor %}
{%- endmacro %}

{# Rows only for the seller region mapped to the logged-in role in security.regions; roles in
   `all_rows` see every row (with row security on, a role without a policy sees none). #}
{% macro seller_region_policy(regional, all_rows, column='seller_state') -%}
    alter table {{ this }} enable row level security;
    create policy seller_region on {{ this }} for select to {{ regional | join(', ') }}
        using ({{ column }} = (select seller_state from security.regions where role_name = current_user));
    create policy all_rows on {{ this }} for select to {{ all_rows | join(', ') }} using (true);
    {{ grant_select(regional + all_rows) }}
{%- endmacro %}
