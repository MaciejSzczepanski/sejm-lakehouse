-- Bills (projekty ustaw) and their way through the legislative process, one row per bill
-- submitted to the Sejm: an accumulating snapshot fact - a date column per milestone
-- (int_sejm__process_milestones), the lags between them, the stage reached - rebuilt from the
-- current state on every run. Draft resolutions are left out (submission_type BILL only).
--
-- A bill without a print never got a process: it is waiting for one, or was withdrawn or
-- not proceeded with before. Author's corrections (autopoprawki, BILL_AMENDMENT) are not rows,
-- they are counted on their bill.
--
-- The process's closure_date and End stage "Uchwalono" mark the Sejm passing the bill, not
-- the end of its way: the Senate and the President come after. current_stage and outcome are
-- therefore worked out from the milestones (see with_stage).
--
-- A frozen bill (is_frozen, zamrażarka) has a print, waits before II reading, and the Sejm has
-- done nothing with it for var frozen_after_days or longer. What counts as work:
-- int_sejm__process_work_days. days_since_last_activity also counts the government's position
-- and misses the committee sittings.
--
-- Keys: rapporteur_deputy_key and rapporteur_club_key (the rapporteur's club on the report
-- date), third_reading_voting_key / veto_consideration_voting_key (dim_sejm__votings).
WITH bills AS (
    SELECT
        bill_key,
        term,
        bill_number,
        title,
        applicant_type,
        status AS bill_status,
        receipt_date,
        withdrawn_date,
        is_eu_related,
        has_public_consultation,
        public_consultation_start_date,
        public_consultation_end_date,
        trim(print_number) AS print_number
    FROM {{ ref('stg_sejm__bills') }}
    WHERE submission_type = 'BILL'
),

-- author's corrections share the print of the bill they correct
amendments AS (
    SELECT
        term,
        trim(print_number) AS print_number,
        count(*) AS amendments_count,
        max(receipt_date) AS last_amendment_date
    FROM {{ ref('stg_sejm__bills') }}
    WHERE submission_type = 'BILL_AMENDMENT' AND print_number IS NOT NULL
    GROUP BY ALL
),

prints AS (
    SELECT
        term,
        print_number,
        delivery_date AS print_date
    FROM {{ ref('stg_sejm__prints') }}
),

processes AS (
    SELECT
        process_key,
        term,
        process_number,
        title_final,
        urgency_status,
        eu_relation,
        is_shortened_procedure,
        is_legislative_committee,
        closure_date,
        eli,
        prints_considered_jointly
    FROM {{ ref('stg_sejm__process_details') }}
),

-- term and process_number come from the bill and the process
milestones AS (
    SELECT * EXCLUDE (term, process_number)
    FROM {{ ref('int_sejm__process_milestones') }}
),

-- committees the bill was referred to for I reading (or after it, when read at a sitting),
-- in the order the API lists them. Several committees mostly work as a joint committee, so
-- none is singled out as the lead one. Committee code "Sejm" is the referral to I reading at
-- a sitting, not a committee.
committees AS (
    SELECT
        term,
        committee_code,
        committee_name
    FROM {{ ref('dim_sejm__committees') }}
),

referred_committees AS (
    SELECT
        s.process_key,
        s.committee_code,
        c.committee_name,
        min(s.stage_position * 1000 + s.sub_stage_position) AS referral_order
    FROM {{ ref('int_sejm__process_stages') }} AS s
    LEFT JOIN committees AS c
        ON s.term = c.term AND s.committee_code = c.committee_code
    WHERE
        s.stage_type = 'Referral'
        AND s.referral_type = 'NORMAL'
        AND s.committee_code <> 'Sejm'
        AND s.parent_stage_name IN (
            'Skierowano do I czytania w komisjach',
            'Skierowano do I czytania na posiedzeniu Sejmu',
            'I czytanie na posiedzeniu Sejmu'
        )
    GROUP BY ALL
),

