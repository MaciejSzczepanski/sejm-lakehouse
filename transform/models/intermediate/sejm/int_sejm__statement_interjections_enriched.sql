-- Transcriber's notes of plenary statements with who interjected and whom it hit, one row per
-- note: the fact table of heckling, reactions of the room and procedural notes.
--
-- The interjecting deputy (or presidium member) is resolved by name
-- (int_sejm__statement_speaker_deputies); the interrupted speaker is the one of the turn the
-- note is in (int_sejm__statement_utterances_enriched) - for a reaction, the speaker the room
-- reacted to. relative_position places the note within that turn (0 start, 1 end).
-- A table: tests and downstream models would otherwise recompute the text-heavy views below.
{{ config(materialized='table') }}

WITH interjections AS (
    SELECT *
    FROM {{ ref('stg_sejm__statement_interjections') }}
),

utterances AS (
    SELECT
        utterance_key,
        sitting_day_key,
        agenda_item_numbers,
        is_statement_speaker,
        speaker_type,
        speaker_name,
        deputy_key,
        char_count
    FROM {{ ref('int_sejm__statement_utterances_enriched') }}
),

speakers AS (
    SELECT
        term,
        name_label,
        deputy_key,
        match_method
    FROM {{ ref('int_sejm__statement_speaker_deputies') }}
)

SELECT
    i.interjection_key,
    i.utterance_key,
    i.statement_key,
    u.sitting_day_key,
    i.term,
    i.sitting_number,
    i.sitting_date,
    i.statement_number,
    i.is_proceedings_record,
    u.agenda_item_numbers,
    i.utterance_number,
    i.interjection_number,
    i.interjection_kind,
    i.event_types,
    i.note_text,
    i.interjection_text,
    i.speaker_label AS interjector_label,
    i.speaker_type AS interjector_type,
    i.speaker_name AS interjector_name,
    sp.deputy_key AS interjector_deputy_key,
    sp.match_method AS interjector_match_method,
    i.government_function AS interjector_government_function,
    u.speaker_type AS interrupted_speaker_type,
    u.speaker_name AS interrupted_speaker_name,
    u.deputy_key AS interrupted_deputy_key,
    u.is_statement_speaker AS interrupted_is_statement_speaker,
    i.char_offset,
    round(i.char_offset / nullif(u.char_count, 0), 4) AS relative_position
FROM interjections AS i
INNER JOIN utterances AS u ON i.utterance_key = u.utterance_key
LEFT JOIN speakers AS sp
    ON
        i.term = sp.term
        AND i.speaker_name = sp.name_label
        AND i.speaker_type IN ('deputy', 'sejm_presidium')
