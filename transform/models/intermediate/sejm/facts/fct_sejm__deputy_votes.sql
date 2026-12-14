-- Votes of deputies, one row per (voting, deputy): ELECTRONIC and ON_LIST votings together,
-- from int_sejm__deputy_voting_electronic and int_sejm__deputy_voting_list (incremental by
-- sitting days). For ON_LIST votings `vote` is the comma-separated list of the options the
-- deputy chose, AGAINST_ALL or ABSENT. `club` is the club's name of the day as reported with
-- the vote - a label, not a key of dim_sejm__clubs (int_sejm__voting_club_ids maps it).
-- A view: the votes are stored once, in the two incremental tables.
{{ config(materialized='view') }}

SELECT
    voting_key,
    deputy_key,
    deputy_id,
    club,
    CASE
        WHEN vote = 'ABSENT' THEN 'ABSENT'
        ELSE COALESCE(
            STRING_AGG(option_index::text, ',' ORDER BY option_index) FILTER (
                WHERE list_vote = 'YES'
            ),
            'AGAINST_ALL'
        )
    END AS vote,
    sitting_day_key,
    loaded_at
FROM {{ ref("sejm", "int_sejm__deputy_voting_list") }}
GROUP BY voting_key, deputy_key, deputy_id, club, vote, sitting_day_key, loaded_at

UNION ALL

SELECT
    voting_key,
    deputy_key,
    deputy_id,
    club,
    vote,
    sitting_day_key,
    loaded_at
FROM {{ ref("sejm", "int_sejm__deputy_voting_electronic") }}
