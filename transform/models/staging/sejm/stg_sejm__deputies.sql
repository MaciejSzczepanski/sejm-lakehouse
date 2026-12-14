-- raw.deputies is appended a full snapshot of the API's deputy list on every ingestion day of
-- the current term (the API has no history), so raw holds the history of the deputies'
-- attributes. An ended term has one snapshot, taken at its end and replaced if taken again
-- (partition key = the term, snapshot day = the day it was loaded). Staging exposes the current
-- state: the latest record of each deputy of the term (a second snapshot of the same day is a
-- later load).
with source as (
    select
        *,
        coalesce(try_cast(_dagster_partition_key as date), _loaded_at::date) as snapshot_date
    from {{ source('raw', 'deputies') }}
),

latest as (
    {{ dbt_utils.deduplicate('source', 'term, id', 'snapshot_date desc, _loaded_at desc') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['term', 'id']) }} as deputy_key,
    term,
    id as deputy_id,
    first_name,
    second_name,
    last_name,
    first_last_name,
    last_first_name,
    genitive_name,
    accusative_name,
    active as is_active,
    inactive_cause,
    waiver_desc,
    club as club_id,
    district_num as district_number,
    district_name,
    voivodeship,
    number_of_votes,
    birth_date::date as birth_date,
    birth_location,
    education_level,
    profession,
    email,
    snapshot_date,
    _loaded_at as loaded_at
from latest
