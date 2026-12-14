-- Interpellations and written questions, one row per inquiry (inquiry_key): both kinds of the
-- deputies' questions to the government in one table, with the parsed text and the replies
-- summed up. Who asked is in fct_sejm__inquiry_authors, one row per co-author.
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
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain to the measures
SELECT  -- noqa: ST06
    -- grain: one inquiry
    i.inquiry_key,
    i.kind,
    i.term,
    i.inquiry_number,

    -- the inquiry
    i.title,
    i.receipt_date,
    i.sent_date,
    i.modified_at,
    i.recipients,
    i.recipient_details,
    t.body_text,
    t.char_count,
    t.body_text IS NOT NULL AS has_text,
    i.links,
    i.replies,
    -- JSON array of the authors' deputy ids as strings (fct_sejm__inquiry_authors unnests it)
    i.author_ids,

    -- replies
    coalesce(r.answers_count, 0) AS answers_count,
    coalesce(r.prolongations_count, 0) AS prolongations_count,
    coalesce(r.answers_count, 0) > 0 AS is_answered,
    r.first_answer_date,
    r.last_answer_date,
    r.first_answer_date - i.sent_date AS days_to_first_answer,
    i.answer_delayed_days
FROM inquiries AS i
LEFT JOIN texts AS t ON i.inquiry_key = t.inquiry_key
LEFT JOIN replies AS r ON i.inquiry_key = r.inquiry_key
