-- Interpellations and written questions, one row per inquiry (inquiry_key): both kinds of the
-- deputies' questions to the government in one table, with the parsed text and the replies
-- summed up. Who asked is in fct_sejm__inquiry_authors, one row per co-author.
--
-- An author not satisfied with the answer to an interpellation may ask again. The repeat keeps
-- the number, so it is not an inquiry of its own here: the is_repeated / repeat_* columns tell
-- about it, and every other column (replies, answer dates) is about the first asking.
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
        loaded_at,
        author_ids,
        recipients,
        recipient_details,
        replies,
        links,
        repeated_interpellation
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
        loaded_at,
        author_ids,
        recipients,
        recipient_details,
        replies,
        links,
        NULL::JSON AS repeated_interpellation
    FROM {{ ref('stg_sejm__written_questions') }}
),

-- What the API has only inside the JSON columns
details AS (
    SELECT
        inquiry_key,
        -- The day the inquiry was first sent to a recipient. The API's sentDate is not it once
        -- an interpellation is repeated (it becomes the day the repeat was sent, after the
        -- answer) or sent to one more recipient later; the recipients' own dates stay.
        coalesce(
            list_min(json_extract_string(recipient_details, '$[*].sent'))::DATE, sent_date
        ) AS sent_date,
        -- the first repeat; NULL without one
        list_min(json_extract_string(repeated_interpellation, '$[*].receiptDate'))::DATE
            AS repeat_receipt_date,
        -- a reply that is not a prolongation, to any of the repeats
        list_contains(
            json_extract_string(repeated_interpellation, '$[*].replies[*].prolongation'), 'false'
        ) AS is_repeat_answered
    FROM inquiries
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

recipient_list AS (
    SELECT
        inquiry_key,
        loaded_at,
        -- as reply_list: columns answerdelayeddays, name, sent
        unnest(  -- noqa: AL03
            from_json(
                recipient_details,
                '[{"answerDelayedDays": "BIGINT", "name": "VARCHAR", "sent": "DATE"}]'
            ),
            recursive := TRUE
        )
    FROM inquiries
),

-- The API counts answerDelayedDays on the day it is asked and doesn't move lastModified as the
-- delay grows, so the loaded value stays as it was on the day of the load. Counted here again,
-- per recipient and up to the build date, by the API's own rule: days since the inquiry was
-- sent, less the 21 the recipient has for the answer. A prolongation doesn't move that term.
-- The API passes to the current day only in the afternoon: until then it shows a day less.
--
-- What the API has to tell is whether it counts a delay at all. It does for a recipient late on
-- the day of the load, and will for one still in time then if nobody has answered. A 0 loaded
-- after the term means the inquiry was closed without an answer, which no field says (3309 of
-- term 10). 28 is the term and a week to spare: _loaded_at may be 2 days later than the day the
-- API counted for.
--
-- Two gaps stay, as the API leaves no trace of either:
--   - an inquiry closed before the term counts as overdue;
--   - when some of the recipients answered and nothing changed after the term, the silent ones
--     stay at 0. The API counts a delay for few of them: in 12 of 44 inquiries (2026-12), e.g.
--     in 21089 but not in 19715.
recipient_delays AS (
    SELECT
        l.inquiry_key,
        l.name,
        l.sent,
        CASE
            WHEN
                l.answerdelayeddays > 0
                OR (coalesce(r.answers_count, 0) = 0 AND l.loaded_at::DATE - l.sent <= 28)
                THEN greatest(current_date - l.sent - 21, 0)
            ELSE 0
        END AS answer_delayed_days
    FROM recipient_list AS l
    LEFT JOIN replies AS r ON l.inquiry_key = r.inquiry_key
),

delays AS (
    SELECT
        inquiry_key,
        -- the API's shape; its order is not kept, as it changes from one request to another
        to_json(
            list(
                { 'answerDelayedDays': answer_delayed_days, 'name': name, 'sent': sent }
                ORDER BY sent, name
            )
        ) AS recipient_details,
        max(answer_delayed_days) AS answer_delayed_days
    FROM recipient_delays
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
    d.sent_date,
    i.modified_at,
    i.recipients,
    coalesce(dl.recipient_details, i.recipient_details) AS recipient_details,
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
    r.first_answer_date - d.sent_date AS days_to_first_answer,
    -- 0 without recipients, as in the API
    coalesce(dl.answer_delayed_days, 0) AS answer_delayed_days,
    current_date AS as_of_date,

    -- asked again after the answer; NULL for written questions, which can't be repeated
    CASE WHEN i.kind = 'interpellation' THEN d.repeat_receipt_date IS NOT NULL END AS is_repeated,
    d.repeat_receipt_date,
    d.is_repeat_answered
FROM inquiries AS i
INNER JOIN details AS d ON i.inquiry_key = d.inquiry_key
LEFT JOIN texts AS t ON i.inquiry_key = t.inquiry_key
LEFT JOIN replies AS r ON i.inquiry_key = r.inquiry_key
LEFT JOIN delays AS dl ON i.inquiry_key = dl.inquiry_key
