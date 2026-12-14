-- Plenary statements with their speaker, the interruptions and the room's reactions, one row
-- per statement.
--
-- A statement is its speaker's turns, interrupted by turns of others woven in - mostly the
-- presiding officer cutting in, calling for order or to finish. Counts:
--   * presiding_interruptions_count - woven-in turns of the Sejm presidium (the Marshal or a
--     vice-marshal presiding); other_interruptions_count - woven-in turns of anyone else;
--   * verbal / reaction counts - transcriber's notes in the statement speaker's own turns
--     (heckling of the speaker, the room's reactions to them), by kind and tag.
-- presiding_deputy_key is the presiding officer who gave the floor: the presidium member whose
-- turn in statement 0 precedes the statement's link there; failing that (no link), the one
-- with the most woven-in turns. For statement 0 (is_proceedings_record) there is no statement
-- speaker: its counts are left at 0 / NULL.
-- speaker_club_key is the speaker's club on the sitting day (int_sejm__deputy_club_periods).

WITH statements AS (
    SELECT
        s.statement_key,
        s.sitting_day_key,
        s.term,
        s.sitting_number,
        s.sitting_date,
        s.statement_number,
        s.is_proceedings_record,
        s.member_id,
        s.speaker_name,
        s.speaker_function,
        s.is_rapporteur,
        s.is_secretary,
        s.is_unspoken,
        s.started_at,
        s.ended_at,
        t.agenda_item_numbers,
        t.agenda_title,
        t.utterances_count
    FROM {{ ref('stg_sejm__statements') }} AS s
    INNER JOIN {{ ref('stg_sejm__statement_transcripts') }} AS t
        ON s.statement_key = t.statement_key
),

deputies AS (
    SELECT
        term,
        deputy_id,
        deputy_key
    FROM {{ ref('dim_sejm__deputies') }}
),

-- club membership periods, half-open [valid_from, valid_to)
club_periods AS (
    SELECT
        deputy_key,
        club_key,
        valid_from,
        valid_to
    FROM {{ ref('int_sejm__deputy_club_periods') }}
),

-- who gave the floor: the turn of statement 0 followed by the statement's link
floor_givers AS (
    SELECT
        sitting_day_key,
        deputy_key,
        unnest(linked_statement_numbers) AS statement_number
    FROM {{ ref('int_sejm__statement_utterances_enriched') }}
    WHERE is_proceedings_record AND speaker_type = 'sejm_presidium'
),

turns AS (
    SELECT
        statement_key,
        count(*) FILTER (WHERE is_statement_speaker) AS speaker_turns_count,
        count(*) FILTER (
            WHERE NOT is_statement_speaker AND speaker_type = 'sejm_presidium'
        ) AS presiding_interruptions_count,
        count(*) FILTER (
            WHERE NOT is_statement_speaker AND speaker_type <> 'sejm_presidium'
        ) AS other_interruptions_count,
        coalesce(sum(speech_char_count) FILTER (WHERE is_statement_speaker), 0)
            AS speech_char_count,
        coalesce(sum(speech_tokens_count) FILTER (WHERE is_statement_speaker), 0)
            AS speech_tokens_count,
        arg_max(deputy_key, presiding_turns) FILTER (
            WHERE NOT is_statement_speaker AND speaker_type = 'sejm_presidium'
        ) AS presiding_deputy_key
    FROM (
        SELECT
            *,
            count(*) OVER (PARTITION BY statement_key, speaker_type, deputy_key)
                AS presiding_turns
        FROM {{ ref('int_sejm__statement_utterances_enriched') }}
        WHERE NOT is_proceedings_record
    )
    GROUP BY statement_key
),

notes AS (
    SELECT
        statement_key,
        count(*) FILTER (WHERE interjection_kind = 'verbal') AS verbal_interjections_count,
        count(*) FILTER (
            WHERE interjection_kind = 'verbal' AND interjector_type = 'deputy'
        ) AS deputy_interjections_count,
        count(*) FILTER (
            WHERE interjection_kind = 'verbal' AND interjector_type = 'audience'
        ) AS audience_interjections_count,
        count(DISTINCT interjector_deputy_key) AS interjecting_deputies_count,
        count(*) FILTER (WHERE list_contains(event_types, 'applause')) AS applause_count,
        count(*) FILTER (WHERE list_contains(event_types, 'bell')) AS bell_count,
        count(*) FILTER (
            WHERE list_has_any(event_types, ['noise', 'commotion'])
        ) AS commotion_count,
        count(*) FILTER (WHERE list_contains(event_types, 'laughter')) AS laughter_count,
        count(*) FILTER (WHERE list_contains(event_types, 'microphone_off'))
            AS microphone_off_count
    FROM {{ ref('fct_sejm__statement_interjections') }}
    WHERE interrupted_is_statement_speaker
    GROUP BY statement_key
)

SELECT
    s.statement_key,
    s.sitting_day_key,
    {{ dbt_utils.generate_surrogate_key(['s.term', 's.sitting_number']) }} AS sitting_key,
    s.term,
    s.sitting_number,
    s.sitting_date,
    s.statement_number,
    s.is_proceedings_record,
    s.agenda_item_numbers,
    s.agenda_title,
    d.deputy_key AS speaker_deputy_key,
    cp.club_key AS speaker_club_key,
    s.member_id AS speaker_member_id,
    s.speaker_name,
    s.speaker_function,
    s.is_rapporteur,
    s.is_secretary,
    s.is_unspoken,
    s.started_at,
    s.ended_at,
    s.utterances_count,
    coalesce(f.deputy_key, t.presiding_deputy_key) AS presiding_deputy_key,
    date_diff('second', s.started_at, s.ended_at) AS duration_seconds,
    coalesce(t.speaker_turns_count, 0) AS speaker_turns_count,
    coalesce(t.presiding_interruptions_count, 0) AS presiding_interruptions_count,
    coalesce(t.other_interruptions_count, 0) AS other_interruptions_count,
    coalesce(t.speech_char_count, 0) AS speech_char_count,
    coalesce(t.speech_tokens_count, 0) AS speech_tokens_count,
    coalesce(n.verbal_interjections_count, 0) AS verbal_interjections_count,
    coalesce(n.deputy_interjections_count, 0) AS deputy_interjections_count,
    coalesce(n.audience_interjections_count, 0) AS audience_interjections_count,
    coalesce(n.interjecting_deputies_count, 0) AS interjecting_deputies_count,
    coalesce(n.applause_count, 0) AS applause_count,
    coalesce(n.bell_count, 0) AS bell_count,
    coalesce(n.commotion_count, 0) AS commotion_count,
    coalesce(n.laughter_count, 0) AS laughter_count,
    coalesce(n.microphone_off_count, 0) AS microphone_off_count
FROM statements AS s
LEFT JOIN deputies AS d
    ON
        s.term = d.term
        AND s.member_id = d.deputy_id
LEFT JOIN club_periods AS cp
    ON
        d.deputy_key = cp.deputy_key
        AND s.sitting_date >= cp.valid_from
        AND s.sitting_date < cp.valid_to
LEFT JOIN floor_givers AS f
    ON
        s.sitting_day_key = f.sitting_day_key
        AND s.statement_number = f.statement_number
LEFT JOIN turns AS t ON s.statement_key = t.statement_key
LEFT JOIN notes AS n ON s.statement_key = n.statement_key
