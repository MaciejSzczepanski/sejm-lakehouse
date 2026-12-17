-- Deputies at committee meetings, one row per (meeting, committee of the meeting, deputy).
-- A meeting is one record (transcript_key); a joint meeting has a row per committee. A line of
-- the committee's sitting at the meeting (fct_sejm__committee_sittings, meeting_committee_key);
-- club_key is the deputy's club on the meeting date (int_sejm__deputy_club_periods).
--
-- The rows are a spine, not just the speakers:
--   * every deputy who was a member of the committee on the meeting date, spoken or not -
--     the denominator of activity rates;
--   * every deputy who spoke, against each committee of the meeting, whether a member or not.
--
-- A record doesn't say on behalf of which committee a deputy speaks at a joint meeting, so a
-- speech is attributed by membership on the meeting date (int_sejm__committee_memberships),
-- not by the "spoza składu" label: at joint meetings that label disagrees with membership
-- (a member of one of the committees is labelled outside). The label is kept for checks.
--
-- participation_type, for the deputy against the committee of the row:
--   member                    - member of this committee
--   member_of_joint_committee - not a member of this one, but of another committee of the
--                               (joint) meeting: belongs to that committee's figures
--   outside                   - member of none of the meeting's committees
--
-- substantive_utterances_count guesses by length which turns are more than a nod, a squabble or
-- an aside: var substantive_min_tokens words or more, presiding left out. It undercounts the
-- investigative committees, where a witness is asked in short questions, and takes a long
-- political polemic for a substantive turn.
WITH meetings AS (
    SELECT
        transcript_key,
        term,
        meeting_date
    FROM {{ ref('int_sejm__committee_meetings') }}
),

meeting_committees AS (
    SELECT
        mc.transcript_key,
        mc.term,
        m.meeting_date,
        mc.committee_code,
        mc.meeting_committees_count
    FROM {{ ref('int_sejm__committee_meeting_committees') }} AS mc
    INNER JOIN meetings AS m ON mc.transcript_key = m.transcript_key
),

members AS (
    SELECT DISTINCT
        mc.transcript_key,
        mc.committee_code,
        ms.deputy_key
    FROM meeting_committees AS mc
    INNER JOIN {{ ref('int_sejm__committee_memberships') }} AS ms
        ON
            mc.term = ms.term
            AND mc.committee_code = ms.committee_code
            AND mc.meeting_date >= ms.valid_from
            AND mc.meeting_date < ms.valid_to
),

speeches AS (
    SELECT
        transcript_key,
        deputy_key,
        count(*) AS utterances_count,
        sum(char_count) AS chars_count,
        count(*) FILTER (WHERE is_presiding) AS presiding_utterances_count,
        count(*) FILTER (
            WHERE
            NOT is_presiding
            AND utterance_tokens_count >= {{ var('substantive_min_tokens') }}
        ) AS substantive_utterances_count,
        bool_or(labelled_outside_committee) AS labelled_outside_committee
    FROM {{ ref('int_sejm__committee_utterances_enriched') }}
    WHERE deputy_key IS NOT NULL
    GROUP BY transcript_key, deputy_key
),

spine AS (
    SELECT
        transcript_key,
        committee_code,
        deputy_key
    FROM members
    UNION
    SELECT
        s.transcript_key,
        mc.committee_code,
        s.deputy_key
    FROM speeches AS s
    INNER JOIN meeting_committees AS mc ON s.transcript_key = mc.transcript_key
),

functions AS (
    SELECT
        term,
        committee_code,
        deputy_key,
        function_type,
        valid_from,
        valid_to
    FROM {{ ref('int_sejm__committee_member_functions') }}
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

flagged AS (
    SELECT
        sp.transcript_key,
        sp.committee_code,
        sp.deputy_key,
        mc.term,
        mc.meeting_date,
        mc.meeting_committees_count,
        f.function_type AS committee_function_type,
        cp.club_key,
        s.labelled_outside_committee,
        coalesce(s.utterances_count, 0) AS utterances_count,
        coalesce(s.chars_count, 0) AS chars_count,
        coalesce(s.presiding_utterances_count, 0) AS presiding_utterances_count,
        coalesce(s.substantive_utterances_count, 0) AS substantive_utterances_count,
        m.deputy_key IS NOT NULL AS is_committee_member
    FROM spine AS sp
    INNER JOIN meeting_committees AS mc
        ON
            sp.transcript_key = mc.transcript_key
            AND sp.committee_code = mc.committee_code
    LEFT JOIN members AS m
        ON
            sp.transcript_key = m.transcript_key
            AND sp.committee_code = m.committee_code
            AND sp.deputy_key = m.deputy_key
    LEFT JOIN speeches AS s
        ON
            sp.transcript_key = s.transcript_key
            AND sp.deputy_key = s.deputy_key
    LEFT JOIN functions AS f
        ON
            mc.term = f.term
            AND sp.committee_code = f.committee_code
            AND sp.deputy_key = f.deputy_key
            AND mc.meeting_date >= f.valid_from
            AND mc.meeting_date < f.valid_to
    LEFT JOIN club_periods AS cp
        ON
            sp.deputy_key = cp.deputy_key
            AND mc.meeting_date >= cp.valid_from
            AND mc.meeting_date < cp.valid_to
),

counted AS (
    SELECT
        *,
        count(*) FILTER (WHERE is_committee_member)
            OVER (PARTITION BY transcript_key, deputy_key)
            AS member_of_meeting_committees_count,
        row_number()
            OVER (
                PARTITION BY transcript_key, deputy_key
                ORDER BY is_committee_member DESC, committee_code ASC
            )
            AS deputy_meeting_row_number
    FROM flagged
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['transcript_key', 'committee_code', 'deputy_key']) }}
        AS meeting_committee_deputy_key,
    {{ dbt_utils.generate_surrogate_key(['transcript_key', 'committee_code']) }}
        AS meeting_committee_key,
    {{ dbt_utils.generate_surrogate_key(['term', 'committee_code']) }} AS committee_key,
    transcript_key,
    committee_code,
    deputy_key,
    club_key,
    term,
    meeting_date,
    meeting_committees_count,
    member_of_meeting_committees_count,
    is_committee_member,
    committee_function_type,
    utterances_count,
    chars_count,
    presiding_utterances_count,
    substantive_utterances_count,
    labelled_outside_committee,
    {{ var('substantive_min_tokens') }} AS substantive_min_tokens,
    CASE
        WHEN is_committee_member THEN 'member'
        WHEN member_of_meeting_committees_count > 0 THEN 'member_of_joint_committee'
        ELSE 'outside'
    END AS participation_type,
    utterances_count > 0 AS has_spoken,
    -- one row per (meeting, deputy), on a committee the deputy is a member of if any:
    -- deputy-level totals filter on it, as the speech measures repeat on every committee row
    deputy_meeting_row_number = 1 AS is_deputy_meeting_row,
    -- splits the deputy's presence at the meeting over its committees, summing to 1 per
    -- (meeting, deputy): evenly over the committees they are a member of, over all of the
    -- meeting's committees when a member of none, 0 on member_of_joint_committee rows
    CASE
        WHEN is_committee_member THEN 1.0 / member_of_meeting_committees_count
        WHEN member_of_meeting_committees_count = 0 THEN 1.0 / meeting_committees_count
        ELSE 0.0
    END AS committee_attribution_weight
FROM counted
