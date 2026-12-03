-- One row per membership period (see raw.committees_members); the functions held within a
-- period stay a JSON array - membership on a date is what the committee models need.
with source as (
    select * from {{ source('raw', 'committees_members') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['term', 'committee_code', 'id', 'join_date']) }}
        as committee_member_key,
    -- same as stg_sejm__deputies.deputy_key
    {{ dbt_utils.generate_surrogate_key(['term', 'id']) }} as deputy_key,
    term,
    committee_code,
    id as deputy_id,
    first_name,
    last_name,
    join_date,
    -- null while still a member
    leave_date,
    mandate_expired as mandate_expired_date,
    function as current_function_name,
    functions,
    _loaded_at as loaded_at
from source
