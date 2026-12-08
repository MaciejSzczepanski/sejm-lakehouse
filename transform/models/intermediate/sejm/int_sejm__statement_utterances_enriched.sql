-- Speaker turns of plenary statements with the statement's context and the speaker resolved
-- to a deputy, one row per turn.
--
-- deputy_key:
--   * the statement speaker's own turns - from the API's member_id (the deputy id, also of
--     members of the government who are deputies): deputy_match_method = 'member_id';
--   * any other turn of a deputy or the Sejm presidium - by name
--     (int_sejm__statement_speaker_deputies); the bare "Marszałek" gets the name of the
--     Marshal of that day (int_sejm__sitting_day_presiding_officers) first; none on a day
--     with no Marshal presiding or with two (a change of Marshal).
-- Members of the government who aren't the statement's speaker stay without one: their label
-- carries the title only. speaker_name likewise: the statement speaker's own turns take the
-- API's name when the label has none (members of the government).
-- A table: tests and downstream models would otherwise recompute the text-heavy views below.
{{ config(materialized='table') }}

WITH utterances AS (
    SELECT
        *,
        {{ count_tokens('utterance_text') }} AS utterance_tokens_count,
        {{ count_tokens('speech_text') }} AS speech_tokens_count
    FROM {{ ref('stg_sejm__statement_utterances') }}
),

statements AS (
    SELECT
        s.statement_key,
        s.sitting_day_key,
        s.member_id,
        s.speaker_name AS api_speaker_name,
        t.agenda_item_numbers,
        t.agenda_title
    FROM {{ ref('stg_sejm__statements') }} AS s
    INNER JOIN {{ ref('stg_sejm__statement_transcripts') }} AS t
        ON s.statement_key = t.statement_key
),

marshals AS (
    SELECT
        sitting_day_key,
        any_value(presiding_name) AS marshal_name
    FROM {{ ref('int_sejm__sitting_day_presiding_officers') }}
    WHERE presiding_role = 'marshal'
    GROUP BY sitting_day_key
    HAVING count(*) = 1
),

deputies AS (
    SELECT
        term,
        deputy_id,
        deputy_key
    FROM {{ ref('stg_sejm__deputies') }}
),

speakers AS (
    SELECT
        term,
        name_label,
        deputy_key,
        match_method
    FROM {{ ref('int_sejm__statement_speaker_deputies') }}
),

interjections AS (
    SELECT
        utterance_key,
        count(*) FILTER (WHERE interjection_kind = 'verbal') AS verbal_interjections_count,
        count(*) FILTER (WHERE interjection_kind = 'reaction') AS reactions_count,
        count(*) FILTER (WHERE interjection_kind = 'procedural') AS procedural_notes_count
    FROM {{ ref('stg_sejm__statement_interjections') }}
    GROUP BY utterance_key
),

named AS (
    SELECT
        u.*,
        s.sitting_day_key,
        s.member_id AS statement_member_id,
        s.api_speaker_name,
        s.agenda_item_numbers,
        s.agenda_title,
        CASE
            WHEN u.speaker_type = 'sejm_presidium' AND u.speaker_name IS NULL
                THEN m.marshal_name
            ELSE u.speaker_name
        END AS resolved_speaker_name
    FROM utterances AS u
    INNER JOIN statements AS s ON u.statement_key = s.statement_key
    LEFT JOIN marshals AS m ON s.sitting_day_key = m.sitting_day_key
)

SELECT
    n.utterance_key,
    n.statement_key,
    n.sitting_day_key,
    n.term,
    n.sitting_number,
    n.sitting_date,
    n.statement_number,
    n.is_proceedings_record,
    n.agenda_item_numbers,
    n.agenda_title,
    n.utterance_number,
    n.is_statement_speaker,
    n.speaker_label,
    n.speaker_type,
    n.is_rapporteur,
    n.is_secretary,
    n.is_unspoken,
    n.government_function,
    n.utterance_text,
    n.speech_text,
    n.char_count,
    n.utterance_tokens_count,
    n.speech_char_count,
    n.speech_tokens_count,
    n.interjections_count,
    n.linked_statement_numbers,
    CASE
        WHEN n.is_statement_speaker
            THEN coalesce(n.resolved_speaker_name, n.api_speaker_name)
        ELSE n.resolved_speaker_name
    END AS speaker_name,
    coalesce(own.deputy_key, sp.deputy_key) AS deputy_key,
    CASE
        WHEN own.deputy_key IS NOT NULL THEN 'member_id'
        ELSE sp.match_method
    END AS deputy_match_method,
    coalesce(i.verbal_interjections_count, 0) AS verbal_interjections_count,
    coalesce(i.reactions_count, 0) AS reactions_count,
    coalesce(i.procedural_notes_count, 0) AS procedural_notes_count
FROM named AS n
LEFT JOIN deputies AS own
    ON
        n.is_statement_speaker
        AND n.term = own.term
        AND n.statement_member_id = own.deputy_id
LEFT JOIN speakers AS sp
    ON
        n.term = sp.term
        AND n.resolved_speaker_name = sp.name_label
        AND n.speaker_type IN ('deputy', 'sejm_presidium')
LEFT JOIN interjections AS i ON n.utterance_key = i.utterance_key
