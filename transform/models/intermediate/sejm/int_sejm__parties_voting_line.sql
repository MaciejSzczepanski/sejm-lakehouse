WITH votings AS (
    SELECT * FROM {{ ref("sejm", "int_sejm__deputy_voting") }}
),

most_votes AS (
    SELECT
        voting_key,
        club,
        vote,
        COUNT(*) AS n
    FROM votings
    GROUP BY voting_key, club, vote
),

most_votes_no_absent AS (
    SELECT
        voting_key,
        club,
        vote,
        COUNT(*) AS n_wo_absent
    FROM votings
    WHERE vote != 'ABSENT'
    GROUP BY voting_key, club, vote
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
majority_tie_max AS (
    SELECT
        *,
        COALESCE(MAX(n) OVER (PARTITION BY voting_key, club) = n, FALSE) AS is_max_votes,
        COALESCE(COUNT(n) OVER (PARTITION BY voting_key, club, n) > 1, FALSE) AS is_tie,
        COALESCE(n / SUM(n) OVER (PARTITION BY voting_key, club) > 0.5, FALSE) AS is_majority
    FROM votings_fractions
    QUALIFY
        is_max_votes
        AND ROW_NUMBER() OVER (PARTITION BY voting_key, club ORDER BY n DESC) = 1
),

majority_tie_max_wo_absent AS (
    SELECT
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
    QUALIFY
        is_max_votes_wo_absent
        AND ROW_NUMBER()
            OVER (
                PARTITION BY voting_key, club ORDER BY n_wo_absent DESC
            )
        = 1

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
