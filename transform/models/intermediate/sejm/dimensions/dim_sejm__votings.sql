-- Votings of the Sejm, one row per voting (voting_key): when, at which sitting, what was voted
-- on. The descriptive side of the voting facts - the deputies' votes (fct_sejm__deputy_votes)
-- and the clubs' lines (fct_sejm__club_voting_lines).
WITH source AS (
    SELECT
        voting_key,
        term,
        sitting_number,
        sitting_day_number,
        voting_number,
        CAST(voted_at AS DATE) AS voted_date,
        voted_at,
        majority_type,
        voting_kind,
        title,
        description,
        topic

    FROM {{ ref('stg_sejm__votings') }}
)

SELECT * FROM source
