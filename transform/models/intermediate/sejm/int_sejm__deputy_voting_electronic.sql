WITH source AS (
    SELECT
        voting_key,
        term,
        votes
    FROM {{ ref('stg_sejm__votings') }}
    WHERE voting_kind = 'ELECTRONIC'
),

mp_votes AS (
    SELECT
        s.voting_key,
        s.term,
        v ->> 'MP' AS mp_id,
        v ->> 'vote' AS vote,
        v ->> 'club' AS club
    FROM source AS s
    CROSS JOIN LATERAL JSONB_ARRAY_ELEMENTS(s.votes) AS v
),

mp_votes_w_key AS (
    SELECT
        {{ dbt_utils.generate_surrogate_key(['term', 'mp_id']) }} AS deputy_key,
        voting_key,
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
    vote,
    club
FROM mp_votes_w_key