first_reading_referrals AS (
    SELECT
        process_key,
        list(committee_code ORDER BY referral_order) AS referred_committee_codes,
        list(committee_name ORDER BY referral_order) AS referred_committee_names
    FROM referred_committees
    GROUP BY process_key
),

-- the committee's report after I reading: rapporteur and recommendation
committee_reports AS (
    SELECT
        process_key,
        arg_min(
            {
                'stage_date': stage_date,
                'rapporteur_deputy_key': rapporteur_deputy_key,
                'rapporteur_name': rapporteur_name,
                'proposal': proposal,
                'minority_motions_count': minority_motions_count
            },
            stage_position * 1000 + sub_stage_position
        ) AS report
    FROM {{ ref('int_sejm__process_stages') }}
    WHERE
        stage_name = 'Sprawozdanie komisji'
        AND parent_stage_name IN ('Praca w komisjach po I czytaniu', 'Rozpatrywanie w komisjach')
    GROUP BY process_key
),

club_periods AS (
    SELECT
        deputy_key,
        club_key,
        valid_from,
        valid_to
    FROM {{ ref('int_sejm__deputy_club_periods') }}
),

votings AS (
    SELECT
        voting_key,
        yes_count,
        no_count,
        abstain_count,
        not_participating_count
    FROM {{ ref('stg_sejm__votings') }}
),

-- the days the Sejm worked on the bill, from its receipt on
bill_work AS (
    SELECT
        bill_key,
        receipt_date AS work_date,
        'Projekt wpłynął do Sejmu' AS work_type,
        -1 AS stage_order
    FROM bills
    UNION ALL
    SELECT
        b.bill_key,
        w.work_date,
        w.work_type,
        w.stage_order
    FROM bills AS b
    INNER JOIN {{ ref('int_sejm__process_work_days') }} AS w
        ON b.term = w.term AND b.print_number = w.process_number
    WHERE w.work_date >= b.receipt_date
),

bill_work_gaps AS (
    SELECT
        *,
        lead(work_date) OVER (PARTITION BY bill_key ORDER BY work_date, stage_order)
            AS next_work_date
    FROM bill_work
),

-- longest_finished_gap: the break still lasting is added in with_freeze
work_summary AS (
    SELECT
        g.bill_key,
        max(g.work_date) AS last_sejm_work_date,
        last(g.work_type ORDER BY g.work_date, g.stage_order) AS last_sejm_work_type,
        max(date_diff('day', g.work_date, g.next_work_date))
        FILTER (
            WHERE g.work_date
            < coalesce(m.second_reading_date, m.third_reading_date, DATE '9999-12-31')
        ) AS longest_finished_gap
    FROM bill_work_gaps AS g
    INNER JOIN bills AS b
        ON g.bill_key = b.bill_key
    LEFT JOIN processes AS p
        ON b.term = p.term AND b.print_number = p.process_number
    LEFT JOIN milestones AS m
        ON p.process_key = m.process_key
    GROUP BY g.bill_key
),

-- how each club voted, by the majority of its deputies present
club_lines AS (
    SELECT
        voting_key,
        coalesce(
            list(club_id ORDER BY club_id ASC)
            FILTER (WHERE voting_line_majority_wo_absent = 'YES'),
            []
        ) AS clubs_for,
        coalesce(
            list(club_id ORDER BY club_id ASC)
            FILTER (WHERE voting_line_majority_wo_absent = 'NO'),
            []
        ) AS clubs_against,
        coalesce(
            list(club_id ORDER BY club_id ASC)
            FILTER (WHERE voting_line_majority_wo_absent = 'ABSTAIN'),
            []
        ) AS clubs_abstained,
        coalesce(
            list(club_id ORDER BY club_id ASC)
            FILTER (WHERE voting_line_majority_wo_absent = 'no_line'),
            []
        ) AS clubs_split
    FROM {{ ref('fct_sejm__club_voting_lines') }}
    GROUP BY voting_key
),

