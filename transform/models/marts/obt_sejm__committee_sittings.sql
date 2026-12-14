-- Committee sittings with a published record, one row per (meeting, committee of the meeting):
-- a joint meeting of several committees is one sitting of each of them
-- (fct_sejm__committee_sittings), with the committee described. Only meetings with a published
-- record are here.
--
-- Two kinds of measures:
--   committee's own (members_*, outside_*)   per committee, from membership on the meeting
--                                            date - sum them freely across committees
--   whole meeting (utterances_*, chars,      the same on every committee row of a joint
--   tokens, duration)                        meeting: sum across committees only with
--                                            is_meeting_row (one row per meeting) in mind,
--                                            or filter NOT is_joint
SELECT  -- noqa: ST06
    -- grain: (meeting, committee) = one committee sitting
    cs.meeting_committee_key,
    cs.term,
    cs.committee_code,
    cs.committee_sitting_number,

    -- meeting: when, how long, which committees
    cs.meeting_date,
    {{ date_columns('d', 'meeting') }},
    cs.started_at,
    cs.ended_at,
    cs.meeting_duration,
    cs.is_joint,
    cs.meeting_committees_count,
    cs.meeting_committee_codes,
    cs.is_meeting_row,

    -- committee of the row
    c.committee_name,
    c.committee_type,
    c.is_subcommittee,
    c.parent_committee_code,
    c.appointment_date AS committee_appointment_date,

    -- the committee's own deputies
    cs.members_count,
    cs.members_spoken_count,
    cs.members_spoken_share,
    cs.members_utterances_count,
    cs.outside_speakers_count,
    cs.outside_utterances_count,

    -- the whole meeting's speeches (repeated on each committee row of a joint meeting)
    cs.utterances_count,
    cs.presiding_utterances_count,
    cs.deputy_utterances_count,
    cs.government_utterances_count,
    cs.legislator_utterances_count,
    cs.other_utterances_count,
    cs.deputy_speakers_count,
    cs.chars_count,
    cs.tokens_count,
    cs.utterance_tokens_median
FROM {{ ref('fct_sejm__committee_sittings') }} AS cs
LEFT JOIN {{ ref('dim_sejm__committees') }} AS c ON cs.committee_key = c.committee_key
LEFT JOIN {{ ref('dim__dates') }} AS d ON cs.meeting_date = d.date
