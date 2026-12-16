-- The ingestion builds one row per (group, member) from the group details, with that member
-- as a JSON object in `members`; its fields are pulled out here.
with source as (
    select * from {{ source('raw', 'bilateral_groups') }}
),

members as (
    select
        term,
        id as bilateral_group_id,
        name as group_name,
        eng_name as group_name_en,
        appointment_date,
        _loaded_at as loaded_at,
        members ->> 'id' as member_id,
        members ->> 'name' as member_name,
        members ->> 'club' as member_club,
        members ->> 'type' as member_type,
        (members ->> 'senator')::boolean as is_senator,
        (members ->> 'membershipStart')::date as membership_start_date,
        -- null for members still in the group
        (members ->> 'membershipEnd')::date as membership_end_date
    from source
)

-- The API gives one membership twice, as ended and as still going on (term 9, group 395,
-- deputy 163): the one without an end is taken as the right one.
{{ dbt_utils.deduplicate(
    'members',
    'term, bilateral_group_id, member_id, membership_start_date, member_type, is_senator',
    'membership_end_date desc nulls first'
) }}