-- deputies' bills: the signatories of the cover letter, their clubs and sides
sponsors AS (
    SELECT
        term,
        print_number,
        parse_status,
        signatories_count,
        sponsor_clubs,
        sponsor_clubs_count,
        main_club_id,
        is_main_club_tied,
        main_club_share,
        coalition_signatories_count,
        opposition_signatories_count,
        sponsor_club_mix,
        sponsor_side
    FROM {{ ref('int_sejm__print_sponsors') }}
),

joined AS (
    SELECT
        b.*,
        m.*,
        a.last_amendment_date,
        pr.print_date,
        p.process_number,
        p.title_final,
        p.urgency_status,
        p.eu_relation,
        p.is_shortened_procedure,
        p.is_legislative_committee,
        p.closure_date,
        p.eli,
        r.referred_committee_codes,
        r.referred_committee_names,
        cp.club_key AS rapporteur_club_key,
        v.yes_count AS final_vote_yes_count,
        v.no_count AS final_vote_no_count,
        v.abstain_count AS final_vote_abstain_count,
        v.not_participating_count AS final_vote_not_participating_count,
        cl.clubs_for AS final_vote_clubs_for,
        cl.clubs_against AS final_vote_clubs_against,
        cl.clubs_abstained AS final_vote_clubs_abstained,
        cl.clubs_split AS final_vote_clubs_split,
        sp.parse_status AS sponsor_parse_status,
        sp.signatories_count,
        sp.sponsor_clubs,
        sp.sponsor_clubs_count,
        sp.main_club_id AS sponsor_main_club_id,
        sp.is_main_club_tied AS is_sponsor_main_club_tied,
        sp.main_club_share AS sponsor_main_club_share,
        sp.coalition_signatories_count,
        sp.opposition_signatories_count,
        sp.sponsor_club_mix,
        sp.sponsor_side,
        ws.last_sejm_work_date,
        ws.last_sejm_work_type,
        ws.longest_finished_gap,
        cr.report.rapporteur_deputy_key,
        cr.report.rapporteur_name,
        cr.report.proposal AS committee_proposal,
        cr.report.minority_motions_count,
        len(r.referred_committee_codes) AS referred_committees_count,
        coalesce(a.amendments_count, 0) AS amendments_count,
        p.prints_considered_jointly IS NOT NULL AS is_considered_jointly,
        json_array_length(p.prints_considered_jointly) AS jointly_considered_prints_count
    FROM bills AS b
    LEFT JOIN amendments AS a
        ON b.term = a.term AND b.print_number = a.print_number
    LEFT JOIN prints AS pr
        ON b.term = pr.term AND b.print_number = pr.print_number
    LEFT JOIN processes AS p
        ON b.term = p.term AND b.print_number = p.process_number
    LEFT JOIN milestones AS m
        ON p.process_key = m.process_key
    LEFT JOIN first_reading_referrals AS r
        ON p.process_key = r.process_key
    LEFT JOIN committee_reports AS cr
        ON p.process_key = cr.process_key
    LEFT JOIN club_periods AS cp
        ON
            cr.report.rapporteur_deputy_key = cp.deputy_key
            AND cr.report.stage_date >= cp.valid_from
            AND cr.report.stage_date < cp.valid_to
    LEFT JOIN votings AS v
        ON m.third_reading_voting_key = v.voting_key
    LEFT JOIN club_lines AS cl
        ON m.third_reading_voting_key = cl.voting_key
    LEFT JOIN sponsors AS sp
        ON b.term = sp.term AND b.applicant_type = 'DEPUTIES' AND b.print_number = sp.print_number
    LEFT JOIN work_summary AS ws
        ON b.bill_key = ws.bill_key
),

