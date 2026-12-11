-- Interpellations and written questions, one row per (inquiry, author): a co-authored inquiry
-- is on the row of every co-author, with the author's club on the receipt date and the size
-- of that club on that day. Inquiry columns (text, replies) repeat on the rows of an inquiry.
--
-- Typical filters / measures:
--   inquiry totals                    is_inquiry_row (one row per inquiry)
--   inquiries of a deputy             all rows of the deputy
--   club totals, co-authored shared   sum(author_weight) - an inquiry counts once in all
--   inquiries per deputy of a club    sum(author_weight) / avg club size over the period
--                                     (int_sejm__club_daily_size: sum(members_count) / days)
--   without templated copies          NOT is_duplicate (a copy of another inquiry the same
--                                     author filed the same day, stg_sejm__inquiry_duplicates)
WITH inquiries AS (
    SELECT
        inquiry_key,
        kind,
        term,
        interpellation_number AS inquiry_number,
        title,
        receipt_date,
        sent_date,
        modified_at,
        answer_delayed_days,
        author_ids,
        recipients,
        recipient_details,
        replies,
        links
    FROM {{ ref('stg_sejm__interpellations') }}

    UNION ALL

    SELECT
        inquiry_key,
        kind,
        term,
        written_question_number AS inquiry_number,
        title,
        receipt_date,
        sent_date,
        modified_at,
        answer_delayed_days,
        author_ids,
        recipients,
        recipient_details,
        replies,
        links
    FROM {{ ref('stg_sejm__written_questions') }}
),

-- one row per (inquiry, author); author_ids is a JSON array of deputy ids as strings, in the
-- order the API lists them (author_position)
authors AS (
    SELECT
        inquiry_key,
        kind,
        term,
        inquiry_number,
        unnest(author_list)::BIGINT AS deputy_id,
        generate_subscripts(author_list, 1) AS author_position,
        len(author_list) AS authors_count
    FROM (
        SELECT
            *,
            from_json(author_ids, '["VARCHAR"]') AS author_list
        FROM inquiries
    ) AS i
),

-- replies: answers, and prolongations (the recipient asks for more time, no answer yet)
reply_list AS (
    SELECT
        inquiry_key,
        -- recursive unnest: a column per struct field (receiptdate, prolongation), no alias
        unnest(  -- noqa: AL03
            from_json(replies, '[{"receiptDate": "VARCHAR", "prolongation": "BOOLEAN"}]'),
            recursive := TRUE
        )
    FROM inquiries
),

replies AS (
    SELECT
        inquiry_key,
        count(*) FILTER (WHERE NOT prolongation) AS answers_count,
        count(*) FILTER (WHERE prolongation) AS prolongations_count,
        min(receiptdate::DATE) FILTER (WHERE NOT prolongation) AS first_answer_date,
        max(receiptdate::DATE) FILTER (WHERE NOT prolongation) AS last_answer_date
    FROM reply_list
    GROUP BY inquiry_key
),

texts AS (
    SELECT
        inquiry_key,
        body_text,
        char_count
    FROM {{ ref('stg_sejm__inquiry_texts') }}
),

duplicates AS (
    SELECT
        inquiry_author_key,
        is_duplicate,
        original_inquiry_number,
        cluster_size AS duplicate_cluster_size,
        edit_words AS duplicate_edit_words
    FROM {{ ref('stg_sejm__inquiry_duplicates') }}
),

-- the latest snapshot of the deputy list: attributes as they stand now, not on the receipt
-- date - except the club, taken from club_periods below
deputies AS (
    SELECT
        deputy_key,
        first_last_name AS deputy_name,
        last_first_name AS deputy_name_sortable,
        first_name,
        second_name,
        last_name,
        club_id AS current_club_id,
        is_active AS is_deputy_active,
        inactive_cause,
        waiver_desc AS mandate_end_description,
        district_number,
        district_name,
        voivodeship,
        number_of_votes,
        birth_date,
        birth_location,
        education_level,
        profession
    FROM {{ ref('stg_sejm__deputies') }}
),

