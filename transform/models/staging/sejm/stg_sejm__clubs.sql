-- raw.clubs is appended a snapshot of the API's club list per ingestion day - the clubs that
-- exist on that day (the API has no history). Staging puts the snapshots together: every club
-- ever seen, one row per term and club, with its attributes from its latest record (a second
-- snapshot of the same day is a later load) and the first and last snapshot it is in - its
-- lifetime as far as the snapshots tell.
-- An ended term is taken once, at its end (partition key = the term, term_end assets); such
-- rows count as a snapshot of the day they were loaded, as do the rows loaded before the
-- daily snapshots.
with source as (
    select
        *,
        coalesce(try_cast(_dagster_partition_key as date), _loaded_at::date) as snapshot_date
    from {{ source('raw', 'clubs') }}
),

latest as (
    {{ dbt_utils.deduplicate('source', 'term, name_short', 'snapshot_date desc, _loaded_at desc') }}
),

seen as (
    select
        term,
        name_short,
        min(snapshot_date) as first_seen_date,
        max(snapshot_date) as last_seen_date
    from source
    group by term, name_short
),

latest_snapshot as (
    select
        term,
        max(snapshot_date) as snapshot_date
    from source
    group by term
)

select
    {{ dbt_utils.generate_surrogate_key(['latest.term', 'latest.name_short']) }} as club_key,
    latest.term,
    latest.name_short as club_id,
    latest.name as club_name,
    latest.members_count,
    latest.members,
    seen.first_seen_date,
    seen.last_seen_date,
    latest.snapshot_date,
    latest._loaded_at as loaded_at,
    -- in the latest snapshot of the term: the club exists now (or did at the end of the term)
    seen.last_seen_date = latest_snapshot.snapshot_date as is_current
from latest
inner join seen
    on
        latest.term = seen.term
        and latest.name_short = seen.name_short
inner join latest_snapshot
    on latest.term = latest_snapshot.term
