-- Plenary statements, one row per statement (int_sejm__statements): when and under which
-- agenda item, who spoke - the deputy described as in obt_sejm__committee_deputy_activity,
-- their club on the sitting day - who presided, and how the statement went: its length, the
-- turns woven in, the heckling and the room's reactions.
--
-- Typical filters:
--   speeches of deputies                  deputy_id IS NOT NULL AND NOT is_proceedings_record
--   speeches actually given               NOT is_unspoken (texts handed in are not timed)
--   the record of the presiding officers  is_proceedings_record (statement 0 of each day:
--                                         no speaker, its counts are 0 / NULL)
WITH statements AS (
    SELECT
        statement_key,
        term,
        sitting_number,
        sitting_date,
        statement_number,
        is_proceedings_record,
        agenda_item_numbers,
        agenda_title,
        speaker_deputy_key,
        speaker_name,
        speaker_function,
        is_rapporteur,
        is_secretary,
        is_unspoken,
        started_at,
        ended_at,
        duration_seconds,
        presiding_deputy_key,
        utterances_count,
        speaker_turns_count,
        presiding_interruptions_count,
        other_interruptions_count,
        speech_char_count,
        speech_tokens_count,
        verbal_interjections_count,
        deputy_interjections_count,
        audience_interjections_count,
        interjecting_deputies_count,
        applause_count,
        bell_count,
        commotion_count,
        laughter_count,
        microphone_off_count
    FROM {{ ref('int_sejm__statements') }}
),

sittings AS (
    SELECT
        term,
        sitting_number,
        title AS sitting_title
    FROM {{ ref('stg_sejm__sittings') }}
    WHERE NOT is_planned
),

-- the latest snapshot of the deputy list (stg_sejm__deputies): attributes as they stand
-- now, not on the sitting date - except the club, taken from club_periods below
deputies AS (
    SELECT
        deputy_key,
        deputy_id,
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

dates AS (
    SELECT
        date,
        year,
        month,
        day,
        day_of_week,
        day_name
    FROM {{ ref('int__dates') }}
)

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
    cp.club_id AS club_id_at_sitting,
    cp.club_name AS club_name_at_sitting,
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
FROM statements AS s
LEFT JOIN sittings AS st
    ON
        s.term = st.term
        AND s.sitting_number = st.sitting_number
LEFT JOIN dates AS d ON s.sitting_date = d.date
LEFT JOIN deputies AS dp ON s.speaker_deputy_key = dp.deputy_key
LEFT JOIN club_periods AS cp
    ON
        s.speaker_deputy_key = cp.deputy_key
        AND s.sitting_date >= cp.valid_from
        AND s.sitting_date < cp.valid_to
LEFT JOIN deputies AS pr ON s.presiding_deputy_key = pr.deputy_key
