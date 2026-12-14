-- At meetings of a single committee, the record's "spoza składu" label should agree with
-- membership on the meeting date (int_sejm__committee_memberships). A few disagreements are
-- expected (membership changed around the date, a misresolved name); more than 1% of the
-- speaking deputies points at broken membership data or name resolution.
-- Joint meetings are left out: there the label is known to disagree with membership.
WITH speakers AS (
    SELECT
        labelled_outside_committee,
        is_committee_member
    FROM {{ ref('fct_sejm__committee_meeting_deputies') }}
    WHERE
        has_spoken
        AND meeting_committees_count = 1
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
