-- Lines of two clubs in the same voting side by side, one row per (voting, club, compared
-- club): every club in the voting is compared with every other club in it. Each pair is
-- there twice, once from either side (filter on is_ordered_pair for one row per pair), so a
-- single club's row set holds all its partners.
--
-- A club is its id over time (club_id of fct_sejm__club_voting_lines), not its name of the
-- day: Polska2050-TD and Polska2050 are one club, else a renamed club would be two, each with
-- a part of the votings.
--
-- A line is 'no_line' when the club split (a tie, or no option over half the votes for the
-- majority lines, see fct_sejm__club_voting_lines). The is_same_*_line flags are true only
-- when both clubs had a line and it was the same; has_both_*_lines marks the votings where
-- the comparison makes sense - the denominator of the agreement shares.
WITH club_line AS (
    SELECT
        voting_key,
        club_id AS club,
        voting_fraction,
        voting_fraction_wo_absent,
        voting_line_majority,
        voting_line_majority_wo_absent,
        voting_line_most_votes,
        voting_line_most_votes_wo_absent
    FROM {{ ref("sejm", "fct_sejm__club_voting_lines") }}
),

dates AS (
    SELECT
        date,
        year,
        month,
        day,
        day_of_week,
        day_name
    FROM {{ ref("sejm", "dim__dates") }}
),

votings AS (
    SELECT
        v.voting_key,
        v.term,
        v.sitting_number,
        v.sitting_day_number,
        v.voting_number,
        v.voted_at,
        v.voted_date,
        v.majority_type,
        v.voting_kind,
        v.title,
        v.description,
        v.topic,
        {{ date_columns('d', 'voting') | indent(8) }}
    FROM {{ ref("sejm", "dim_sejm__votings") }} AS v
    LEFT JOIN dates AS d ON v.voted_date = d.date
),

-- club names from the API's club list (dim_sejm__clubs); NULL for clubs it no longer lists.
clubs AS (
    SELECT
        term,
        club_id,
        club_name
    FROM {{ ref("sejm", "dim_sejm__clubs") }}
),

pairs AS (
    SELECT
        cl.voting_key,
        cl.club,
        cl.voting_fraction,
        cl.voting_fraction_wo_absent,
        cl.voting_line_majority,
        cl.voting_line_majority_wo_absent,
        cl.voting_line_most_votes,
        cl.voting_line_most_votes_wo_absent,
        cl2.club AS compared_club,
        cl2.voting_fraction AS compared_voting_fraction,
        cl2.voting_fraction_wo_absent AS compared_voting_fraction_wo_absent,
        cl2.voting_line_majority AS compared_voting_line_majority,
        cl2.voting_line_majority_wo_absent AS compared_voting_line_majority_wo_absent,
        cl2.voting_line_most_votes AS compared_voting_line_most_votes,
        cl2.voting_line_most_votes_wo_absent AS compared_voting_line_most_votes_wo_absent
    FROM club_line AS cl
    INNER JOIN club_line AS cl2
        ON
            cl.voting_key = cl2.voting_key
            AND cl.club != cl2.club
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (voting, club, compared club)
    {{ dbt_utils.generate_surrogate_key(['p.voting_key', 'p.club', 'p.compared_club']) }}
        AS voting_club_pair_key,
    v.term,
    v.sitting_number,
    v.sitting_day_number,
    v.voting_number,
    p.club,
    p.compared_club,
    p.club < p.compared_club AS is_ordered_pair,

    -- voting
    v.voted_at,
    v.voted_date,
    v.voting_year,
    v.voting_month,
    v.voting_day_of_month,
    v.voting_day_of_week,
    v.voting_day_name,
    v.majority_type,
    v.voting_kind,
    v.title,
    v.description,
    v.topic,

    -- the clubs
    c.club_name,
    c2.club_name AS compared_club_name,

    -- lines of the club
    p.voting_fraction,
    p.voting_fraction_wo_absent,
    p.voting_line_majority,
    p.voting_line_majority_wo_absent,
    p.voting_line_most_votes,
    p.voting_line_most_votes_wo_absent,

    -- lines of the compared club
    p.compared_voting_fraction,
    p.compared_voting_fraction_wo_absent,
    p.compared_voting_line_majority,
    p.compared_voting_line_majority_wo_absent,
    p.compared_voting_line_most_votes,
    p.compared_voting_line_most_votes_wo_absent,

    -- comparison: both clubs had a line / the same one
    p.voting_line_majority != 'no_line'
    AND p.compared_voting_line_majority != 'no_line' AS has_both_majority_lines,
    p.voting_line_majority_wo_absent != 'no_line'
    AND p.compared_voting_line_majority_wo_absent != 'no_line'
        AS has_both_majority_lines_wo_absent,
    p.voting_line_most_votes != 'no_line'
    AND p.compared_voting_line_most_votes != 'no_line' AS has_both_most_votes_lines,
    p.voting_line_most_votes_wo_absent != 'no_line'
    AND p.compared_voting_line_most_votes_wo_absent != 'no_line'
        AS has_both_most_votes_lines_wo_absent,
    p.voting_line_majority != 'no_line'
    AND p.voting_line_majority = p.compared_voting_line_majority AS is_same_majority_line,
    p.voting_line_majority_wo_absent != 'no_line'
    AND p.voting_line_majority_wo_absent = p.compared_voting_line_majority_wo_absent
        AS is_same_majority_line_wo_absent,
    p.voting_line_most_votes != 'no_line'
    AND p.voting_line_most_votes = p.compared_voting_line_most_votes
        AS is_same_most_votes_line,
    p.voting_line_most_votes_wo_absent != 'no_line'
    AND p.voting_line_most_votes_wo_absent = p.compared_voting_line_most_votes_wo_absent
        AS is_same_most_votes_line_wo_absent
FROM pairs AS p
INNER JOIN votings AS v ON p.voting_key = v.voting_key
LEFT JOIN clubs AS c
    ON
        v.term = c.term
        AND p.club = c.club_id
LEFT JOIN clubs AS c2
    ON
        v.term = c2.term
        AND p.compared_club = c2.club_id
