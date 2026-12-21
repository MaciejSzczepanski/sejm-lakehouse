-- Interpellations and written questions, one row per (inquiry, author): a co-authored inquiry
-- is on the row of every co-author, with the author's club on the receipt date and the size
-- of that club on that day. Inquiry columns (text, replies) repeat on the rows of an inquiry.
--
-- Typical filters / measures:
--   inquiry totals                    is_inquiry_row (one row per inquiry)
--   inquiries of a deputy             all rows of the deputy
--   club totals, co-authored shared   sum(author_weight) - an inquiry counts once in all
--   inquiries per deputy of a club    sum(author_weight) / avg club size over the period
--                                     (fct_sejm__club_daily_size: sum(members_count) / days)
--   without templated copies          NOT is_duplicate (a copy of another inquiry the same
--                                     author filed the same day, stg_sejm__inquiry_duplicates)
--
-- The authors are fct_sejm__inquiry_authors, the inquiry's own columns fct_sejm__inquiries.
-- Deputy attributes are as they stand now (dim_sejm__deputies, the latest snapshot), except
-- the *_at_receipt ones: the club is the fact's, of the receipt date.

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (inquiry, author)
    a.inquiry_author_key,
    a.inquiry_key,
    a.kind,
    a.term,
    a.inquiry_number,
    a.deputy_id,

    -- inquiry
    i.title,
    i.receipt_date,
    {{ date_columns('d', 'receipt') }},
    i.sent_date,
    i.modified_at,
    i.recipients,
    i.recipient_details,
    i.body_text,
    i.char_count,
    i.has_text,
    i.links,
    i.replies,

    -- authors
    a.authors_count,
    a.author_position,
    a.is_coauthored,

    -- deputy: identity
    dp.deputy_name,
    dp.deputy_name_sortable,
    dp.first_name,
    dp.second_name,
    dp.last_name,

    -- deputy: on the receipt date
    cl.club_id AS club_id_at_receipt,
    cl.club_name AS club_name_at_receipt,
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
    a.is_duplicate,
    a.original_inquiry_number,
    a.duplicate_cluster_size,
    a.duplicate_edit_words,

    -- replies
    i.answers_count,
    i.prolongations_count,
    i.is_answered,
    i.first_answer_date,
    i.last_answer_date,
    i.days_to_first_answer,
    i.answer_delayed_days,
    i.as_of_date,
    i.is_repeated,
    i.repeat_receipt_date,
    i.is_repeat_answered,

    -- for aggregation
    a.is_inquiry_row,
    a.author_weight
FROM {{ ref('fct_sejm__inquiry_authors') }} AS a
INNER JOIN {{ ref('fct_sejm__inquiries') }} AS i ON a.inquiry_key = i.inquiry_key
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS dp ON a.deputy_key = dp.deputy_key
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS cl ON a.club_key = cl.club_key
LEFT JOIN {{ ref('fct_sejm__club_daily_size') }} AS cs ON a.club_day_key = cs.club_day_key
LEFT JOIN {{ ref('dim__dates') }} AS d ON i.receipt_date = d.date
