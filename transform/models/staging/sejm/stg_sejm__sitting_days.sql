with source as (
    select * from {{ source('raw', 'sitting_days') }}
)

select
    partition_key as sitting_day_key,
    term,
    number as sitting_number,
    dates as sitting_date,
    current as is_current_sitting,
    _loaded_at as loaded_at
from source
