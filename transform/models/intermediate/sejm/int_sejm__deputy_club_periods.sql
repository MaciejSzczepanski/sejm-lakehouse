-- Club membership periods of deputies, one row per (deputy, club, start), as half-open ranges
-- [valid_from, valid_to): a deputy is in the club on day D when valid_from <= D < valid_to.
-- Periods end with the term at the latest (the day after its end date, seed terms); open
-- periods of the current term run to 9999-12-31. Periods of a deputy don't overlap.
--
-- Two sources (period_source):
--   * api - clubs/{club}/members, all daily snapshots together (stg_sejm__clubs_members).
--     Its leave_date is the last day in the club: the next membership of the deputy starts
--     the day after it (88 of the 92 consecutive pairs in term 10, none on the same day), so
--     valid_to is leave_date + 1. Unlike committees (int_sejm__committee_memberships), where
--     it is the first day out. A membership that dropped out of the snapshots with no
--     leave_date ended with its club, which the API no longer serves: valid_to is the day
--     after the last snapshot that has it, at most the start of the deputy's next period.
--   * votes - the club each vote of the deputy is cast in (fct_sejm__deputy_votes), for the
--     days no api period covers: clubs dissolved before the first snapshot that would have
--     caught them (Kukiz15, until October 2024), and terms with no membership snapshot
--     (term 9).
--
-- Votes fill a gap between two api periods of a deputy: its days with votes, split into
-- runs of one club (islands), the first island reaching back to the end of the previous
-- period and every island on to the next island or the start of the next period. With no
-- api period on a side, the island stops at its first / last vote.
--
-- Renamed clubs keep the id the API gives them now for the whole period (Polska2050 for
-- Polska2050-TD, Demokracja for Republikanie, PSL-TD for PSL, Lewica for Nowa_Lewica); the
-- votes have the name of the day, but one club stays one id over time.
--
-- The facts take the club of a deputy on the day of an event from here, as club_key (a key of
-- dim_sejm__clubs): join on deputy_key and valid_from <= day < valid_to. A table, as the facts,
-- the club dimension and the club sizes all read it.
{{ config(materialized='table') }}

-- a membership is (deputy, club, join date); the rows are per function held in it
WITH memberships AS (
    SELECT
        deputy_key,
        term,
        club_id,
        join_date,
        arg_max(leave_date, last_seen_date) AS leave_date,
        max(last_seen_date) AS last_seen_date,
        bool_or(is_current) AS is_current
    FROM {{ ref('stg_sejm__clubs_members') }}
    GROUP BY deputy_key, term, club_id, join_date
),

api AS (
    SELECT
        deputy_key,
        term,
        club_id,
        join_date AS valid_from,
        least(
            coalesce(
                leave_date + 1,
                CASE WHEN NOT is_current THEN last_seen_date + 1 END,
                DATE '9999-12-31'
            ),
            -- the end of a dropped membership is not known to the day
            coalesce(
                lead(join_date) OVER (PARTITION BY deputy_key ORDER BY join_date),
                DATE '9999-12-31'
            )
        ) AS valid_to
    FROM memberships
),

-- the club of each deputy's votes, one per day (the last vote's)
vote_days AS (
    SELECT
        dv.deputy_key,
        v.term,
        v.voted_date AS vote_date,
        arg_max(dv.club, v.voted_at) AS club_id
    FROM {{ ref('fct_sejm__deputy_votes') }} AS dv
    INNER JOIN {{ ref('dim_sejm__votings') }} AS v ON dv.voting_key = v.voting_key
    WHERE dv.club IS NOT NULL
    GROUP BY dv.deputy_key, v.term, v.voted_date
),

-- vote days outside every api period, with the bounds of the gap they are in
uncovered AS (
    SELECT
        d.deputy_key,
        d.term,
        d.vote_date,
        d.club_id,
        max(a.valid_to) FILTER (WHERE a.valid_to <= d.vote_date) AS gap_start,
        min(a.valid_from) FILTER (WHERE a.valid_from > d.vote_date) AS gap_end
    FROM vote_days AS d
    LEFT JOIN api AS a ON d.deputy_key = a.deputy_key
    GROUP BY d.deputy_key, d.term, d.vote_date, d.club_id
    HAVING NOT coalesce(bool_or(d.vote_date >= a.valid_from AND d.vote_date < a.valid_to), FALSE)
),

changes AS (
    SELECT
        *,
        -- the first day of a gap starts an island too
        coalesce(
            club_id <> lag(club_id) OVER (
                PARTITION BY deputy_key, gap_start, gap_end ORDER BY vote_date
            ),
            TRUE
        ) AS is_new_club
    FROM uncovered
),

islands AS (
    SELECT
        deputy_key,
        term,
        club_id,
        gap_start,
        gap_end,
        island,
        min(vote_date) AS first_vote,
        max(vote_date) AS last_vote
    FROM (
        SELECT
            *,
            sum(is_new_club::INT) OVER (
                PARTITION BY deputy_key, gap_start, gap_end ORDER BY vote_date
            ) AS island
        FROM changes
    ) AS c
    GROUP BY ALL
),

from_votes AS (
    SELECT
        deputy_key,
        term,
        club_id,
        CASE WHEN island = 1 THEN coalesce(gap_start, first_vote) ELSE first_vote END
            AS valid_from,
        coalesce(
            lead(first_vote) OVER (
                PARTITION BY deputy_key, gap_start, gap_end ORDER BY island
            ),
            gap_end,
            last_vote + 1
        ) AS valid_to
    FROM islands
),

periods AS (
    SELECT
        *,
        'api' AS period_source
    FROM api
    UNION ALL
    SELECT
        *,
        'votes' AS period_source
    FROM from_votes
),

-- the API leaves the memberships open at the end of a term
terms AS (
    SELECT
        term,
        coalesce(end_date + 1, DATE '9999-12-31') AS term_valid_to
    FROM {{ ref('terms') }}
),

-- full names from the API; NULL for a club no snapshot caught (it has the short id only)
club_names AS (
    SELECT
        term,
        club_id,
        club_name
    FROM {{ ref('stg_sejm__clubs') }}
)

SELECT
    p.deputy_key,
    p.term,
    p.club_id,
    {{ dbt_utils.generate_surrogate_key(['p.term', 'p.club_id']) }} AS club_key,
    n.club_name,
    p.valid_from,
    least(p.valid_to, t.term_valid_to) AS valid_to,
    p.period_source
FROM periods AS p
INNER JOIN terms AS t ON p.term = t.term
LEFT JOIN club_names AS n
    ON
        p.term = n.term
        AND p.club_id = n.club_id
