with source as (
    select * from {{ source('raw', 'clubs') }}
)

select
    club_key,
    term,
    name_short as club_id,
    name as club_name,
    members_count,
    members,
    _loaded_at as loaded_at
from source
