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
        v.votes,
        v.voting_options
    FROM {{ ref('stg_sejm__votings') }} AS v
    WHERE
        v.voting_kind = 'ON_LIST'
        {{ unprocessed_sitting_days('v') }}
),

unnested_votes AS (
    -- unnest() in the SELECT list, not CROSS JOIN UNNEST(...): DuckDB decorrelates the
    -- lateral form into a DELIM_JOIN that hashes and joins on the whole JSON array, which
    -- took ~80 s and ~24 GB per query on voting_day.
    SELECT
        voting_key,
        sitting_day_key,
        loaded_at,
        term,
        UNNEST(votes::JSON[]) AS vo
    FROM source
),

mp_votes AS (
    SELECT
        voting_key,
        sitting_day_key,
        loaded_at,
        term,
        vo ->> 'MP' AS mp_id,
        vo ->> 'vote' AS vote,
        vo ->> 'club' AS club,
        NULLIF(vo -> 'listVotes', 'null'::JSON) AS list_votes
    FROM unnested_votes
),

mp_votes_w_key AS (
    SELECT
        {{ dbt_utils.generate_surrogate_key(['term', 'mp_id']) }} AS deputy_key,
        mp_id::BIGINT AS deputy_id,
        *
    FROM mp_votes
),

mp_list_votes AS (
    SELECT
        voting_key,
        deputy_key,
        (lv ->> 'optionIndex')::INT AS option_index,
        lv ->> 'list_vote' AS list_vote
    FROM (
        SELECT
            voting_key,
            deputy_key,
            UNNEST(list_votes::JSON[]) AS lv
        FROM mp_votes_w_key
    ) AS m
),

all_options AS (
    SELECT
        voting_key,
        (opt ->> 'optionIndex')::INT AS option_index,
        opt ->> 'option' AS option_txt
    FROM (
        SELECT
            voting_key,
            UNNEST(voting_options::JSON[]) AS opt
        FROM source
    ) AS s
)

SELECT
    {{ dbt_utils.generate_surrogate_key([
        'm.deputy_key',
        'm.voting_key',
        'o.option_index'
    ]) }} AS deputy_voting_option_key,
    m.voting_key,
    {{ dbt_utils.generate_surrogate_key([
        'm.voting_key',
        'o.option_index'
    ]) }} AS voting_option_key,
    m.deputy_key,
    m.deputy_id,
    m.club,
    m.vote,
    o.option_index,
    o.option_txt,
    lv.list_vote,
    m.sitting_day_key,
    m.loaded_at
FROM mp_votes_w_key AS m
INNER JOIN all_options AS o
    ON m.voting_key = o.voting_key
LEFT JOIN mp_list_votes AS lv
    ON
        m.voting_key = lv.voting_key
        AND m.deputy_key = lv.deputy_key
        AND o.option_index = lv.option_index
