-- A table, rebuilt in full on every run: it is small (one row per voting, club and
-- vote) and cheap to compute from the materialized deputy votes, and as a table neither
-- the mart nor the tests recompute it.
{{ config(materialized='table') }}

WITH club_voting AS (
    SELECT * FROM {{ ref("sejm", "int_sejm__club_voting") }}
),

most_votes AS (
    SELECT
        voting_key,
        club,
        vote,
        n_votes AS n
    FROM club_voting
),

most_votes_no_absent AS (
    SELECT
        voting_key,
        club,
        vote,
        n_votes AS n_wo_absent
    FROM club_voting
    WHERE vote != 'ABSENT'
),

-- votings fraction for each voting option
votings_fractions AS (
    SELECT
        *,
        ROUND(
            n / SUM(n) OVER (PARTITION BY voting_key, club), 2
        ) AS voting_fraction,
        SUM(n) OVER (PARTITION BY voting_key, club) AS total_votes,
        RANK() OVER (PARTITION BY voting_key, club ORDER BY n DESC) AS ranking
    FROM most_votes
),

votings_fractions_no_absent AS (
    SELECT
        voting_key,
        n_wo_absent,
        club,
        vote,
        ROUND(
            n_wo_absent / SUM(n_wo_absent) OVER (PARTITION BY voting_key, club), 2
        ) AS voting_fraction_wo_absent,
        SUM(n_wo_absent) OVER (
            PARTITION BY voting_key, club
        ) AS total_votes_wo_absent,
        RANK() OVER (
            PARTITION BY voting_key, club ORDER BY n_wo_absent DESC
        ) AS ranking_wo_absent

    FROM most_votes_no_absent
),

-- majority tie max for groups
-- DISTINCT ON keeps the top-voted option per (voting_key, club); window functions
-- are evaluated before it, so tie/majority flags still see the whole group.
majority_tie_max AS (
    SELECT DISTINCT ON (voting_key, club)
        *,
        COALESCE(MAX(n) OVER (PARTITION BY voting_key, club) = n, FALSE) AS is_max_votes,
        COALESCE(COUNT(n) OVER (PARTITION BY voting_key, club, n) > 1, FALSE) AS is_tie,
        COALESCE(n / SUM(n) OVER (PARTITION BY voting_key, club) > 0.5, FALSE) AS is_majority
    FROM votings_fractions
    ORDER BY voting_key ASC, club ASC, n DESC, vote ASC
),

majority_tie_max_wo_absent AS (
    SELECT DISTINCT ON (voting_key, club)
        voting_key,
        club,
        vote AS vote_wo_absent,
        voting_fraction_wo_absent,
        COALESCE(MAX(n_wo_absent) OVER (PARTITION BY voting_key, club) = n_wo_absent, FALSE)
            AS is_max_votes_wo_absent,
        COALESCE(
            COUNT(n_wo_absent) OVER (PARTITION BY voting_key, club, n_wo_absent)
            > 1, FALSE
        ) AS is_tie_wo_absent,
        COALESCE(
            n_wo_absent / SUM(n_wo_absent) OVER (PARTITION BY voting_key, club)
            > 0.5, FALSE
        ) AS is_majority_wo_absent
    FROM votings_fractions_no_absent
    ORDER BY voting_key ASC, club ASC, n_wo_absent DESC, vote ASC
)

SELECT
    {{ dbt_utils.generate_surrogate_key(["voting_key", "club"]) }} AS voting_club_key,
    *,
    CASE
        WHEN NOT is_tie AND voting_fraction > 0.5 THEN vote ELSE 'no_line'
    END AS voting_line_majority,
    CASE
        WHEN NOT is_tie_wo_absent AND voting_fraction_wo_absent > 0.5
            THEN vote_wo_absent
        ELSE 'no_line'
    END AS voting_line_majority_wo_absent,

    CASE WHEN NOT is_tie THEN vote ELSE 'no_line' END AS voting_line_most_votes,

    CASE
        WHEN NOT is_tie_wo_absent THEN vote_wo_absent ELSE 'no_line'
    END AS voting_line_most_votes_wo_absent

FROM majority_tie_max
INNER JOIN majority_tie_max_wo_absent USING (voting_key, club)
