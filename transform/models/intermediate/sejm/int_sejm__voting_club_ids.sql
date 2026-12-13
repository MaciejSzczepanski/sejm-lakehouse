-- The club ids of the club names in the votes, one row per (term, club name): a vote carries
-- the club's name of the day (Polska2050-TD, PSL, Nowa_Lewica, Republikanie), while
-- int_sejm__deputy_club_periods keeps one id per club over time - the one the API gives it
-- now (Polska2050, PSL-TD, Lewica, Demokracja). No list is kept by hand: a name takes the club
-- its deputies were in on the day they voted under it (int_sejm__deputy_club_periods), the
-- most common one. In term 10 every name points to a single club (a deputy switching clubs
-- the day of a vote aside).
--
-- A name whose deputies are outside any club in the periods (niez.) keeps its own id: in
-- term 9, with no membership load, the koło Polska2050 is niez. in the API.
WITH votes AS (
    SELECT
        v.term,
        dv.club,
        p.club_id,
        count(*) AS votes_count
    FROM {{ ref('int_sejm__deputy_voting') }} AS dv
    INNER JOIN {{ ref('int_sejm__votings') }} AS v ON dv.voting_key = v.voting_key
    LEFT JOIN {{ ref('int_sejm__deputy_club_periods') }} AS p
        ON
            dv.deputy_key = p.deputy_key
            AND v.voted_date >= p.valid_from
            AND v.voted_date < p.valid_to
    WHERE dv.club IS NOT NULL
    GROUP BY v.term, dv.club, p.club_id
),

ranked AS (
    SELECT
        term,
        club,
        sum(votes_count) AS votes_count,
        arg_max(club_id, votes_count) AS top_club_id,
        max(votes_count) AS top_votes_count
    FROM votes
    GROUP BY term, club
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['term', 'club']) }} AS voting_club_id_key,
    term,
    club,
    CASE
        WHEN top_club_id IS NULL OR (top_club_id = 'niez.' AND club <> 'niez.') THEN club
        ELSE top_club_id
    END AS club_id,
    votes_count,
    top_votes_count / votes_count AS club_id_share
FROM ranked
