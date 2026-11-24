-- The ingestion builds one row per function a deputy held in a club over the term (the API's
-- functions list exploded), with that function as a JSON object in `functions`; its fields are
-- pulled out here. A deputy who left and rejoined a club has a separate row per membership.
with source as (
    select * from {{ source('raw', 'clubs_members') }}
)

select
    -- a deputy holds at most one function in a club starting on a given day
    {{ dbt_utils.generate_surrogate_key([
        'term', 'id', 'club_id', "functions ->> 'appointmentDate'"
    ]) }} as club_member_key,
    -- same as stg_sejm__deputies.deputy_key; source columns, as deputy_id is only an alias
    {{ dbt_utils.generate_surrogate_key(['term', 'id']) }} as deputy_key,
    term,
    club_id,
    -- the deputy's current function in the club, repeated on all their rows
    function as current_function_name,
    join_date::date as join_date,
    -- null while still a member of the club
    leave_date::date as leave_date,
    mandate_expired::date as mandate_expired_date,
    -- the API puts "-" for independents (club niez.), who hold no function
    nullif(functions ->> 'name', '-') as function_name,
    functions ->> 'functionType' as function_type,
    (functions ->> 'appointmentDate')::date as function_appointment_date,
    -- null while the function is still held
    (functions ->> 'dismissalDate')::date as function_dismissal_date
from source
