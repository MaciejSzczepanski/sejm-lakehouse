{#
    The date dimension (dim__dates) of a mart's date, the same set of columns in every mart:
    <prefix>_year, _month, _day_of_month, _day_of_week (0 = Sunday), _day_name.

    Usage, in the SELECT list (`alias` joins dim__dates on the date):
        {{ date_columns('d', 'sitting') }},
#}
{% macro date_columns(alias, prefix) -%}
    {{ alias }}.year AS {{ prefix }}_year,
    {{ alias }}.month AS {{ prefix }}_month,
    {{ alias }}.day AS {{ prefix }}_day_of_month,
    {{ alias }}.day_of_week AS {{ prefix }}_day_of_week,
    {{ alias }}.day_name AS {{ prefix }}_day_name
{%- endmacro %}
