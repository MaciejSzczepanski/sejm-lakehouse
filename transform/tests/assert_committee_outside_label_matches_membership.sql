-- At meetings of a single committee, the record's "spoza składu" label should agree with
-- membership on the meeting date (int_sejm__committee_memberships). A few disagreements are
-- expected (membership changed around the date, a misresolved name); more than 1% of the
-- speaking deputies points at broken membership data or name resolution.
-- Joint meetings are left out: there the label is known to disagree with membership. So is the
-- Sejm presidium: it is labelled by its function, never as "spoza składu".
WITH speakers AS (
    SELECT
        f.labelled_outside_committee,
        f.is_committee_member
    FROM {{ ref('fct_sejm__committee_meeting_deputies') }} AS f
    WHERE
        f.has_spoken
        AND f.meeting_committees_count = 1
        AND NOT EXISTS (
            SELECT 1
            FROM {{ ref('int_sejm__committee_utterances_enriched') }} AS u
            WHERE
                u.transcript_key = f.transcript_key
                AND u.deputy_key = f.deputy_key
                AND u.speaker_type = 'sejm_presidium'
        )
),

rate AS (
    SELECT
        count(*) AS speakers_count,
        count(*) FILTER (
            WHERE labelled_outside_committee = is_committee_member
        ) AS mismatches_count
    FROM speakers
)

SELECT
    speakers_count,
    mismatches_count,
    mismatches_count / speakers_count AS mismatch_rate
FROM rate
WHERE mismatches_count > 0.01 * speakers_count
