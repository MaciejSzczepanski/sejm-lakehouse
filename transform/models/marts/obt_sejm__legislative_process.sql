-- Bills (projekty ustaw) and their way through the legislative process, one row per bill
-- submitted to the Sejm: the accumulating snapshot fct_sejm__bills (see its header for the
-- stages and the outcome), with the rapporteur's club. Draft resolutions are left out.
--
-- Typical filters / measures:
--   open bills, where they wait       is_open, current_stage
--   freezer (zamrażarka)              is_frozen now, was_ever_frozen (avg = share of the
--                                     bills old enough), days_without_sejm_work
--   by applicant / by committee       applicant_type, unnest(referred_committee_codes)
--   whose bill                        initiator (government, deputies_coalition,
--                                     deputies_opposition, deputies_mixed, ...),
--                                     sponsor_clubs / sponsor_club_mix for deputies' bills
--   who passed it                     clubs_for / clubs_against of the final vote
SELECT
    b.bill_key,
    b.process_key,
    b.term,
    b.bill_number,
    b.print_number,
    b.title,
    b.title_final,
    b.applicant_type,
    b.initiator,
    b.bill_status,
    b.urgency_status,
    b.eu_relation,
    b.is_eu_related,
    b.is_shortened_procedure,
    b.is_legislative_committee,
    b.has_public_consultation,
    b.public_consultation_start_date,
    b.public_consultation_end_date,
    b.is_considered_jointly,
    b.jointly_considered_prints_count,
    b.amendments_count,
    b.last_amendment_date,
    b.eli,

    -- where the bill is
    b.current_stage,
    b.outcome,
    b.is_open,
    b.as_of_date,

    -- milestones
    b.receipt_date,
    b.print_date,
    b.government_position_date,
    b.first_reading_referral_date,
    b.first_reading_venue,
    b.first_reading_date,
    b.committee_work_date,
    b.public_hearing_date,
    b.committee_report_date,
    b.second_reading_date,
    b.third_reading_date,
    b.senate_position_date,
    b.senate_position_consideration_date,
    b.to_president_date,
    b.president_signature_date,
    b.president_veto_date,
    b.president_to_tribunal_date,
    b.veto_consideration_date,
    b.withdrawn_date,
    b.sejm_closure_date,
    b.lifecycle_end_date,
    b.last_activity_date,

    -- durations in days
    b.days_receipt_to_print,
    b.days_receipt_to_referral,
    b.days_referral_to_first_reading,
    b.days_in_committee,
    b.days_report_to_third_reading,
    b.days_in_sejm,
    b.days_in_senate,
    b.days_at_president,
    b.days_total,
    b.days_since_last_activity,

    -- the freezer
    b.last_sejm_work_date,
    b.last_sejm_work_type,
    b.days_without_sejm_work,
    b.longest_days_without_sejm_work,
    b.is_frozen,
    b.was_ever_frozen,
    b.frozen_after_days,

    -- deputies' bills: who signed (cover letter of the print)
    b.sponsor_parse_status,
    b.signatories_count,
    b.sponsor_clubs,
    b.sponsor_clubs_count,
    b.sponsor_main_club_id,
    b.is_sponsor_main_club_tied,
    b.sponsor_main_club_share,
    b.coalition_signatories_count,
    b.opposition_signatories_count,
    b.sponsor_club_mix,
    b.sponsor_side,

    -- committee work
    b.referred_committee_codes,
    b.referred_committee_names,
    b.referred_committees_count,
    b.first_readings_count,
    b.second_readings_count,
    b.rapporteur_deputy_key,
    b.rapporteur_name,
    rc.club_id AS rapporteur_club_id,
    b.committee_proposal,
    b.minority_motions_count,

    -- final vote (III reading)
    b.third_reading_decision,
    b.third_reading_voting_key,
    b.third_reading_voted_at,
    b.final_vote_yes_count,
    b.final_vote_no_count,
    b.final_vote_abstain_count,
    b.final_vote_not_participating_count,
    b.final_vote_clubs_for,
    b.final_vote_clubs_against,
    b.final_vote_clubs_abstained,
    b.final_vote_clubs_split,

    -- Senate and President
    b.senate_position,
    b.has_senate_amendments,
    b.veto_consideration_voting_key
FROM {{ ref('fct_sejm__bills') }} AS b
LEFT JOIN {{ ref('dim_sejm__clubs') }} AS rc ON b.rapporteur_club_key = rc.club_key