-- the farthest step reached, checked from the end of the way back; the outcome of a closed
-- bill comes first. 2 bills have an ELI (published) but no signature stage: counted signed.
with_stage AS (
    SELECT
        *,
        CASE
            WHEN bill_status = 'WITHDRAWN' OR end_outcome = 'Wycofano' THEN 'withdrawn'
            WHEN bill_status = 'NOT_PROCEEDED' THEN 'not_proceeded'
            -- the latter: the Sejm accepted the Senate's resolution rejecting the act
            WHEN end_outcome IN ('Odrzucono', 'odrzucono na wniosek Senatu') THEN 'rejected'
            WHEN end_outcome = 'nie uchwalona ponownie po wecie Prezydenta' THEN 'veto_upheld'
            WHEN president_signature_date IS NOT NULL OR eli IS NOT NULL THEN 'signed'
            WHEN president_to_tribunal_date IS NOT NULL THEN 'at_tribunal'
            WHEN president_veto_date IS NOT NULL THEN 'vetoed'
            WHEN to_president_date IS NOT NULL THEN 'at_president'
            WHEN senate_position_date IS NOT NULL THEN 'after_senate_position'
            WHEN third_reading_date IS NOT NULL THEN 'at_senate'
            WHEN second_reading_date IS NOT NULL THEN 'second_reading'
            WHEN committee_report_date IS NOT NULL THEN 'awaiting_second_reading'
            WHEN first_reading_date IS NOT NULL THEN 'in_committee'
            WHEN first_reading_referral_date IS NOT NULL THEN 'awaiting_first_reading'
            WHEN print_number IS NOT NULL THEN 'awaiting_referral'
            ELSE 'awaiting_print'
        END AS current_stage
    FROM joined
),

with_outcome AS (
    SELECT
        *,
        CASE
            WHEN current_stage = 'signed' THEN 'enacted'
            WHEN current_stage IN ('withdrawn', 'not_proceeded', 'rejected', 'veto_upheld')
                THEN current_stage
        END AS outcome
    FROM with_stage
),

with_end AS (
    SELECT
        *,
        CASE outcome
            WHEN 'enacted' THEN president_signature_date
            WHEN 'rejected' THEN closure_date
            WHEN 'withdrawn' THEN coalesce(withdrawn_date, end_date, closure_date)
            WHEN 'veto_upheld' THEN veto_consideration_date
        END AS lifecycle_end_date
    FROM with_outcome
),

-- durations in days, NULL until both ends are reached
with_measures AS (
    SELECT
        *,
        outcome IS NULL AS is_open,
        current_date AS as_of_date,
        date_diff('day', receipt_date, print_date) AS days_receipt_to_print,
        date_diff('day', receipt_date, first_reading_referral_date) AS days_receipt_to_referral,
        date_diff('day', first_reading_referral_date, first_reading_date)
            AS days_referral_to_first_reading,
        date_diff('day', first_reading_date, committee_report_date) AS days_in_committee,
        date_diff('day', committee_report_date, third_reading_date)
            AS days_report_to_third_reading,
        date_diff('day', receipt_date, third_reading_date) AS days_in_sejm,
        date_diff('day', third_reading_date, senate_position_date) AS days_in_senate,
        date_diff(
            'day',
            to_president_date,
            coalesce(president_signature_date, president_veto_date, president_to_tribunal_date)
        ) AS days_at_president,
        date_diff('day', receipt_date, lifecycle_end_date) AS days_total,
        CASE
            WHEN outcome IS NULL
                THEN date_diff('day', greatest(receipt_date, last_activity_date), current_date)
        END AS days_since_last_activity,
        CASE
            WHEN outcome IS NULL THEN date_diff('day', last_sejm_work_date, current_date)
        END AS days_without_sejm_work,
        senate_position LIKE 'wniósł poprawk%' AS has_senate_amendments,
        CASE
            WHEN applicant_type = 'DEPUTIES'
                THEN 'deputies_' || coalesce(sponsor_side, 'unknown')
            ELSE lower(applicant_type)
        END AS initiator,
        {{ var('frozen_after_days') }} AS frozen_after_days
    FROM with_end
),

