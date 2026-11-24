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
