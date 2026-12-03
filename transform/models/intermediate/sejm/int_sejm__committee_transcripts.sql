-- One row per committee meeting with a published record (transcript_key). A joint sitting of
-- several committees is one meeting; committee_codes lists all its committees, taken from
-- int_sejm__committee_meeting_committees (joint_with), not only those the API published the
-- record under. Grouping by sitting_date (not any_value) keeps a record held on two dates
-- as two rows, which the unique test on transcript_key then catches.
WITH transcripts AS (
    SELECT
        committee_sitting_key,
        transcript_key,
        utterances_count
    FROM {{ ref('stg_sejm__committee_sitting_transcripts') }}
),

sittings AS (
    SELECT
        committee_sitting_key,
        term,
        sitting_date,
        started_at,
        ended_at
    FROM {{ ref('stg_sejm__committee_sittings') }}
),

meeting_committees AS (
    SELECT
        transcript_key,
        list(committee_code ORDER BY committee_code) AS committee_codes,
        count(*) AS meeting_committees_count
    FROM {{ ref('int_sejm__committee_meeting_committees') }}
    GROUP BY transcript_key
),

records AS (
    SELECT
        t.transcript_key,
        s.term,
        s.sitting_date,
        min(s.started_at) AS started_at,
        max(s.ended_at) AS ended_at,
        count(*) AS committee_sittings_count,
        any_value(t.utterances_count) AS utterances_count
    FROM transcripts AS t
    INNER JOIN sittings AS s ON t.committee_sitting_key = s.committee_sitting_key
    GROUP BY t.transcript_key, s.term, s.sitting_date
)

SELECT
    r.transcript_key,
    r.term,
    r.sitting_date,
    r.started_at,
    r.ended_at,
    mc.committee_codes,
    mc.meeting_committees_count,
    r.committee_sittings_count,
    r.utterances_count,
    mc.meeting_committees_count > 1 AS is_joint
FROM records AS r
INNER JOIN meeting_committees AS mc ON r.transcript_key = mc.transcript_key
