{#- A model's +schema is used as-is instead of dbt's default "<target schema>_<custom schema>",
    so the warehouse has plain staging / intermediate / marts schemas next to raw / derived. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
