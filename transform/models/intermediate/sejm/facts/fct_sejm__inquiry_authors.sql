-- Authors of interpellations and written questions, one row per (inquiry, author): a
-- co-authored inquiry has a row per co-author. A line of its inquiry (fct_sejm__inquiries,
-- inquiry_key), with the author's club on the receipt date (club_key, and club_day_key for the
-- club's size that day in fct_sejm__club_daily_size) and the templated-copy flag, which is
-- per author (stg_sejm__inquiry_duplicates).
WITH inquiries AS (
    SELECT
        inquiry_key,
        kind,
        term,
        inquiry_number,
        receipt_date,
        author_ids
    FROM {{ ref('fct_sejm__inquiries') }}
),

-- one row per (inquiry, author); author_ids is a JSON array of deputy ids as strings, in the
-- order the API lists them (author_position)
authors AS (
    SELECT
        inquiry_key,
        kind,
        term,
        inquiry_number,
        receipt_date,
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

author_rows AS (
    SELECT
        *,
        {{ dbt_utils.generate_surrogate_key(['kind', 'term', 'inquiry_number', 'deputy_id']) }}
            AS inquiry_author_key,
        {{ dbt_utils.generate_surrogate_key(['term', 'deputy_id']) }} AS deputy_key
    FROM authors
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

-- club membership periods, half-open [valid_from, valid_to)
club_periods AS (
    SELECT
        deputy_key,
        term,
        club_id,
        club_key,
        valid_from,
        valid_to
    FROM {{ ref('int_sejm__deputy_club_periods') }}
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the keys to the measures
SELECT  -- noqa: ST06
    -- grain: (inquiry, author)
    ar.inquiry_author_key,
    ar.inquiry_key,
    ar.kind,
    ar.term,
    ar.inquiry_number,
    ar.deputy_id,

    -- keys: the author, their club on the receipt date and its size that day
    ar.deputy_key,
    ar.receipt_date,
    cp.club_key,
    CASE
        WHEN cp.club_id IS NOT NULL
            THEN {{ dbt_utils.generate_surrogate_key([
                'cp.term', 'cp.club_id', 'ar.receipt_date'
            ]) }}
    END AS club_day_key,

    -- authors
    ar.authors_count,
    ar.author_position,
    ar.authors_count > 1 AS is_coauthored,

    -- templated copies (per author: a copy of what this deputy filed the same day)
    coalesce(dup.is_duplicate, FALSE) AS is_duplicate,
    dup.original_inquiry_number,
    dup.duplicate_cluster_size,
    dup.duplicate_edit_words,

    -- for aggregation
    ar.author_position = 1 AS is_inquiry_row,
    1.0 / ar.authors_count AS author_weight
FROM author_rows AS ar
LEFT JOIN duplicates AS dup ON ar.inquiry_author_key = dup.inquiry_author_key
LEFT JOIN club_periods AS cp
    ON
        ar.deputy_key = cp.deputy_key
        AND ar.receipt_date >= cp.valid_from
        AND ar.receipt_date < cp.valid_to
