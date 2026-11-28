{#
    Filter for incremental models built from votings: keeps the rows whose sitting day load
    the model has not processed yet.

    raw.voting_day is written one sitting day (Dagster partition) at a time, and every write
    stamps all rows of that day with the same _loaded_at (stg: loaded_at). A sitting day
    therefore needs (re)processing exactly when {{ this }} holds no rows with its current
    (sitting_day_key, loaded_at) pair - either it is new, or it was loaded again since.
    The models pair this with incremental_strategy='delete+insert' and
    unique_key='sitting_day_key', so a re-loaded day replaces its old rows.

    This compares state instead of keeping a high-water mark on loaded_at: _loaded_at is
    taken before the load commits, so a load that commits while dbt is running can carry a
    loaded_at older than rows dbt has already seen, and `loaded_at > max(loaded_at)` would
    skip it for good. Here it is simply picked up by the next run.

    Every voting belongs to one sitting day and everything downstream is computed per
    voting, so a batch of whole sitting days is self-contained.

    Not covered: a sitting day deleted from raw keeps its rows here until a --full-refresh.

    Usage, in the WHERE clause of the CTE that reads the source (`alias` is its alias):
        WHERE v.voting_kind = 'ELECTRONIC'
            {{ unprocessed_sitting_days('v') }}
#}
{% macro unprocessed_sitting_days(alias) -%}
    {%- if is_incremental() %}
        AND NOT EXISTS (
            SELECT 1
            FROM {{ this }} AS processed
            WHERE
                processed.sitting_day_key = {{ alias }}.sitting_day_key
                AND processed.loaded_at = {{ alias }}.loaded_at
        )
    {%- endif %}
{%- endmacro %}
