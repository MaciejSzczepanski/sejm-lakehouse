-- Committee sittings with a published record, one row per (meeting, committee of the meeting):
-- a joint meeting of several committees is one sitting of each of them. Only meetings with a
-- published record are here.
--
-- Two kinds of measures:
--   committee's own (members_*, outside_*)   per committee, from membership on the meeting
--                                            date - sum them freely across committees
--   whole meeting (utterances_*, chars,      the same on every committee row of a joint
--   tokens, duration)                        meeting: sum across committees only with
--                                            is_meeting_row (one row per meeting) in mind,
--                                            or filter NOT is_joint
WITH meeting_committees AS (
    SELECT
        meeting_committee_key,
        transcript_key,
        term,
        committee_code,
        committee_sitting_number,
        meeting_committees_count
    FROM {{ ref('int_sejm__committee_meeting_committees') }}
),

meetings AS (
    SELECT
        transcript_key,
        meeting_date,
        started_at,
        ended_at,
        committee_codes AS meeting_committee_codes,
        is_joint,
        -- an end equal to the start means the API has no end time
        CASE WHEN ended_at > started_at THEN ended_at - started_at END AS meeting_duration
    FROM {{ ref('int_sejm__committee_meetings') }}
),

committees AS (
    SELECT
        term,
        committee_code,
        committee_name,
        committee_type,
        appointment_date AS committee_appointment_date,
        parent_committee_code,
        is_subcommittee
    FROM {{ ref('int_sejm__committees') }}
),

-- the committee's own deputies at the meeting: members by membership on the meeting date,
-- guests from outside all of the meeting's committees
committee_deputies AS (
    SELECT
        transcript_key,
        committee_code,
        count(*) FILTER (WHERE is_committee_member) AS members_count,
        count(*) FILTER (WHERE is_committee_member AND has_spoken) AS members_spoken_count,
        sum(utterances_count) FILTER (WHERE is_committee_member) AS members_utterances_count,
        count(*) FILTER (
            WHERE participation_type = 'outside' AND has_spoken
        ) AS outside_speakers_count,
        sum(utterances_count) FILTER (
            WHERE participation_type = 'outside'
        ) AS outside_utterances_count
    FROM {{ ref('int_sejm__committee_meeting_deputies') }}
    GROUP BY transcript_key, committee_code
),

-- the whole meeting's speaker turns; deputies include members of the Sejm presidium, as in
-- int_sejm__committee_meeting_deputies
utterances AS (
    SELECT
        transcript_key,
        count(*) AS utterances_count,
        count(*) FILTER (WHERE is_presiding) AS presiding_utterances_count,
        count(*) FILTER (
            WHERE speaker_type IN ('deputy', 'sejm_presidium') AND NOT is_presiding
        ) AS deputy_utterances_count,
        count(*) FILTER (WHERE speaker_type = 'government') AS government_utterances_count,
        count(*) FILTER (WHERE speaker_type = 'legislator') AS legislator_utterances_count,
        count(*) FILTER (
            WHERE coalesce(speaker_type, '') NOT IN (
                'deputy', 'sejm_presidium', 'government', 'legislator'
            )
        ) AS other_utterances_count,
        count(DISTINCT deputy_key) AS deputy_speakers_count,
        sum(char_count) AS chars_count,
        sum(utterance_tokens_count) AS tokens_count,
        median(utterance_tokens_count) FILTER (WHERE NOT is_presiding)
            AS utterance_tokens_median
    FROM {{ ref('int_sejm__committee_utterances_enriched') }}
    GROUP BY transcript_key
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

SELECT  -- noqa: ST06
    -- grain: (meeting, committee) = one committee sitting
    mc.meeting_committee_key,
    mc.term,
    mc.committee_code,
    mc.committee_sitting_number,

    -- meeting: when, how long, which committees
    m.meeting_date,
    {{ date_columns('d', 'meeting') }},
    m.started_at,
    m.ended_at,
    m.meeting_duration,
    m.is_joint,
    mc.meeting_committees_count,
    m.meeting_committee_codes,
    -- one row per meeting: its first committee's
    mc.committee_code = m.meeting_committee_codes[1] AS is_meeting_row,

    -- committee of the row
    c.committee_name,
    c.committee_type,
    c.is_subcommittee,
    c.parent_committee_code,
    c.committee_appointment_date,

    -- the committee's own deputies
    coalesce(cd.members_count, 0) AS members_count,
    coalesce(cd.members_spoken_count, 0) AS members_spoken_count,
    cd.members_spoken_count / nullif(cd.members_count, 0) AS members_spoken_share,
    coalesce(cd.members_utterances_count, 0) AS members_utterances_count,
    coalesce(cd.outside_speakers_count, 0) AS outside_speakers_count,
    coalesce(cd.outside_utterances_count, 0) AS outside_utterances_count,

    -- the whole meeting's speeches (repeated on each committee row of a joint meeting)
    coalesce(u.utterances_count, 0) AS utterances_count,
    coalesce(u.presiding_utterances_count, 0) AS presiding_utterances_count,
    coalesce(u.deputy_utterances_count, 0) AS deputy_utterances_count,
    coalesce(u.government_utterances_count, 0) AS government_utterances_count,
    coalesce(u.legislator_utterances_count, 0) AS legislator_utterances_count,
    coalesce(u.other_utterances_count, 0) AS other_utterances_count,
    coalesce(u.deputy_speakers_count, 0) AS deputy_speakers_count,
    coalesce(u.chars_count, 0) AS chars_count,
    coalesce(u.tokens_count, 0) AS tokens_count,
    u.utterance_tokens_median
FROM meeting_committees AS mc
INNER JOIN meetings AS m ON mc.transcript_key = m.transcript_key
LEFT JOIN committees AS c
    ON
        mc.term = c.term
        AND mc.committee_code = c.committee_code
LEFT JOIN committee_deputies AS cd
    ON
        mc.transcript_key = cd.transcript_key
        AND mc.committee_code = cd.committee_code
LEFT JOIN utterances AS u ON mc.transcript_key = u.transcript_key
LEFT JOIN dates AS d ON m.meeting_date = d.date
