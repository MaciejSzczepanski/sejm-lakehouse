-- Speaker turns of committee records with the deputy resolved and the meeting date, one row
-- per turn. deputy_key is set for turns of deputies and Sejm presidium members whose name
-- resolves (int_sejm__committee_speaker_deputies); members of the government speak under
-- their government title only and stay without one.
WITH utterances AS (
    SELECT
        utterance_key,
        transcript_key,
        term,
        utterance_number,
        speaker_label,
        speaker_type,
        is_presiding,
        deputy_name,
        club_label,
        outside_committee,
        government_function,
        utterance_text,
        char_count,
        -- words: runs of letters and digits, Polish letters included (\p{L})
        coalesce(len(regexp_extract_all(utterance_text, '[\p{L}\p{N}]+')), 0)
            AS utterance_tokens_count
    FROM {{ ref('stg_sejm__committee_utterances') }}
),

speakers AS (
    SELECT
        term,
        name_label,
        deputy_key,
        match_method
    FROM {{ ref('int_sejm__committee_speaker_deputies') }}
),

meetings AS (
    SELECT
        transcript_key,
        meeting_date
    FROM {{ ref('int_sejm__committee_meetings') }}
)

SELECT
    u.utterance_key,
    u.transcript_key,
    u.term,
    m.meeting_date,
    u.utterance_number,
    u.speaker_label,
    u.speaker_type,
    u.is_presiding,
    u.deputy_name,
    s.deputy_key,
    s.match_method AS deputy_match_method,
    u.club_label,
    u.outside_committee AS labelled_outside_committee,
    u.government_function,
    u.utterance_text,
    u.char_count,
    u.utterance_tokens_count
FROM utterances AS u
LEFT JOIN speakers AS s
    ON
        u.term = s.term
        AND u.deputy_name = s.name_label
        AND u.speaker_type IN ('deputy', 'sejm_presidium')
LEFT JOIN meetings AS m ON u.transcript_key = m.transcript_key
