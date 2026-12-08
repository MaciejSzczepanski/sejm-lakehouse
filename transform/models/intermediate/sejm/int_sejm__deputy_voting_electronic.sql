-- Incremental by whole sitting days, see macros/unprocessed_sitting_days.sql.
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='sitting_day_key',
    on_schema_change='fail'
) }}

WITH source AS (
    SELECT
        v.voting_key,
        v.sitting_day_key,
        v.loaded_at,
        v.term,
        v.votes
    FROM {{ ref('stg_sejm__votings') }} AS v
    WHERE
        v.voting_kind = 'ELECTRONIC'
        {{ unprocessed_sitting_days('v') }}
),

unnested AS (
    -- unnest() in the SELECT list, not CROSS JOIN UNNEST(...): DuckDB decorrelates the
    -- lateral form into a DELIM_JOIN that hashes and joins on the whole JSON array, which
    -- took ~80 s and ~24 GB per query on voting_day.
    -- from_json() parses only the three fields used into a typed struct, which takes about
    -- half the memory of a JSON[] cast that keeps every vote as JSON text; recursive
    -- unnesting turns its fields into the columns MP, vote and club (field names are
    -- matched case-sensitively, so "MP" has to stay upper case).
    SELECT
        voting_key,
        sitting_day_key,
        loaded_at,
        term,
        UNNEST(  -- noqa: AL03
            FROM_JSON(votes, '[{"MP": "VARCHAR", "vote": "VARCHAR", "club": "VARCHAR"}]'),
            recursive := TRUE
        )
    FROM source
),

mp_votes AS (
    SELECT
        voting_key,
        sitting_day_key,
        loaded_at,
        term,
        mp AS mp_id,
        vote,
        club
    FROM unnested
),

mp_votes_w_key AS (
    SELECT
        {{ dbt_utils.generate_surrogate_key(['term', 'mp_id']) }} AS deputy_key,
        mp_id::BIGINT AS deputy_id,
        voting_key,
        sitting_day_key,
        loaded_at,
        vote,
        club
    FROM mp_votes
)

SELECT
    {{ dbt_utils.generate_surrogate_key([
        'deputy_key',
        'voting_key'
    ]) }} AS deputy_voting_key,
    voting_key,
    deputy_key,
    deputy_id,
    vote,
    club,
    sitting_day_key,
    loaded_at
FROM mp_votes_w_key
