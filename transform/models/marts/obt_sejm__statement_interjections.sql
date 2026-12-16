-- Interjections in plenary statements - heckling, reactions of the room, procedural notes -
-- one row per transcriber's note (fct_sejm__statement_interjections), with both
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
--                                          AND NOT is_in_presiding_turn
--   heckling of the presiding officer      deputy_pair_key IS NOT NULL
--                                          AND is_in_presiding_turn
--   heckling of deputies' own speeches     interjection_kind = 'verbal'
--                                          AND interrupted_is_statement_speaker
--                                          AND NOT is_proceedings_record
--   reactions of the room                  interjection_kind = 'reaction'
--                                          (list_contains(event_types, 'applause'), ...)
--   discipline by the presiding officer    list_has_any(event_types,
--                                          ['bell', 'microphone_off', 'gavel']),
--                                          by statement_presiding_deputy_id
--
-- Deputy names are as they stand now (dim_sejm__deputies); the clubs are the fact's, of the
-- sitting day. The statement's own columns come from its fact, fct_sejm__statements.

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
    s.speaker_name AS statement_speaker_name,
    s.speaker_function AS statement_speaker_function,
    sp.deputy_id AS statement_speaker_deputy_id,
    pr.deputy_id AS statement_presiding_deputy_id,
    pr.deputy_name AS statement_presiding_name,
    s.started_at AS statement_started_at,
    s.duration_seconds AS statement_duration_seconds,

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
    i.interrupted_label,
    i.interrupted_speaker_type,
    i.interrupted_speaker_name,
    i.interrupted_government_function,
    i.interrupted_is_rapporteur,
    i.interrupted_is_statement_speaker,
    -- a marshal giving a speech of their own is not presiding
    i.interrupted_speaker_type = 'sejm_presidium'
    AND NOT i.interrupted_is_statement_speaker AS is_in_presiding_turn,
    ir.deputy_id AS interrupted_deputy_id,
    ir.deputy_name_sortable AS interrupted_name_sortable,
    irc.club_id AS interrupted_club_id_at_sitting,
    irc.club_name AS interrupted_club_name_at_sitting,
    ir.current_club_id AS interrupted_current_club_id,

    -- both sides
    ijc.club_id = irc.club_id AS is_same_club
FROM {{ ref('fct_sejm__statement_interjections') }} AS i
INNER JOIN {{ ref('fct_sejm__statements') }} AS s ON i.statement_key = s.statement_key
LEFT JOIN {{ ref('dim_sejm__sittings') }} AS st ON i.sitting_key = st.sitting_key
LEFT JOIN {{ ref('dim__dates') }} AS d ON i.sitting_date = d.date
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS sp ON s.speaker_deputy_key = sp.deputy_key
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS pr ON s.presiding_deputy_key = pr.deputy_key
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS ij ON i.interjector_deputy_key = ij.deputy_key
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS ijc ON i.interjector_club_key = ijc.club_key
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS ir ON i.interrupted_deputy_key = ir.deputy_key
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS irc ON i.interrupted_club_key = irc.club_key
