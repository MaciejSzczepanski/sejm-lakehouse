-- Daily interpellations and written questions per club, one row per (term, club, date) that the
-- club existed (int_sejm__club_daily_size). A co-authored inquiry counts once per club that had
-- at least one co-author on the receipt date, so summing across clubs overcounts cross-club
-- inquiries (take Sejm totals from obt_sejm__inquiry). Every measure is additive across days;
-- compute shares and means (e.g. group_authors_sum / group_count) after summing.
-- The inquiries_* block sums both kinds: they are the same instrument of deputy oversight in
-- practice (interpellations for broader matters, written questions for narrower ones).
WITH dedup_inquiries AS (
    SELECT
        term,
        receipt_date,
        club_id_at_receipt,
        kind,
        is_duplicate,
        is_coauthored,
        authors_count,
        -- co-authors of the inquiry who sat in this club on the receipt date
        count(*) OVER (PARTITION BY inquiry_key, club_id_at_receipt) AS club_authors_count
    FROM {{ ref('obt_sejm__inquiry') }}
    -- one row per (inquiry, club); non-duplicate first, so one original copy among the club's
    -- co-authors makes it unique
    QUALIFY row_number() OVER (
        PARTITION BY inquiry_key, club_id_at_receipt
        ORDER BY is_duplicate, author_position
    ) = 1
),

club_days AS (
    SELECT
        club_day_key,
        term,
        club_id,
        club_name,
        date,
        members_count,
        inferred_members_count,
        deputies_count,
        members_share
    FROM {{ ref('int_sejm__club_daily_size') }}
),

inquiries_stats AS (
    SELECT
        term,
        receipt_date,
        club_id_at_receipt,

        -- interpellations
        count_if(kind = 'interpellation') AS interpellations_count,
        count_if(is_duplicate AND kind = 'interpellation') AS interpellations_duplicated_count,
        count_if(NOT is_duplicate AND kind = 'interpellation') AS interpellations_unique_count,
        count_if(NOT is_duplicate AND is_coauthored AND kind = 'interpellation')
            AS interpellations_group_count,
        count_if(NOT is_duplicate AND NOT is_coauthored AND kind = 'interpellation')
            AS interpellations_alone_count,
        sum(authors_count) FILTER (
            WHERE NOT is_duplicate AND is_coauthored AND kind = 'interpellation'
        ) AS interpellations_group_authors_sum,
        sum(club_authors_count) FILTER (
            WHERE NOT is_duplicate AND is_coauthored AND kind = 'interpellation'
        ) AS interpellations_group_club_authors_sum,

        -- written questions
        count_if(kind = 'written_question') AS written_questions_count,
        count_if(is_duplicate AND kind = 'written_question') AS written_questions_duplicated_count,
        count_if(NOT is_duplicate AND kind = 'written_question') AS written_questions_unique_count,
        count_if(NOT is_duplicate AND is_coauthored AND kind = 'written_question')
            AS written_questions_group_count,
        count_if(NOT is_duplicate AND NOT is_coauthored AND kind = 'written_question')
            AS written_questions_alone_count,
        sum(authors_count) FILTER (
            WHERE NOT is_duplicate AND is_coauthored AND kind = 'written_question'
        ) AS written_questions_group_authors_sum,
        sum(club_authors_count) FILTER (
            WHERE NOT is_duplicate AND is_coauthored AND kind = 'written_question'
        ) AS written_questions_group_club_authors_sum,

        -- inquiries
        count(*) AS inquiries_count,
        count_if(is_duplicate) AS inquiries_duplicated_count,
        count_if(NOT is_duplicate) AS inquiries_unique_count,
        count_if(NOT is_duplicate AND is_coauthored) AS inquiries_group_count,
        count_if(NOT is_duplicate AND NOT is_coauthored) AS inquiries_alone_count,
        sum(authors_count) FILTER (WHERE NOT is_duplicate AND is_coauthored)
            AS inquiries_group_authors_sum,
        sum(club_authors_count) FILTER (WHERE NOT is_duplicate AND is_coauthored)
            AS inquiries_group_club_authors_sum
    FROM dedup_inquiries
    GROUP BY term, receipt_date, club_id_at_receipt
)

SELECT
    -- grain: (term, club, date)
    cd.club_day_key,
    cd.term,
    cd.club_id,
    cd.club_name,
    cd.date,

    -- club size on the date
    cd.members_count,
    cd.inferred_members_count,
    cd.deputies_count,
    cd.members_share,

    -- interpellations
    coalesce(si.interpellations_count, 0) AS interpellations_count,
    coalesce(si.interpellations_duplicated_count, 0) AS interpellations_duplicated_count,
    coalesce(si.interpellations_unique_count, 0) AS interpellations_unique_count,
    coalesce(si.interpellations_group_count, 0) AS interpellations_group_count,
    coalesce(si.interpellations_alone_count, 0) AS interpellations_alone_count,
    coalesce(si.interpellations_group_authors_sum, 0) AS interpellations_group_authors_sum,
    coalesce(si.interpellations_group_club_authors_sum, 0)
        AS interpellations_group_club_authors_sum,

    -- written questions
    coalesce(si.written_questions_count, 0) AS written_questions_count,
    coalesce(si.written_questions_duplicated_count, 0) AS written_questions_duplicated_count,
    coalesce(si.written_questions_unique_count, 0) AS written_questions_unique_count,
    coalesce(si.written_questions_group_count, 0) AS written_questions_group_count,
    coalesce(si.written_questions_alone_count, 0) AS written_questions_alone_count,
    coalesce(si.written_questions_group_authors_sum, 0) AS written_questions_group_authors_sum,
    coalesce(si.written_questions_group_club_authors_sum, 0)
        AS written_questions_group_club_authors_sum,

    -- inquiries
    coalesce(si.inquiries_count, 0) AS inquiries_count,
    coalesce(si.inquiries_duplicated_count, 0) AS inquiries_duplicated_count,
    coalesce(si.inquiries_unique_count, 0) AS inquiries_unique_count,
    coalesce(si.inquiries_group_count, 0) AS inquiries_group_count,
    coalesce(si.inquiries_alone_count, 0) AS inquiries_alone_count,
    coalesce(si.inquiries_group_authors_sum, 0) AS inquiries_group_authors_sum,
    coalesce(si.inquiries_group_club_authors_sum, 0) AS inquiries_group_club_authors_sum
FROM club_days AS cd
LEFT JOIN inquiries_stats AS si
    ON
        cd.term = si.term
        AND cd.date = si.receipt_date
        AND cd.club_id = si.club_id_at_receipt
