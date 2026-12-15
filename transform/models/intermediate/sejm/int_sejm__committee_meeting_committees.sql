-- The committees that held each committee meeting with a published record, one row per
-- (record, committee). A meeting is the physical event, identified by its record
-- (transcript_key).
--
-- A joint meeting has one record, which the API returns identically under each of its
-- committees, so the committees sharing a transcript_key are the meeting's committees once
-- every one of their sittings is fetched. Until then (a sitting not fetched yet, or its record
-- not published yet) a committee can be missing from that group, so the committees come from
-- joint_with of the sittings carrying the record, plus the committees of those sittings.
--
-- A joint_with entry with num 0 is not a joint sitting: the API puts it on sittings that only
-- consider another committee's input (FPB considering the committees' opinions on the budget,
-- a committee giving its opinion to FPB, KOP giving its opinion on the committees' proposals
-- for the NIK audit plan). That committee has no sitting of its own there and the record
-- names only the host, so such entries are left out.
WITH transcripts AS (
    SELECT
        committee_sitting_key,
        transcript_key
    FROM {{ ref('stg_sejm__committee_sitting_transcripts') }}
),

sittings AS (
    SELECT
        committee_sitting_key,
        term,
        committee_code,
        sitting_number,
        joint_with
    FROM {{ ref('stg_sejm__committee_sittings') }}
),

record_sittings AS (
    SELECT
        t.transcript_key,
        s.term,
        s.committee_code,
        s.sitting_number,
        s.joint_with
    FROM transcripts AS t
    INNER JOIN sittings AS s ON t.committee_sitting_key = s.committee_sitting_key
),

own AS (
    SELECT
        transcript_key,
        term,
        committee_code,
        sitting_number
    FROM record_sittings
),

joint AS (
    SELECT
        r.transcript_key,
        r.term,
        j.partner.code AS committee_code,
        j.partner.num AS sitting_number
    FROM record_sittings AS r,
        unnest(from_json(r.joint_with, '[{"code": "VARCHAR", "num": "BIGINT"}]')) AS j (partner)
    WHERE j.partner.num <> 0
),

meeting_committees AS (
    SELECT
        transcript_key,
        term,
        committee_code,
        -- the committee's own row and the partners' joint_with should name the same sitting;
        -- if they disagree the number is NULL, which fails the not_null tests on
        -- committee_sitting_number and committee_sitting_key
        CASE
            WHEN min(sitting_number) = max(sitting_number) THEN min(sitting_number)
        END AS sitting_number
    FROM (
        SELECT * FROM own
        UNION ALL
        SELECT * FROM joint
    ) AS u
    GROUP BY transcript_key, term, committee_code
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['mc.transcript_key', 'mc.committee_code']) }}
        AS meeting_committee_key,
    mc.transcript_key,
    mc.term,
    mc.committee_code,
    mc.sitting_number AS committee_sitting_number,
    s.committee_sitting_key,
    count(*) OVER (PARTITION BY mc.transcript_key) AS meeting_committees_count
FROM meeting_committees AS mc
LEFT JOIN sittings AS s
    ON
        mc.term = s.term
        AND mc.committee_code = s.committee_code
        AND mc.sitting_number = s.sitting_number
