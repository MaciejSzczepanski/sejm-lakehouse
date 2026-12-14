-- Clubs and circles (koła), one row per term and club id (club_key): the club dimension the
-- facts point to with the deputy's club on the day of an event.
--
-- Every club id the models use: the clubs of the API's club list (stg_sejm__clubs, the daily
-- snapshots put together), of the deputies' club periods and of the votes
-- (int_sejm__voting_club_ids). The last two add the clubs no snapshot caught - dissolved
-- before the first one (Kukiz15) or in a term without any (term 9) - and niez., the deputies
-- outside any club; these have no name (is_listed false). A renamed club is one id over
-- time, the one the API gives it now (see int_sejm__deputy_club_periods).
WITH club_ids AS (
    SELECT
        term,
        club_id
    FROM {{ ref('stg_sejm__clubs') }}
    UNION
    SELECT
        term,
        club_id
    FROM {{ ref('int_sejm__deputy_club_periods') }}
    UNION
    SELECT
        term,
        club_id
    FROM {{ ref('int_sejm__voting_club_ids') }}
),

listed AS (
    SELECT
        term,
        club_id,
        club_name,
        first_seen_date,
        last_seen_date,
        is_current
    FROM {{ ref('stg_sejm__clubs') }}
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['c.term', 'c.club_id']) }} AS club_key,
    c.term,
    c.club_id,
    l.club_name,
    l.club_id IS NOT NULL AS is_listed,
    l.first_seen_date,
    l.last_seen_date,
    l.is_current
FROM club_ids AS c
LEFT JOIN listed AS l
    ON
        c.term = l.term
        AND c.club_id = l.club_id
