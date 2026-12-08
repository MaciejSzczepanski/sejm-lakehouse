-- Heckling between two deputies, one row per pair of deputies and sitting day: the verbal
-- notes of obt_sejm__statement_interjections with a deputy_pair_key, summed up. Nothing is
-- lost to the grain - the direction (a_to_b / b_to_a), where the notes were (speeches, the
-- presiding officer's turns, statement 0) and what they concerned (agenda items) are kept -
-- so it sums further to a pair over a sitting, a month, the term.
--
-- Deputy a and deputy b are the pair in alphabetical order (surname first), as in
-- deputy_pair_label; a_to_b counts the notes of a in turns of b.
WITH notes AS (
    SELECT
        deputy_pair_key,
        deputy_pair_label,
        term,
        sitting_number,
        sitting_date,
        sitting_title,
        sitting_year,
        sitting_month,
        sitting_day_of_month,
        sitting_day_of_week,
        sitting_day_name,
        statement_number,
        is_proceedings_record,
        agenda_item_numbers,
        agenda_title,
        interrupted_is_statement_speaker,
        interrupted_speaker_type,
        interjection_char_count,
        interjection_tokens_count,
        interjector_deputy_id,
        interjector_name_sortable,
        interjector_club_id_at_sitting,
        interjector_club_name_at_sitting,
        interrupted_deputy_id,
        interrupted_name_sortable,
        interrupted_club_id_at_sitting,
        interrupted_club_name_at_sitting,
        is_same_club,
        -- a: the first of the pair alphabetically, as in deputy_pair_label
        interjector_name_sortable < interrupted_name_sortable
        OR (
            interjector_name_sortable = interrupted_name_sortable
            AND interjector_deputy_id < interrupted_deputy_id
        ) AS is_a_interjecting
    FROM {{ ref('obt_sejm__statement_interjections') }}
    WHERE deputy_pair_key IS NOT NULL
),

-- each note seen from deputy a and deputy b
sides AS (
    SELECT
        *,
        CASE WHEN is_a_interjecting THEN interjector_deputy_id ELSE interrupted_deputy_id END
            AS a_deputy_id,
        CASE
            WHEN is_a_interjecting THEN interjector_name_sortable
            ELSE interrupted_name_sortable
        END AS a_name_sortable,
        CASE
            WHEN is_a_interjecting THEN interjector_club_id_at_sitting
            ELSE interrupted_club_id_at_sitting
        END AS a_club_id_at_sitting,
        CASE
            WHEN is_a_interjecting THEN interjector_club_name_at_sitting
            ELSE interrupted_club_name_at_sitting
        END AS a_club_name_at_sitting,
        CASE WHEN is_a_interjecting THEN interrupted_deputy_id ELSE interjector_deputy_id END
            AS b_deputy_id,
        CASE
            WHEN is_a_interjecting THEN interrupted_name_sortable
            ELSE interjector_name_sortable
        END AS b_name_sortable,
        CASE
            WHEN is_a_interjecting THEN interrupted_club_id_at_sitting
            ELSE interjector_club_id_at_sitting
        END AS b_club_id_at_sitting,
        CASE
            WHEN is_a_interjecting THEN interrupted_club_name_at_sitting
            ELSE interjector_club_name_at_sitting
        END AS b_club_name_at_sitting
    FROM notes
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (pair of deputies, sitting day)
    {{ dbt_utils.generate_surrogate_key([
        'deputy_pair_key', 'term', 'sitting_number', 'sitting_date'
    ]) }} AS deputy_pair_sitting_day_key,
    deputy_pair_key,
    term,
    sitting_number,
    sitting_date,

    -- sitting day
    any_value(sitting_title) AS sitting_title,
    sitting_year,
    sitting_month,
    sitting_day_of_month,
    sitting_day_of_week,
    sitting_day_name,

    -- the pair
    any_value(deputy_pair_label) AS deputy_pair_label,
    a_deputy_id,
    any_value(a_name_sortable) AS a_name_sortable,
    any_value(a_club_id_at_sitting) AS a_club_id_at_sitting,
    any_value(a_club_name_at_sitting) AS a_club_name_at_sitting,
    b_deputy_id,
    any_value(b_name_sortable) AS b_name_sortable,
    any_value(b_club_id_at_sitting) AS b_club_id_at_sitting,
    any_value(b_club_name_at_sitting) AS b_club_name_at_sitting,
    any_value(is_same_club) AS is_same_club,

    -- what it concerned
    count(DISTINCT statement_number) AS statements_count,
    list_sort(list_distinct(flatten(list(agenda_item_numbers)))) AS agenda_item_numbers,
    list_sort(list_distinct(list(agenda_title))) AS agenda_titles,

    -- measures: verbal notes between the two
    count(*) AS interjections_count,
    count(*) FILTER (WHERE is_a_interjecting) AS a_to_b_count,
    count(*) FILTER (WHERE NOT is_a_interjecting) AS b_to_a_count,
    count(*) FILTER (
        WHERE interrupted_is_statement_speaker AND NOT is_proceedings_record
    ) AS in_speeches_count,
    count(*) FILTER (WHERE interrupted_speaker_type = 'sejm_presidium')
        AS in_presiding_turns_count,
    count(*) FILTER (WHERE is_proceedings_record) AS in_proceedings_record_count,
    sum(interjection_char_count) AS interjection_char_count,
    sum(interjection_tokens_count) AS interjection_tokens_count
FROM sides
GROUP BY
    deputy_pair_key,
    term,
    sitting_number,
    sitting_date,
    sitting_year,
    sitting_month,
    sitting_day_of_month,
    sitting_day_of_week,
    sitting_day_name,
    a_deputy_id,
    b_deputy_id
