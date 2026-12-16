-- Agreement of two clubs in the votings of a sitting, one row per (sitting, club, compared
-- club): obt_sejm__club_voting_comparison summed up. Each pair is there twice, once from
-- either side, as in the source (is_ordered_pair picks one). For each of the four kinds of
-- line (fct_sejm__club_voting_lines) the counts are: the votings where both clubs had a line
-- (has_both_*), where it was the same (same_*) and the share of the two. The counts sum
-- further to a month or the term; the shares do not - recompute them from the sums.
-- A club is its id over time, as in the source, so a renamed club sums up as one.
WITH comparison AS (
    SELECT
        term,
        sitting_number,
        club,
        compared_club,
        is_ordered_pair,
        club_name,
        compared_club_name,
        voted_date,
        has_both_majority_lines,
        has_both_majority_lines_wo_absent,
        has_both_most_votes_lines,
        has_both_most_votes_lines_wo_absent,
        is_same_majority_line,
        is_same_majority_line_wo_absent,
        is_same_most_votes_line,
        is_same_most_votes_line_wo_absent
    FROM {{ ref("obt_sejm__club_voting_comparison") }}
),

sittings AS (
    SELECT
        term,
        sitting_number,
        sitting_title
    FROM {{ ref("sejm", "dim_sejm__sittings") }}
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

pair_sitting AS (
    SELECT
        term,
        sitting_number,
        club,
        compared_club,
        is_ordered_pair,
        any_value(club_name) AS club_name,
        any_value(compared_club_name) AS compared_club_name,
        min(voted_date) AS first_voting_date,
        max(voted_date) AS last_voting_date,
        count(DISTINCT voted_date) AS voting_days_count,
        count(*) AS votings_count,
        count(*) FILTER (WHERE has_both_majority_lines) AS both_majority_lines_count,
        count(*) FILTER (WHERE is_same_majority_line) AS same_majority_line_count,
        count(*) FILTER (WHERE has_both_majority_lines_wo_absent)
            AS both_majority_lines_wo_absent_count,
        count(*) FILTER (WHERE is_same_majority_line_wo_absent)
            AS same_majority_line_wo_absent_count,
        count(*) FILTER (WHERE has_both_most_votes_lines) AS both_most_votes_lines_count,
        count(*) FILTER (WHERE is_same_most_votes_line) AS same_most_votes_line_count,
        count(*) FILTER (WHERE has_both_most_votes_lines_wo_absent)
            AS both_most_votes_lines_wo_absent_count,
        count(*) FILTER (WHERE is_same_most_votes_line_wo_absent)
            AS same_most_votes_line_wo_absent_count
    FROM comparison
    GROUP BY term, sitting_number, club, compared_club, is_ordered_pair
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (sitting, club, compared club)
    {{ dbt_utils.generate_surrogate_key([
        'ps.term', 'ps.sitting_number', 'ps.club', 'ps.compared_club'
    ]) }} AS sitting_club_pair_key,
    ps.term,
    ps.sitting_number,
    ps.club,
    ps.compared_club,
    ps.is_ordered_pair,

    -- sitting (dates of its first voting day)
    s.sitting_title,
    ps.first_voting_date,
    ps.last_voting_date,
    ps.voting_days_count,
    {{ date_columns('d', 'sitting') | indent(4) }},

    -- the clubs
    ps.club_name,
    ps.compared_club_name,

    -- measures: votings with both clubs in it
    ps.votings_count,
    ps.both_majority_lines_count,
    ps.same_majority_line_count,
    ps.same_majority_line_count / nullif(ps.both_majority_lines_count, 0)
        AS same_majority_line_share,
    ps.both_majority_lines_wo_absent_count,
    ps.same_majority_line_wo_absent_count,
    ps.same_majority_line_wo_absent_count / nullif(ps.both_majority_lines_wo_absent_count, 0)
        AS same_majority_line_wo_absent_share,
    ps.both_most_votes_lines_count,
    ps.same_most_votes_line_count,
    ps.same_most_votes_line_count / nullif(ps.both_most_votes_lines_count, 0)
        AS same_most_votes_line_share,
    ps.both_most_votes_lines_wo_absent_count,
    ps.same_most_votes_line_wo_absent_count,
    ps.same_most_votes_line_wo_absent_count
    / nullif(ps.both_most_votes_lines_wo_absent_count, 0)
        AS same_most_votes_line_wo_absent_share
FROM pair_sitting AS ps
LEFT JOIN sittings AS s
    ON
        ps.term = s.term
        AND ps.sitting_number = s.sitting_number
LEFT JOIN dates AS d ON ps.first_voting_date = d.date
