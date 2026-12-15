-- How each club voted in each voting, one row per (voting, club): vote counts and shares of
-- its top option, with and without the absent, and the club's line by four rules (majority /
-- most votes, with / without the absent; no_line on a tie or without a majority). `club` is
-- the club's name of the day, as with the votes; club_id / club_key its id over time
-- (int_sejm__voting_club_ids), as in dim_sejm__clubs.
-- Rebuilt in full on every run: it is small and cheap to compute from the stored votes.
WITH club_voting AS (
    SELECT * FROM {{ ref("sejm", "int_sejm__club_voting") }}
),

club_ids AS (
    SELECT
        term,
        club,
        club_id
    FROM {{ ref("sejm", "int_sejm__voting_club_ids") }}
),

votings AS (
    SELECT
        voting_key,
        term
    FROM {{ ref("sejm", "dim_sejm__votings") }}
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
),

-- the club's id over time (club_id) for its name of the day (club)
line_club_ids AS (
    SELECT DISTINCT
        cv.voting_key,
        cv.club,
        v.term,
        ci.club_id
    FROM club_voting AS cv
    INNER JOIN votings AS v ON cv.voting_key = v.voting_key
    LEFT JOIN club_ids AS ci ON v.term = ci.term AND cv.club = ci.club
)

SELECT
    {{ dbt_utils.generate_surrogate_key(["voting_key", "club"]) }} AS voting_club_key,
    *,  -- noqa: RF02
    -- is_majority, not voting_fraction > 0.5: the fraction is rounded, so a majority of 50.4%
    -- would be lost
    CASE WHEN mtm.is_majority THEN mtm.vote ELSE 'no_line' END AS voting_line_majority,
    CASE
        WHEN mtm_wo.is_majority_wo_absent THEN mtm_wo.vote_wo_absent ELSE 'no_line'
    END AS voting_line_majority_wo_absent,

    CASE WHEN NOT mtm.is_tie THEN mtm.vote ELSE 'no_line' END AS voting_line_most_votes,

    CASE
        WHEN NOT mtm_wo.is_tie_wo_absent THEN mtm_wo.vote_wo_absent ELSE 'no_line'
    END AS voting_line_most_votes_wo_absent,

    {{ dbt_utils.generate_surrogate_key(["term", "club_id"]) }} AS club_key

FROM majority_tie_max AS mtm
INNER JOIN majority_tie_max_wo_absent AS mtm_wo USING (voting_key, club)
LEFT JOIN line_club_ids USING (voting_key, club)
