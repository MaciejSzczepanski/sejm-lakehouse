-- Who stands behind a deputies' bill or draft resolution, one row per print with a fetched
-- cover letter: the signatories' clubs on the receipt day and their sides.
--
--   sponsor_club_mix  single_club / multi_club, by the clubs of the resolved signatories
--                     (deputies outside any club left out); NULL when none is in a club
--   main_club_id      the club with most signatures; NULL on a tie of two or more clubs
--                     (is_main_club_tied) - sponsor_clubs still lists them all
--   sponsor_side      coalition / opposition when every signatory in a club is on that side
--                     (seed coalition_clubs, any other club is opposition), mixed when both
--                     sides signed, unaffiliated when only deputies outside any club did;
--                     NULL when no signatory was resolved or, for clubs, the term has no
--                     seed rows
WITH covers AS (
    SELECT
        term,
        print_number,
        parse_status,
        signatories_count
    FROM {{ ref('stg_sejm__print_cover_texts') }}
),

signatories AS (
    SELECT
        print_signatory_key,
        term,
        print_number,
        signatory_position,
        name_label,
        deputy_key,
        match_method,
        receipt_date,
        club_id,
        club_side
    FROM {{ ref('int_sejm__print_signatories') }}
),

club_counts AS (
    SELECT
        term,
        print_number,
        club_id,
        count(*) AS signatories_count
    FROM signatories
    WHERE club_id IS NOT NULL AND club_id <> 'niez.'
    GROUP BY ALL
),

-- how many clubs share the most signatures of the print: more than one is a tie
top_clubs AS (
    SELECT
        *,
        signatories_count = max(signatories_count) OVER (PARTITION BY term, print_number)
            AS is_top_club
    FROM club_counts
),

clubs AS (
    SELECT
        term,
        print_number,
        list(club_id ORDER BY signatories_count DESC, club_id ASC) AS sponsor_clubs,
        count(*) AS sponsor_clubs_count,
        count(*) FILTER (WHERE is_top_club) > 1 AS is_main_club_tied,
        -- the only top club; none on a tie
        CASE
            WHEN count(*) FILTER (WHERE is_top_club) = 1
                THEN any_value(club_id) FILTER (WHERE is_top_club)
        END AS main_club_id,
        max(signatories_count) AS main_club_signatories_count
    FROM top_clubs
    GROUP BY ALL
),

sides AS (
    SELECT
        term,
        print_number,
        count(deputy_key) AS resolved_signatories_count,
        count(*) FILTER (WHERE club_side = 'coalition') AS coalition_signatories_count,
        count(*) FILTER (WHERE club_side = 'opposition') AS opposition_signatories_count,
        count(*) FILTER (WHERE deputy_key IS NOT NULL AND (club_id IS NULL OR club_id = 'niez.'))
            AS unaffiliated_signatories_count
    FROM signatories
    GROUP BY ALL
)

SELECT
    c.term,
    c.print_number,
    c.parse_status,
    c.signatories_count,
    s.resolved_signatories_count,
    s.coalition_signatories_count,
    s.opposition_signatories_count,
    s.unaffiliated_signatories_count,
    cl.sponsor_clubs,
    cl.sponsor_clubs_count,
    cl.main_club_id,
    cl.is_main_club_tied,
    cl.main_club_signatories_count,
    {{ dbt_utils.generate_surrogate_key(['c.term', 'c.print_number']) }} AS print_sponsor_key,
    cl.main_club_signatories_count / c.signatories_count AS main_club_share,
    CASE
        WHEN cl.sponsor_clubs_count = 1 THEN 'single_club'
        WHEN cl.sponsor_clubs_count > 1 THEN 'multi_club'
    END AS sponsor_club_mix,
    CASE
        WHEN s.coalition_signatories_count > 0 AND s.opposition_signatories_count > 0
            THEN 'mixed'
        WHEN s.coalition_signatories_count > 0 THEN 'coalition'
        WHEN s.opposition_signatories_count > 0 THEN 'opposition'
        WHEN s.unaffiliated_signatories_count > 0 THEN 'unaffiliated'
    END AS sponsor_side
FROM covers AS c
LEFT JOIN sides AS s
    ON c.term = s.term AND c.print_number = s.print_number
LEFT JOIN clubs AS cl
    ON c.term = cl.term AND c.print_number = cl.print_number
