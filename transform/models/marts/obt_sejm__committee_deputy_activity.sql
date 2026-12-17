-- Activity of deputies at committee meetings, one row per (meeting, committee of the meeting,
-- deputy) - see fct_sejm__committee_meeting_deputies for the spine and the attribution of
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
--   without chairing the meeting         NOT has_spoken
--                                        OR utterances_count > presiding_utterances_count
--                                        (drops meetings where the deputy only chaired), and
--                                        utterances_count - presiding_utterances_count
--
-- Deputy attributes are as they stand now (dim_sejm__deputies, the latest snapshot), except
-- the *_at_meeting ones: the club is the fact's, of the meeting date. The meeting's columns
-- come from the committee's sitting, fct_sejm__committee_sittings.

-- columns grouped by subject (computed ones stay in their group, hence the noqa), from the
-- grain through the dimensions to the measures
SELECT  -- noqa: ST06
    -- grain: (meeting, committee, deputy) - the committee's sitting and the deputy
    a.meeting_committee_deputy_key,
    a.term,
    a.committee_code,
    cs.committee_sitting_number,
    dp.deputy_id,

    -- meeting: when, how long, which committees
    a.meeting_date,
    {{ date_columns('d', 'meeting') }},
    cs.started_at,
    cs.ended_at,
    cs.is_joint,
    a.meeting_committees_count,
    cs.meeting_committee_codes,

    -- committee of the row
    c.committee_name,
    c.committee_type,
    c.is_subcommittee,
    c.parent_committee_code,

    -- deputy: identity
    dp.deputy_name,
    dp.deputy_name_sortable,
    dp.first_name,
    dp.second_name,
    dp.last_name,

    -- deputy: on the meeting date
    cl.club_id AS club_id_at_meeting,
    cl.club_name AS club_name_at_meeting,
    extract(YEAR FROM age(a.meeting_date, dp.birth_date)) AS age_at_meeting,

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
    a.substantive_utterances_count,
    a.substantive_min_tokens,

    -- for aggregation: de-duplication and attribution across a joint meeting's committees
    a.is_deputy_meeting_row,
    a.committee_attribution_weight
FROM {{ ref('fct_sejm__committee_meeting_deputies') }} AS a
INNER JOIN {{ ref('fct_sejm__committee_sittings') }} AS cs
    ON a.meeting_committee_key = cs.meeting_committee_key
LEFT JOIN {{ ref('dim_sejm__committees') }} AS c ON a.committee_key = c.committee_key
LEFT JOIN {{ ref('dim_sejm__deputies') }} AS dp ON a.deputy_key = dp.deputy_key
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS cl ON a.club_key = cl.club_key
LEFT JOIN {{ ref('dim__dates') }} AS d ON a.meeting_date = d.date
