-- Votes of deputies against the line of their own club, one row per deputy, club and day with
-- votings: for each of the four kinds of line (fct_sejm__club_voting_lines) the votes the
-- deputy cast in the votings where the club had one (votes_line_*) and those that differed
-- from it (rebel_votes_line_*). Both sum further to a deputy, a club, a month or the term; the
-- share is for the reader to compute from the sums.
--
-- Only votes cast count, not absences, and only where the line is a vote: with the absent
-- counted as an option, the line can be ABSENT. Deputies outside any club (niez.) are left
-- out, as they are no club and have no line.
--
-- A club is its id over time, so a renamed club is one (Polska2050 also for Polska2050-TD). It
-- is why this is built from the facts, in full on every run, and not from
-- obt_sejm__deputy_party_discipline: that one is incremental and has the name of the day, and
-- the id of a club changes back to its first day when the club is renamed.
{% set lines = ['majority', 'majority_wo_absent', 'most_votes', 'most_votes_wo_absent'] %}

WITH votes AS (
    SELECT
        v.term,
        v.voted_date,
        dv.deputy_key,
        cl.club_key,
        cl.club_id,
        dv.vote,
        cl.voting_line_majority,
        cl.voting_line_majority_wo_absent,
        cl.voting_line_most_votes,
        cl.voting_line_most_votes_wo_absent
    FROM {{ ref('fct_sejm__deputy_votes') }} AS dv
    INNER JOIN {{ ref('dim_sejm__votings') }} AS v ON dv.voting_key = v.voting_key
    INNER JOIN {{ ref('fct_sejm__club_voting_lines') }} AS cl
        ON
            dv.voting_key = cl.voting_key
            AND dv.club = cl.club
    WHERE dv.vote <> 'ABSENT' AND dv.club <> 'niez.'
),

deputy_days AS (
    SELECT
        {% for line in lines %}
            count(*) FILTER (WHERE voting_line_{{ line }} NOT IN ('no_line', 'ABSENT'))
                AS votes_line_{{ line }}_count,
            count(*) FILTER (
                WHERE voting_line_{{ line }} NOT IN ('no_line', 'ABSENT')
                AND vote <> voting_line_{{ line }}
            ) AS rebel_votes_line_{{ line }}_count,
        {% endfor %}
        term,
        voted_date,
        deputy_key,
        club_key,
        club_id
    FROM votes
    GROUP BY term, voted_date, deputy_key, club_key, club_id
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (deputy, club, day)
    {{ dbt_utils.generate_surrogate_key(['dd.deputy_key', 'dd.club_id', 'dd.voted_date']) }}
        AS deputy_club_day_key,
    dd.term,
    dep.deputy_id,
    dd.club_id,
    dd.voted_date,

    -- day
    {{ date_columns('d', 'voting') }},

    -- deputy and club
    dep.deputy_name,
    dep.deputy_name_sortable,
    c.club_name,

    -- measures: votes cast where the club had a line, and those against it
    dd.votes_line_majority_count,
    dd.rebel_votes_line_majority_count,
    dd.votes_line_majority_wo_absent_count,
    dd.rebel_votes_line_majority_wo_absent_count,
    dd.votes_line_most_votes_count,
    dd.rebel_votes_line_most_votes_count,
    dd.votes_line_most_votes_wo_absent_count,
    dd.rebel_votes_line_most_votes_wo_absent_count
FROM deputy_days AS dd
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS dep ON dd.deputy_key = dep.deputy_key
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS c ON dd.club_key = c.club_key
LEFT JOIN {{ ref('dim__dates') }} AS d ON dd.voted_date = d.date
