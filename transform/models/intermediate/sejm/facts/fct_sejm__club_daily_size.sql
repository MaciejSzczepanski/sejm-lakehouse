-- Size of each club and circle (koło) per day, one row per (term, club, date) with at least one
-- member - a periodic snapshot fact, the denominator for per-deputy rates. Counted from
-- int_sejm__deputy_club_periods, so a renamed club is one club_id over time; over a range of
-- days, the average size is sum(members_count) / number of days (club-days, not the size on
-- one day).
--
-- Days run to today; an ended term to its end date (periods are cut there). On the first day
-- of a term the previous one is already over, so days of two terms never overlap.

WITH periods AS (
    SELECT
        term,
        club_id,
        club_key,
        club_name,
        valid_from,
        valid_to,
        period_source
    FROM {{ ref('int_sejm__deputy_club_periods') }}
),

dates AS (
    SELECT date
    FROM {{ ref('dim__dates') }}
),

members AS (
    SELECT
        p.term,
        p.club_id,
        p.club_key,
        p.club_name,
        d.date,
        count(*) AS members_count,
        -- members whose period here is inferred from their votes (period_source votes): the
        -- day they joined or left is known to the gap between two sitting days only
        count(*) FILTER (WHERE p.period_source = 'votes') AS inferred_members_count
    FROM periods AS p
    INNER JOIN dates AS d
        ON
            p.valid_from <= d.date
            AND p.valid_to > d.date
    GROUP BY p.term, p.club_id, p.club_key, p.club_name, d.date
),

totals AS (
    SELECT
        *,
        -- deputies in any club or circle that day, unaffiliated deputies included (club_id
        -- niez.); below 460 while a vacated seat is not filled yet
        sum(members_count) OVER (PARTITION BY term, date) AS deputies_count
    FROM members
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['term', 'club_id', 'date']) }} AS club_day_key,
    term,
    club_id,
    club_key,
    club_name,
    date,
    members_count,
    inferred_members_count,
    deputies_count,
    members_count / deputies_count AS members_share
FROM totals
