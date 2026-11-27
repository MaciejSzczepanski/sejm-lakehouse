WITH
deputy_voting AS (
    SELECT
        deputy_key,
        voting_key,
        vote,
        club AS deputy_club
    FROM {{ ref("sejm", "int_sejm__deputy_voting") }}
),

dates AS (
    SELECT
        date,
        year,
        month,
        day,
        day_of_week,
        day_name
    FROM {{ ref("sejm", "int__dates") }}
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
        d.year AS voting_year,
        d.month AS voting_month,
        d.day AS voting_day,
        d.day_of_week AS voting_day_of_week,
        d.day_name AS voting_day_name

    FROM {{ ref("sejm", "int_sejm__votings") }} AS v
    LEFT JOIN dates AS d ON v.voted_date = d.date
),


party_line AS (
    SELECT
        voting_key,
        club,
        voting_fraction,
        voting_fraction_wo_absent,
        voting_line_majority,
        voting_line_majority_wo_absent,
        voting_line_most_votes,
        voting_line_most_votes_wo_absent
    FROM {{ ref("sejm", "int_sejm__parties_voting_line") }}
)

SELECT
    dv.voting_key,
    dv.deputy_key,
    dv.deputy_club,
    dv.vote,
    pl.club AS voting_club,
    pl.voting_fraction,
    pl.voting_fraction_wo_absent,
    pl.voting_line_majority,
    pl.voting_line_majority_wo_absent,
    pl.voting_line_most_votes,
    pl.voting_line_most_votes_wo_absent,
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
    v.voting_year,
    v.voting_month,
    v.voting_day,
    v.voting_day_of_week,
    v.voting_day_name,
    COALESCE(pl.voting_line_majority = dv.vote, FALSE) AS is_majority_line,
    COALESCE(pl.voting_line_majority_wo_absent = dv.vote, FALSE) AS is_majority_line_wo_absent,
    COALESCE(pl.voting_line_most_votes = dv.vote, FALSE) AS is_most_votes_line,
    COALESCE(pl.voting_line_most_votes_wo_absent = dv.vote, FALSE) AS is_most_votes_line_wo_absent
FROM deputy_voting AS dv
INNER JOIN party_line AS pl
    ON
        dv.voting_key = pl.voting_key
        -- AND dv.deputy_club = pl.club
LEFT JOIN votings AS v ON dv.voting_key = v.voting_key
