-- The ingestion builds one row per function a deputy held in a club over the term (the API's
-- functions list exploded), with that function as a JSON object in `functions`; its fields are
-- pulled out here. A deputy who left and rejoined a club has a separate row per membership.
--
-- raw.clubs_members is appended a snapshot per ingestion day of the members of the clubs that
-- exist on that day (see stg_sejm__clubs). Staging puts the snapshots together: every row ever
-- seen, from its latest record (a second snapshot of the same day is a later load), with the
-- first and last snapshot it is in. A membership that drops out of the snapshots with no
-- leave_date ended with its club - the API stops serving a dissolved club and its members
-- (last_seen_date, is_current). An ended term is one snapshot, taken at its end (partition
-- key = the term, snapshot day = load day).
with source as (
    select
        *,
        coalesce(try_cast(_dagster_partition_key as date), _loaded_at::date) as snapshot_date
    from {{ source('raw', 'clubs_members') }}
),

members as (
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
        (functions ->> 'dismissalDate')::date as function_dismissal_date,
        snapshot_date,
        _loaded_at
    from source
),

latest as (
    {{ dbt_utils.deduplicate('members', 'club_member_key', 'snapshot_date desc, _loaded_at desc') }}
),

seen as (
    select
        club_member_key,
        min(snapshot_date) as first_seen_date,
        max(snapshot_date) as last_seen_date
    from members
    group by club_member_key
),

latest_snapshot as (
    select
        term,
        max(snapshot_date) as snapshot_date
    from members
    group by term
)

select
    m.club_member_key,
    m.deputy_key,
    m.term,
    m.club_id,
    m.current_function_name,
    m.join_date,
    m.leave_date,
    m.mandate_expired_date,
    m.function_name,
    m.function_type,
    m.function_appointment_date,
    m.function_dismissal_date,
    s.first_seen_date,
    s.last_seen_date,
    -- in the latest snapshot of the term: still served by the API
    s.last_seen_date = l.snapshot_date as is_current
from latest as m
inner join seen as s on m.club_member_key = s.club_member_key
inner join latest_snapshot as l on m.term = l.term
