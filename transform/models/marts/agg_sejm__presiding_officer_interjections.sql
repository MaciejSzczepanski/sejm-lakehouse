-- Heckling of the presiding officer, one row per interjecting deputy, officer and sitting day:
-- the verbal notes of obt_sejm__statement_interjections in turns of the Marshal or a
-- vice-marshal presiding, summed up. The counterpart of agg_sejm__deputy_pair_interjections,
-- which has the rest of the heckling between deputies: every note with a deputy_pair_key is in
-- exactly one of the two. Sums further to a deputy over all officers, a sitting, the term.
--
-- A note is in the officer's turn, not always aimed at them: some answer a question or are
-- thrown at other deputies. The counts say nothing of how long each officer presided.
-- No agenda items here: most of these notes are in statement 0, which has none.
WITH notes AS (
    SELECT
        term,
        sitting_number,
        sitting_date,
        sitting_title,
        sitting_year,
        sitting_month,
        sitting_day_of_month,
        sitting_day_of_week,
        sitting_day_name,
        interjector_deputy_id,
        interjector_club_id_at_sitting,
        interjector_club_name_at_sitting,
        interrupted_deputy_id AS presiding_deputy_id,
        interrupted_club_id_at_sitting AS presiding_club_id_at_sitting,
        interrupted_club_name_at_sitting AS presiding_club_name_at_sitting,
        is_same_club,
        interjection_char_count,
        interjection_tokens_count
    FROM {{ ref('obt_sejm__statement_interjections') }}
    WHERE deputy_pair_key IS NOT NULL AND is_in_presiding_turn
),

deputies AS (
    SELECT
        term,
        deputy_id,
        deputy_name,
        deputy_name_sortable
    FROM {{ ref('dim_sejm__deputies') }}
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (interjecting deputy, presiding officer, sitting day)
    {{ dbt_utils.generate_surrogate_key([
        'n.interjector_deputy_id', 'n.presiding_deputy_id',
        'n.term', 'n.sitting_number', 'n.sitting_date'
    ]) }} AS interjector_presiding_day_key,
    n.term,
    n.sitting_number,
    n.sitting_date,

    -- sitting day
    any_value(n.sitting_title) AS sitting_title,
    n.sitting_year,
    n.sitting_month,
    n.sitting_day_of_month,
    n.sitting_day_of_week,
    n.sitting_day_name,

    -- who interjected
    n.interjector_deputy_id,
    any_value(ij.deputy_name) AS interjector_name,
    any_value(ij.deputy_name_sortable) AS interjector_name_sortable,
    any_value(n.interjector_club_id_at_sitting) AS interjector_club_id_at_sitting,
    any_value(n.interjector_club_name_at_sitting) AS interjector_club_name_at_sitting,

    -- who presided
    n.presiding_deputy_id,
    any_value(pr.deputy_name) AS presiding_name,
    any_value(pr.deputy_name_sortable) AS presiding_name_sortable,
    any_value(n.presiding_club_id_at_sitting) AS presiding_club_id_at_sitting,
    any_value(n.presiding_club_name_at_sitting) AS presiding_club_name_at_sitting,

    -- both sides
    any_value(n.is_same_club) AS is_same_club,

    -- measures: verbal notes of the deputy in turns of the officer
    count(*) AS interjections_count,
    sum(n.interjection_char_count) AS interjection_char_count,
    sum(n.interjection_tokens_count) AS interjection_tokens_count
FROM notes AS n
LEFT JOIN deputies AS ij ON n.term = ij.term AND n.interjector_deputy_id = ij.deputy_id
LEFT JOIN deputies AS pr ON n.term = pr.term AND n.presiding_deputy_id = pr.deputy_id
GROUP BY
    n.term,
    n.sitting_number,
    n.sitting_date,
    n.sitting_year,
    n.sitting_month,
    n.sitting_day_of_month,
    n.sitting_day_of_week,
    n.sitting_day_name,
    n.interjector_deputy_id,
    n.presiding_deputy_id
