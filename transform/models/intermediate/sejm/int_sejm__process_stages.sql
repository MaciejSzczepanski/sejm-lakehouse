-- Stages of the legislative processes, unnested from stg_sejm__process_details.stages: one row
-- per stage (stage_level 1) and per sub-stage (stage_level 2, the stage's `children`).
--
-- The API nests at most two levels. Sub-stages are what happens inside a stage: Referral
-- (to a committee or to first reading), CommitteeReport, PublicHearing and Voting. A Voting
-- sub-stage carries the voting itself; only its identity is kept here (voting_key, as in
-- stg_sejm__votings), the counts are in stg_sejm__votings.
--
-- Most fields are specific to one stage type and NULL elsewhere: decision and
-- sitting_number to SejmReading, senate_position to SenatePosition, opinion_organ to
-- Opinion, rapporteur and proposal to CommitteeReport, committee_code, referral_type and
-- report_date (the day the committee is recommended to report by) to Referral.
WITH processes AS (
    SELECT
        process_key,
        term,
        process_number,
        from_json(
            stages,
            '[{
                "stageType": "VARCHAR",
                "stageName": "VARCHAR",
                "date": "DATE",
                "printNumber": "VARCHAR",
                "sittingNum": "BIGINT",
                "decision": "VARCHAR",
                "position": "VARCHAR",
                "organ": "VARCHAR",
                "title": "VARCHAR",
                "comment": "VARCHAR",
                "textAfter3": "VARCHAR",
                "omittedInconsistent": "BOOLEAN",
                "children": [{
                    "stageType": "VARCHAR",
                    "stageName": "VARCHAR",
                    "date": "DATE",
                    "printNumber": "VARCHAR",
                    "type": "VARCHAR",
                    "committeeCode": "VARCHAR",
                    "subCommittee": "BOOLEAN",
                    "proposal": "VARCHAR",
                    "rapporteurID": "BIGINT",
                    "rapporteurName": "VARCHAR",
                    "reportDate": "DATE",
                    "reportFile": "VARCHAR",
                    "minorityMotions": "BIGINT",
                    "voting": {
                        "term": "BIGINT",
                        "sitting": "BIGINT",
                        "sittingDay": "BIGINT",
                        "votingNumber": "BIGINT",
                        "date": "TIMESTAMP"
                    }
                }]
            }]'
        ) AS stage_list
    FROM {{ ref('stg_sejm__process_details') }}
),

-- one row per stage, in the order the API lists them (stage_position)
stages AS (
    SELECT
        process_key,
        term,
        process_number,
        unnest(stage_list) AS stage_record,
        generate_subscripts(stage_list, 1) AS stage_position
    FROM processes
),

-- one row per sub-stage; stages without children drop out here
sub_stages AS (
    SELECT
        stages.process_key,
        stages.term,
        stages.process_number,
        stages.stage_position,
        stage_record.stagetype AS parent_stage_type,
        stage_record.stagename AS parent_stage_name,
        unnest(stage_record.children) AS sub_stage,
        generate_subscripts(stage_record.children, 1) AS sub_stage_position
    FROM stages
),

stage_rows AS (
    SELECT
        stages.process_key,
        stages.term,
        stages.process_number,
        1 AS stage_level,
        stages.stage_position,
        NULL::BIGINT AS sub_stage_position,
        stage_record.stagetype AS stage_type,
        stage_record.stagename AS stage_name,
        stage_record.date AS stage_date,
        stage_record.printnumber AS print_number,
        len(stage_record.children) AS sub_stages_count,
        stage_record.sittingnum AS sitting_number,
        stage_record.decision,
        stage_record.position AS senate_position,
        stage_record.organ AS opinion_organ,
        stage_record.title AS document_title,
        stage_record.comment,
        stage_record.textafter3 AS text_after_third_reading_url,
        stage_record.omittedinconsistent AS is_omitted_inconsistent
    FROM stages
),

sub_stage_rows AS (
    SELECT
        sub_stages.process_key,
        sub_stages.term,
        sub_stages.process_number,
        2 AS stage_level,
        sub_stages.stage_position,
        sub_stages.sub_stage_position,
        sub_stages.parent_stage_type,
        sub_stages.parent_stage_name,
        sub_stage.stagetype AS stage_type,
        sub_stage.stagename AS stage_name,
        sub_stage.date AS stage_date,
        sub_stage.printnumber AS print_number,
        sub_stage.committeecode AS committee_code,
        sub_stage.type AS referral_type,
        sub_stage.subcommittee AS is_sub_committee,
        sub_stage.proposal,
        sub_stage.rapporteurid AS rapporteur_deputy_id,
        sub_stage.rapporteurname AS rapporteur_name,
        sub_stage.reportdate AS report_date,
        sub_stage.reportfile AS report_file_url,
        sub_stage.minoritymotions AS minority_motions_count,
        sub_stage.voting.sitting AS voting_sitting_number,
        sub_stage.voting.sittingday AS voting_sitting_day_number,
        sub_stage.voting.votingnumber AS voting_number,
        sub_stage.voting.date AS voted_at,
        CASE
            WHEN sub_stage.voting IS NOT NULL
                THEN {{ dbt_utils.generate_surrogate_key([
                'sub_stage.voting.term', 'sub_stage.voting.sitting',
                'sub_stage.voting.sittingDay', 'sub_stage.voting.votingNumber'
            ]) }}
        END AS voting_key
    FROM sub_stages
),

unioned AS (
    SELECT * FROM stage_rows
    UNION ALL BY NAME
    SELECT * FROM sub_stage_rows
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['process_key', 'stage_position', 'sub_stage_position']) }}
        AS process_stage_key,
    process_key,
    term,
    process_number,
    stage_level,
    stage_position,
    sub_stage_position,
    parent_stage_type,
    parent_stage_name,
    stage_type,
    stage_name,
    stage_date,
    print_number,
    sub_stages_count,
    -- SejmReading
    sitting_number,
    decision,
    comment,
    text_after_third_reading_url,
    -- SenatePosition, Opinion, GovermentPosition, PresidentSignature
    senate_position,
    opinion_organ,
    document_title,
    is_omitted_inconsistent,
    -- Referral
    committee_code,
    referral_type,
    -- CommitteeReport
    is_sub_committee,
    proposal,
    rapporteur_deputy_id,
    CASE
        WHEN rapporteur_deputy_id IS NOT NULL
            THEN {{ dbt_utils.generate_surrogate_key(['term', 'rapporteur_deputy_id']) }}
    END AS rapporteur_deputy_key,
    rapporteur_name,
    -- Referral: when the committee is to report, not the date of a report
    report_date,
    -- CommitteeReport
    report_file_url,
    minority_motions_count,
    -- Voting
    voting_key,
    voting_sitting_number,
    voting_sitting_day_number,
    voting_number,
    voted_at
FROM unioned
