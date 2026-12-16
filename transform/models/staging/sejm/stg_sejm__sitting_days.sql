-- A day's transcript is published some time after the day. raw.statement_checks is a log of
-- the daily checks of how many statements the API has; the latest one against the rows
-- loaded tells whether the day is loaded (orchestration/sensors.py compares the same two).
with source as (
    select * from {{ source('raw', 'sitting_days') }}
),

statement_checks as (
    select * from {{ source('raw', 'statement_checks') }}
),

latest_checks as (
    {{ dbt_utils.deduplicate('statement_checks', 'sitting_day_key', '_loaded_at desc') }}
),

loaded as (
    select
        _dagster_partition_key as sitting_day_key,
        count(*) as statements_loaded
    from {{ source('raw', 'statements') }}
    group by _dagster_partition_key
)

select
    s.partition_key as sitting_day_key,
    s.term,
    s.number as sitting_number,
    s.dates as sitting_date,
    s.current as is_current_sitting,
    s._loaded_at as loaded_at,
    c.statements_count as statements_listed,
    coalesce(l.statements_loaded, 0) as statements_loaded,
    -- an empty list says nothing about a day already loaded
    l.statements_loaded is not null
    and l.statements_loaded = coalesce(nullif(c.statements_count, 0), l.statements_loaded)
        as are_statements_loaded
from source as s
left join latest_checks as c on s.partition_key = c.sitting_day_key
left join loaded as l on s.partition_key = l.sitting_day_key