-- NULL without a print: nothing can be done with the bill yet. was_ever_frozen is NULL also
-- for a bill too young to have been frozen, so its average is a share of those that could be.
with_freeze AS (
    SELECT
        *,
        CASE
            WHEN coalesce(second_reading_date, third_reading_date) IS NULL
                THEN greatest(longest_finished_gap, days_without_sejm_work)
            ELSE longest_finished_gap
        END AS longest_days_without_sejm_work,
        CASE
            WHEN print_number IS NOT NULL
                THEN
                    current_stage IN (
                        'awaiting_referral',
                        'awaiting_first_reading',
                        'in_committee',
                        'awaiting_second_reading'
                    )
                    AND days_without_sejm_work >= frozen_after_days
        END AS is_frozen,
        CASE
            WHEN
                print_number IS NOT NULL
                AND date_diff('day', receipt_date, current_date) >= frozen_after_days
                THEN coalesce(longest_days_without_sejm_work >= frozen_after_days, FALSE)
        END AS was_ever_frozen
    FROM with_measures
)

SELECT
    bill_key,
    process_key,
    term,
    bill_number,
    print_number,
    title,
    title_final,
    applicant_type,
    initiator,
    bill_status,
    urgency_status,
    eu_relation,
    is_eu_related,
    is_shortened_procedure,
    is_legislative_committee,
    has_public_consultation,
    public_consultation_start_date,
    public_consultation_end_date,
    is_considered_jointly,
    jointly_considered_prints_count,
    amendments_count,
    last_amendment_date,
    eli,

    -- where the bill is
    current_stage,
    outcome,
    is_open,
    as_of_date,

    -- milestones
    receipt_date,
    print_date,
    government_position_date,
    first_reading_referral_date,
    first_reading_venue,
    first_reading_date,
    committee_work_date,
    public_hearing_date,
    committee_report_date,
    second_reading_date,
    third_reading_date,
    senate_position_date,
    senate_position_consideration_date,
    to_president_date,
    president_signature_date,
    president_veto_date,
    president_to_tribunal_date,
    veto_consideration_date,
    withdrawn_date,
    closure_date AS sejm_closure_date,
    lifecycle_end_date,
    last_activity_date,

    -- durations in days
    days_receipt_to_print,
    days_receipt_to_referral,
    days_referral_to_first_reading,
    days_in_committee,
    days_report_to_third_reading,
    days_in_sejm,
    days_in_senate,
    days_at_president,
    days_total,
    days_since_last_activity,

    -- the freezer
    last_sejm_work_date,
    last_sejm_work_type,
    days_without_sejm_work,
    longest_days_without_sejm_work,
    is_frozen,
    was_ever_frozen,
    frozen_after_days,

    -- deputies' bills: who signed (cover letter of the print)
    sponsor_parse_status,
    signatories_count,
    sponsor_clubs,
    sponsor_clubs_count,
    sponsor_main_club_id,
    is_sponsor_main_club_tied,
    sponsor_main_club_share,
    coalition_signatories_count,
    opposition_signatories_count,
    sponsor_club_mix,
    sponsor_side,

    -- committee work
    referred_committee_codes,
    referred_committee_names,
    referred_committees_count,
    first_readings_count,
    second_readings_count,
    rapporteur_deputy_key,
    rapporteur_name,
    rapporteur_club_key,
    committee_proposal,
    minority_motions_count,

    -- final vote (III reading)
    third_reading_decision,
    third_reading_voting_key,
    third_reading_voted_at,
    final_vote_yes_count,
    final_vote_no_count,
    final_vote_abstain_count,
    final_vote_not_participating_count,
    final_vote_clubs_for,
    final_vote_clubs_against,
    final_vote_clubs_abstained,
    final_vote_clubs_split,

    -- Senate and President
    senate_position,
    has_senate_amendments,
    veto_consideration_voting_key
FROM with_freeze
