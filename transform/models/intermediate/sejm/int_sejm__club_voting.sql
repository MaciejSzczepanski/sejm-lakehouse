-- A table, rebuilt in full on every run: it is small (one row per voting, club and
-- vote) and cheap to compute from the materialized deputy votes, and as a table neither
-- the mart nor the tests recompute it.
{{ config(materialized='table') }}

-- Vote counts per club in each voting, one row per (voting, club, vote option).
-- For ON_LIST votings `vote` is the comma-separated list of chosen option indexes
-- (or AGAINST_ALL / ABSENT), as built in int_sejm__deputy_voting.
WITH deputy_voting AS (
    SELECT * FROM {{ ref("sejm", "int_sejm__deputy_voting") }}
)

SELECT
    {{ dbt_utils.generate_surrogate_key(["voting_key", "club", "vote"]) }} AS club_voting_key,
    voting_key,
    club,
    vote,
    COUNT(*) AS n_votes
FROM deputy_voting
GROUP BY voting_key, club, vote
