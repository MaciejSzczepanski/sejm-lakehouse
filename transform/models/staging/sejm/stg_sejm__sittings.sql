with source as (
    select * from {{ source('raw', 'sittings') }}
)

select
    term,
    number as sitting_number,
    title,
    current as is_current,
    dates as sitting_dates,
    _loaded_at as loaded_at,
    -- the API lists sittings that are planned but not numbered yet with number 0
    number = 0 as is_planned
from source