-- club membership periods, half-open [valid_from, valid_to)
club_periods AS (
    SELECT
        deputy_key,
        club_id,
        club_name,
        valid_from,
        valid_to
    FROM {{ ref('int_sejm__deputy_club_periods') }}
),

club_sizes AS (
    SELECT
        term,
        club_id,
        date,
        members_count,
        inferred_members_count,
        deputies_count,
        members_share
    FROM {{ ref('int_sejm__club_daily_size') }}
),

dates AS (
    SELECT
        date,
        year,
        month,
        day,
        day_of_week,
        day_name
    FROM {{ ref('int__dates') }}
),

author_rows AS (
    SELECT
        *,
        {{ dbt_utils.generate_surrogate_key(['kind', 'term', 'inquiry_number', 'deputy_id']) }}
            AS inquiry_author_key,
        {{ dbt_utils.generate_surrogate_key(['term', 'deputy_id']) }} AS deputy_key
    FROM authors
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (inquiry, author)
    ar.inquiry_author_key,
    ar.inquiry_key,
    ar.kind,
    ar.term,
    ar.inquiry_number,
    ar.deputy_id,

    -- inquiry
    i.title,
    i.receipt_date,
    {{ date_columns('d', 'receipt') }},
    i.sent_date,
    i.modified_at,
    i.recipients,
    i.recipient_details,
    t.body_text,
    t.char_count,
    t.body_text IS NOT NULL AS has_text,
    i.links,
    i.replies,

    -- authors
    ar.authors_count,
    ar.author_position,
    ar.authors_count > 1 AS is_coauthored,

    -- deputy: identity
    dp.deputy_name,
    dp.deputy_name_sortable,
    dp.first_name,
    dp.second_name,
    dp.last_name,

    -- deputy: on the receipt date
    cp.club_id AS club_id_at_receipt,
    cp.club_name AS club_name_at_receipt,
    cs.members_count AS club_members_count_at_receipt,
    cs.inferred_members_count AS club_inferred_members_count_at_receipt,
    cs.members_share AS club_members_share_at_receipt,
    cs.deputies_count AS deputies_count_at_receipt,
    extract(YEAR FROM age(i.receipt_date, dp.birth_date)) AS age_at_receipt,

    -- deputy: as they stand now (latest snapshot)
    dp.current_club_id,
    dp.is_deputy_active,
    dp.inactive_cause,
    dp.mandate_end_description,
    dp.district_number,
    dp.district_name,
    dp.voivodeship,
    dp.number_of_votes,
    dp.birth_date,
    dp.birth_location,
    dp.education_level,
    dp.profession,

    -- templated copies (per author: a copy of what this deputy filed the same day)
    coalesce(dup.is_duplicate, FALSE) AS is_duplicate,
    dup.original_inquiry_number,
    dup.duplicate_cluster_size,
    dup.duplicate_edit_words,

    -- replies
    coalesce(r.answers_count, 0) AS answers_count,
    coalesce(r.prolongations_count, 0) AS prolongations_count,
    coalesce(r.answers_count, 0) > 0 AS is_answered,
    r.first_answer_date,
    r.last_answer_date,
    r.first_answer_date - i.sent_date AS days_to_first_answer,
    i.answer_delayed_days,

    -- for aggregation
    ar.author_position = 1 AS is_inquiry_row,
    1.0 / ar.authors_count AS author_weight
FROM author_rows AS ar
INNER JOIN inquiries AS i ON ar.inquiry_key = i.inquiry_key
LEFT JOIN texts AS t ON ar.inquiry_key = t.inquiry_key
LEFT JOIN replies AS r ON ar.inquiry_key = r.inquiry_key
LEFT JOIN duplicates AS dup ON ar.inquiry_author_key = dup.inquiry_author_key
LEFT JOIN deputies AS dp ON ar.deputy_key = dp.deputy_key
LEFT JOIN club_periods AS cp
    ON
        ar.deputy_key = cp.deputy_key
        AND i.receipt_date >= cp.valid_from
        AND i.receipt_date < cp.valid_to
LEFT JOIN club_sizes AS cs
    ON
        ar.term = cs.term
        AND cp.club_id = cs.club_id
        AND i.receipt_date = cs.date
LEFT JOIN dates AS d ON i.receipt_date = d.date
