with source as (
    select * from {{ source('raw', 'committees_sittings') }}
)

select
    committee_sitting_key,
    term,
    code as committee_code,
    num as sitting_number,
    date as sitting_date,
    start_date_time as started_at,
    end_date_time as ended_at,
    status,
    agenda,
    closed as is_closed,
    remote as is_remote,
    room,
    city,
    comments,
    notes,
    joint_with,
    video,
    _loaded_at as loaded_at
from source
