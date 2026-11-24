SELECT
    voting_key,
    deputy_key,
    CASE
        WHEN vote = 'ABSENT' THEN 'ABSENT'
        ELSE COALESCE(
            STRING_AGG(option_index::text, ',' ORDER BY option_index) FILTER (
                WHERE list_vote = 'YES'
            ),
            'AGAINST_ALL'
        )
    END AS vote
FROM {{ ref("sejm", "int_sejm__deputy_voting_list") }}
GROUP BY voting_key, deputy_key, vote

UNION ALL

SELECT
    voting_key,
    deputy_key,
    vote
FROM {{ ref("sejm", "int_sejm__deputy_voting_electronic") }}
