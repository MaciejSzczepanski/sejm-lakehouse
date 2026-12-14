{#
    DuckDB implementation of dbt_utils.deduplicate - the latest version of each record of an
    append-only source.

    The raw tables are appended, never updated (orchestration/resources.py, write_mode): a
    snapshot of a list, a feed of changed records or a log of fetch attempts keeps every
    version of a record as it was loaded. Staging picks the latest one with

        {{ dbt_utils.deduplicate('source', 'term, num', 'last_modified desc, _loaded_at desc') }}

    ordered by the source's own modification date when it has one, then by the load
    (_loaded_at), the same for all rows of one load.

    dbt_utils has no DuckDB version, and its default natural-joins the table with itself on
    every column - a row with a NULL anywhere never matches and is dropped. DuckDB has
    DISTINCT ON, as Postgres, so the Postgres version is reused. dbt_project.yml dispatches
    dbt_utils to this project first, which is how dbt finds this macro.
#}
{%- macro duckdb__deduplicate(relation, partition_by, order_by) -%}
    {{ return(dbt_utils.postgres__deduplicate(relation, partition_by, order_by)) }}
{%- endmacro -%}
