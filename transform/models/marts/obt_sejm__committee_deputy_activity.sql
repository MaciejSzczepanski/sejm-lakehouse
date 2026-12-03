-- Activity of deputies at committee meetings, one row per (meeting, committee of the meeting,
-- deputy) - see int_sejm__committee_meeting_deputies for the spine and the attribution of
-- speeches at joint meetings. Only meetings with a published record are here.
--
-- Typical filters:
--   committee figures, members only      is_committee_member
--   committee figures, with guests       participation_type IN ('member', 'outside')
--                                        (drops members of the other committees of a joint
--                                        meeting, who belong to those committees' figures)
--   deputy totals                        is_deputy_meeting_row
--   deputy totals, own committees only   is_deputy_meeting_row AND is_committee_member
--   deputy activity rate in a committee  avg(has_spoken::int) WHERE is_committee_member
WITH activity AS (
    SELECT
        meeting_committee_deputy_key,
        transcript_key,
        committee_code,
        deputy_key,
        term,
        sitting_date,
        meeting_committees_count,
        member_of_meeting_committees_count,
        is_committee_member,
        committee_function_type,
        participation_type,
        utterances_count,
        chars_count,
        presiding_utterances_count,
        has_spoken,
        labelled_outside_committee,
        is_deputy_meeting_row,
        committee_attribution_weight
    FROM {{ ref('int_sejm__committee_meeting_deputies') }}
),

meetings AS (
    SELECT
        transcript_key,
        started_at,
        ended_at,
        committee_codes AS meeting_committee_codes,
        is_joint
    FROM {{ ref('int_sejm__committee_transcripts') }}
),

meeting_committees AS (
    SELECT
        transcript_key,
        committee_code,
        sitting_number AS committee_sitting_number
    FROM {{ ref('int_sejm__committee_meeting_committees') }}
),

committees AS (
    SELECT
        term,
        committee_code,
        committee_name,
        committee_type,
        parent_committee_code,
        is_subcommittee
    FROM {{ ref('int_sejm__committees') }}
),

-- the latest snapshot of the deputy list (stg_sejm__deputies): attributes as they stand
-- now, not on the meeting date - except the club, taken from club_periods below
deputies AS (
    SELECT
        deputy_key,
        deputy_id,
        first_last_name AS deputy_name,
        last_first_name AS deputy_name_sortable,
        first_name,
        second_name,
        last_name,
        club_id AS current_club_id,
        is_active AS is_deputy_active,
        inactive_cause,
        waiver_desc AS mandate_end_description,
        district_number,
        district_name,
        voivodeship,
        number_of_votes,
        birth_date,
        birth_location,
        education_level,
        profession
    FROM {{ ref('stg_sejm__deputies') }}
),

clubs AS (
    SELECT
        term,
        club_id,
        club_name
    FROM {{ ref('stg_sejm__clubs') }}
),

-- membership periods of clubs (stg rows are per function held), half-open [join, leave)
club_periods AS (
    SELECT DISTINCT
        deputy_key,
        club_id,
        join_date AS valid_from,
        coalesce(leave_date, DATE '9999-12-31') AS valid_to
    FROM {{ ref('stg_sejm__clubs_members') }}
),

dates AS (
    SELECT
        date,
        year,
        month,
        day_of_week
    FROM {{ ref('int__dates') }}
)

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (meeting, committee, deputy)
    a.meeting_committee_deputy_key,
    a.transcript_key,
    a.committee_code,
    a.deputy_key,
    a.term,

    -- meeting: when, how long, which committees
    a.sitting_date,
    d.year AS sitting_year,
    d.month AS sitting_month,
    d.day_of_week AS sitting_day_of_week,
    m.started_at,
    m.ended_at,
    m.is_joint,
    a.meeting_committees_count,
    m.meeting_committee_codes,

    -- committee of the row
    c.committee_name,
    c.committee_type,
    c.is_subcommittee,
    c.parent_committee_code,
    mc.committee_sitting_number,

    -- deputy: identity
    dp.deputy_id,
    dp.deputy_name,
    dp.deputy_name_sortable,
    dp.first_name,
    dp.second_name,
    dp.last_name,

    -- deputy: on the meeting date
    cp.club_id AS club_id_at_sitting,
    cl.club_name AS club_name_at_sitting,
    extract(YEAR FROM age(a.sitting_date, dp.birth_date)) AS age_at_sitting,

    -- deputy: as they stand now (latest snapshot)
    dp.current_club_id,
    dp.is_deputy_active,
    dp.inactive_cause,
    dp.mandate_end_description,
    dp.district_number,
    dp.district_name,
    dp.voivodeship,
    dp.number_of_votes,
    dp.birth_date,
    dp.birth_location,
    dp.education_level,
    dp.profession,

    -- deputy's place in the committee of the row
    a.participation_type,
    a.is_committee_member,
    a.committee_function_type,
    a.member_of_meeting_committees_count,
    a.labelled_outside_committee,

    -- activity measures (per meeting, repeated on each committee row of the deputy)
    a.has_spoken,
    a.utterances_count,
    a.chars_count,
    a.presiding_utterances_count,

    -- for aggregation: de-duplication and attribution across a joint meeting's committees
    a.is_deputy_meeting_row,
    a.committee_attribution_weight
FROM activity AS a
INNER JOIN meetings AS m ON a.transcript_key = m.transcript_key
INNER JOIN meeting_committees AS mc
    ON
        a.transcript_key = mc.transcript_key
        AND a.committee_code = mc.committee_code
LEFT JOIN committees AS c
    ON
        a.term = c.term
        AND a.committee_code = c.committee_code
LEFT JOIN deputies AS dp ON a.deputy_key = dp.deputy_key
LEFT JOIN club_periods AS cp
    ON
        a.deputy_key = cp.deputy_key
        AND a.sitting_date >= cp.valid_from
        AND a.sitting_date < cp.valid_to
LEFT JOIN clubs AS cl
    ON
        a.term = cl.term
        AND cp.club_id = cl.club_id
LEFT JOIN dates AS d ON a.sitting_date = d.date
