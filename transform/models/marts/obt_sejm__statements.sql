-- Plenary statements, one row per statement (fct_sejm__statements): when and under which
-- agenda item, who spoke - the deputy described as in obt_sejm__committee_deputy_activity,
-- their club on the sitting day - who presided, and how the statement went: its length, the
-- turns woven in, the heckling and the room's reactions.
--
-- Typical filters:
--   speeches of deputies                  deputy_id IS NOT NULL AND NOT is_proceedings_record
--   speeches actually given               NOT is_unspoken (texts handed in are not timed)
--   the record of the presiding officers  is_proceedings_record (statement 0 of each day:
--                                         no speaker, its counts are 0 / NULL)
--
-- Deputy attributes are as they stand now (dim_sejm__deputies, the latest snapshot), except
-- the *_at_sitting ones: the club is the fact's, of the sitting day.

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: one statement - the n-th of a sitting day
    s.statement_key,
    s.term,
    s.sitting_number,
    s.sitting_date,
    s.statement_number,

    -- sitting day
    st.sitting_title,
    {{ date_columns('d', 'sitting') }},

    -- the statement and its agenda item
    s.is_proceedings_record,
    s.is_unspoken,
    s.agenda_item_numbers,
    s.agenda_title,
    s.started_at,
    s.ended_at,
    s.duration_seconds,

    -- speaker, as the API gives them
    s.speaker_name,
    s.speaker_function,
    s.is_rapporteur,
    s.is_secretary,

    -- speaker, a deputy: identity
    dp.deputy_id,
    dp.deputy_name,
    dp.deputy_name_sortable,
    dp.first_name,
    dp.second_name,
    dp.last_name,

    -- deputy: on the sitting date
    cl.club_id AS club_id_at_sitting,
    cl.club_name AS club_name_at_sitting,
    extract(YEAR FROM age(s.sitting_date, dp.birth_date)) AS age_at_sitting,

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

    -- the presiding officer who gave the floor
    pr.deputy_id AS presiding_deputy_id,
    pr.deputy_name AS presiding_name,

    -- measures: the speech
    s.utterances_count,
    s.speaker_turns_count,
    s.speech_char_count,
    s.speech_tokens_count,

    -- measures: turns woven in, heckling and reactions in the speaker's turns
    s.presiding_interruptions_count,
    s.other_interruptions_count,
    s.verbal_interjections_count,
    s.deputy_interjections_count,
    s.audience_interjections_count,
    s.interjecting_deputies_count,
    s.applause_count,
    s.bell_count,
    s.commotion_count,
    s.laughter_count,
    s.microphone_off_count
FROM {{ ref('fct_sejm__statements') }} AS s
LEFT JOIN {{ ref('dim_sejm__sittings') }} AS st ON s.sitting_key = st.sitting_key
LEFT JOIN {{ ref('dim__dates') }} AS d ON s.sitting_date = d.date
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS dp ON s.speaker_deputy_key = dp.deputy_key
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS cl ON s.speaker_club_key = cl.club_key
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS pr ON s.presiding_deputy_key = pr.deputy_key
