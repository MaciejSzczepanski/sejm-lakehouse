-- raw.deputies holds a full snapshot of the API's deputy list for every ingestion day of the
-- current term (the API has no history), and one of each ended term, taken at its end
-- (partition key = the term, snapshot day = the day it was loaded). Staging exposes the
-- current state: the latest snapshot of each term.
with source as (
    select
        *,
        coalesce(try_cast(_dagster_partition_key as date), _loaded_at::date) as snapshot_date
    from {{ source('raw', 'deputies') }}
),

latest_snapshot as (
    select
        term,
        max(snapshot_date) as snapshot_date
    from source
    group by term
)

select
    {{ dbt_utils.generate_surrogate_key(['source.term', 'source.id']) }} as deputy_key,
    source.term,
    source.id as deputy_id,
    source.first_name,
    source.second_name,
    source.last_name,
    source.first_last_name,
    source.last_first_name,
    source.genitive_name,
    source.accusative_name,
    source.active as is_active,
    source.inactive_cause,
    source.waiver_desc,
    source.club as club_id,
    source.district_num as district_number,
    source.district_name,
    source.voivodeship,
    source.number_of_votes,
    source.birth_date::date as birth_date,
    source.birth_location,
    source.education_level,
    source.profession,
    source.email,
    source.snapshot_date,
    source._loaded_at as loaded_at
from source
inner join latest_snapshot
    on
        source.term = latest_snapshot.term
        and source.snapshot_date = latest_snapshot.snapshot_date
