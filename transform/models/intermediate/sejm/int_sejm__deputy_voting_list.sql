WITH source AS (
    SELECT
        voting_key,
        term,
        votes,
        voting_options
    FROM {{ ref('stg_sejm__votings') }} -- staging.stg_sejm__votings
    WHERE voting_kind = 'ON_LIST'
),

mp_votes AS (
    SELECT
        s.voting_key,
        s.term,
        vo ->> 'MP' AS mp_id,
        vo ->> 'vote' AS vote,
        vo ->> 'club' AS club,
        NULLIF(vo -> 'listVotes', 'null'::jsonb) AS list_votes
    FROM source AS s
    CROSS JOIN LATERAL JSONB_ARRAY_ELEMENTS(s.votes) AS vo
),

mp_votes_w_key AS (
    SELECT
        {{ dbt_utils.generate_surrogate_key(['term', 'mp_id']) }} AS deputy_key,
        *
    FROM mp_votes
),

mp_list_votes AS (
    SELECT
        m.voting_key,
        m.deputy_key,
        (lv ->> 'optionIndex')::int AS option_index,
        lv ->> 'list_vote' AS list_vote
    FROM mp_votes_w_key AS m
    CROSS JOIN LATERAL JSONB_ARRAY_ELEMENTS(m.list_votes) AS lv
),

all_options AS (
    SELECT
        s.voting_key,
        (opt ->> 'optionIndex')::int AS option_index,
        opt ->> 'option' AS option_txt
    FROM source AS s
    CROSS JOIN LATERAL JSONB_ARRAY_ELEMENTS(s.voting_options) AS opt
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
    m.club,
    m.vote,
    o.option_index,
    o.option_txt,
    lv.list_vote
FROM mp_votes_w_key AS m
INNER JOIN all_options AS o
    ON m.voting_key = o.voting_key
LEFT JOIN mp_list_votes AS lv
    ON
        m.voting_key = lv.voting_key
        AND m.deputy_key = lv.deputy_key
        AND o.option_index = lv.option_index
