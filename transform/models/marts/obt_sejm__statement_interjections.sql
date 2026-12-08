-- Interjections in plenary statements - heckling, reactions of the room, procedural notes -
-- one row per transcriber's note (int_sejm__statement_interjections_enriched), with both
-- sides described: who interjected (verbal notes only) and whose turn it hit, their clubs on
-- the sitting day, the statement, its agenda item and the officer presiding over it.
--
-- deputy_pair_key names the pair of deputies of a verbal note - the interjecting one and the
-- one whose turn it is in - regardless of who heckled whom: A heckling B and B heckling A
-- share it, the direction is in interjector_* / interrupted_*. NULL unless both sides are
-- deputies (presidium members included) and differ.
--
-- Typical filters:
--   heckling between deputies              deputy_pair_key IS NOT NULL
--   heckling of deputies' own speeches     interjection_kind = 'verbal'
--                                          AND interrupted_is_statement_speaker
--                                          AND NOT is_proceedings_record
--   reactions of the room                  interjection_kind = 'reaction'
--                                          (list_contains(event_types, 'applause'), ...)
--   discipline by the presiding officer    list_has_any(event_types,
--                                          ['bell', 'microphone_off', 'gavel']),
--                                          by statement_presiding_deputy_id
WITH interjections AS (
    SELECT
        interjection_key,
        utterance_key,
        statement_key,
        sitting_day_key,
        term,
        sitting_number,
        sitting_date,
        statement_number,
        is_proceedings_record,
        agenda_item_numbers,
        utterance_number,
        interjection_number,
        interjection_kind,
        event_types,
        note_text,
        interjection_text,
        interjector_label,
        interjector_type,
        interjector_name,
        interjector_deputy_key,
        interjector_match_method,
        interjector_government_function,
        interrupted_speaker_type,
        interrupted_speaker_name,
        interrupted_deputy_key,
        interrupted_is_statement_speaker,
        char_offset,
        relative_position
    FROM {{ ref('int_sejm__statement_interjections_enriched') }}
),

utterances AS (
    SELECT
        utterance_key,
        speaker_label,
        government_function,
        is_rapporteur
    FROM {{ ref('int_sejm__statement_utterances_enriched') }}
),

statements AS (
    SELECT
        statement_key,
        agenda_title,
        speaker_name AS statement_speaker_name,
        speaker_function AS statement_speaker_function,
        speaker_deputy_key AS statement_speaker_deputy_key,
        presiding_deputy_key AS statement_presiding_deputy_key,
        started_at AS statement_started_at,
        duration_seconds AS statement_duration_seconds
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

-- the latest snapshot of the deputy list: names and attributes as they stand now; the club
-- on the sitting day comes from club_periods below
deputies AS (
    SELECT
        deputy_key,
        deputy_id,
        first_last_name AS deputy_name,
        last_first_name AS deputy_name_sortable,
        club_id AS current_club_id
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
    -- grain: one transcriber's note - the n-th note of a speaker turn of a statement
    i.interjection_key,
    i.term,
    i.sitting_number,
    i.sitting_date,
    i.statement_number,
    i.utterance_number,
    i.interjection_number,

    -- pair of deputies (verbal notes between two deputies)
    CASE
        WHEN
            i.interjector_deputy_key IS NOT NULL
            AND i.interrupted_deputy_key IS NOT NULL
            AND i.interjector_deputy_key <> i.interrupted_deputy_key
            THEN {{ dbt_utils.generate_surrogate_key([
                'least(i.interjector_deputy_key, i.interrupted_deputy_key)',
                'greatest(i.interjector_deputy_key, i.interrupted_deputy_key)'
            ]) }}
    END AS deputy_pair_key,
    CASE
        WHEN
            i.interjector_deputy_key IS NULL
            OR i.interrupted_deputy_key IS NULL
            OR i.interjector_deputy_key = i.interrupted_deputy_key
            THEN NULL
        WHEN ij.deputy_name_sortable <= ir.deputy_name_sortable
            THEN ij.deputy_name || ' - ' || ir.deputy_name
        ELSE ir.deputy_name || ' - ' || ij.deputy_name
    END AS deputy_pair_label,

    -- sitting day
    st.sitting_title,
    {{ date_columns('d', 'sitting') }},

    -- statement and its agenda item
    i.is_proceedings_record,
    i.agenda_item_numbers,
    s.agenda_title,
    s.statement_speaker_name,
    s.statement_speaker_function,
    sp.deputy_id AS statement_speaker_deputy_id,
    pr.deputy_id AS statement_presiding_deputy_id,
    pr.deputy_name AS statement_presiding_name,
    s.statement_started_at,
    s.statement_duration_seconds,

    -- the note
    i.interjection_kind,
    i.event_types,
    i.note_text,
    i.interjection_text,
    length(i.interjection_text) AS interjection_char_count,
    {{ count_tokens('i.interjection_text') }} AS interjection_tokens_count,
    i.char_offset,
    i.relative_position,

    -- who interjected (verbal notes only)
    i.interjector_label,
    i.interjector_type,
    i.interjector_name,
    i.interjector_government_function,
    i.interjector_match_method,
    ij.deputy_id AS interjector_deputy_id,
    ij.deputy_name_sortable AS interjector_name_sortable,
    ijc.club_id AS interjector_club_id_at_sitting,
    ijc.club_name AS interjector_club_name_at_sitting,
    ij.current_club_id AS interjector_current_club_id,

    -- whose turn it hit
    u.speaker_label AS interrupted_label,
    i.interrupted_speaker_type,
    i.interrupted_speaker_name,
    u.government_function AS interrupted_government_function,
    u.is_rapporteur AS interrupted_is_rapporteur,
    i.interrupted_is_statement_speaker,
    ir.deputy_id AS interrupted_deputy_id,
    ir.deputy_name_sortable AS interrupted_name_sortable,
    irc.club_id AS interrupted_club_id_at_sitting,
    irc.club_name AS interrupted_club_name_at_sitting,
    ir.current_club_id AS interrupted_current_club_id,

    -- both sides
    ijc.club_id = irc.club_id AS is_same_club
FROM interjections AS i
INNER JOIN utterances AS u ON i.utterance_key = u.utterance_key
INNER JOIN statements AS s ON i.statement_key = s.statement_key
LEFT JOIN sittings AS st
    ON
        i.term = st.term
        AND i.sitting_number = st.sitting_number
LEFT JOIN dates AS d ON i.sitting_date = d.date
LEFT JOIN deputies AS sp ON s.statement_speaker_deputy_key = sp.deputy_key
LEFT JOIN deputies AS pr ON s.statement_presiding_deputy_key = pr.deputy_key
LEFT JOIN deputies AS ij ON i.interjector_deputy_key = ij.deputy_key
LEFT JOIN club_periods AS ijc
    ON
        i.interjector_deputy_key = ijc.deputy_key
        AND i.sitting_date >= ijc.valid_from
        AND i.sitting_date < ijc.valid_to
LEFT JOIN deputies AS ir ON i.interrupted_deputy_key = ir.deputy_key
LEFT JOIN club_periods AS irc
    ON
        i.interrupted_deputy_key = irc.deputy_key
        AND i.sitting_date >= irc.valid_from
        AND i.sitting_date < irc.valid_to
