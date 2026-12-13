with source as (
    select * from {{ source('raw', 'voting_day') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting', 
    'sitting_day', 'voting_number']) }} as voting_key,
    _dagster_partition_key as sitting_day_key,
    term,
    sitting as sitting_number,
    sitting_day as sitting_day_number,
    voting_number,
    date as voted_at,
    title,
    topic,
    description,
    kind as voting_kind,
    majority_type,
    majority_votes,
    total_voted,
    present as present_count,
    yes as yes_count,
    no as no_count,
    abstain as abstain_count,
    against_all as against_all_count,
    not_participating as not_participating_count,
    votes,
    voting_options,
    links,
    _loaded_at as loaded_at
from source
where coalesce(topic, '') not like '%kworum%'
