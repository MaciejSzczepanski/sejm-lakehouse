-- Milestones of each legislative process, one row per process: int_sejm__process_stages
-- pivoted through the seed process_stage_milestones, which maps a stage (by level, parent
-- stage name and stage name) to a milestone. Stages the seed maps to no milestone are left
-- out; a stage missing from the seed fails tests/assert_process_stages_mapped.sql.
--
-- A milestone's date is its first occurrence: I and II reading can repeat (max 2 per process),
-- the committee report of the first round is the one after I reading. A NULL date means the
-- process has not reached the milestone, or never will (a resolution skips the Senate and the
-- President) - telling the two apart is left to the mart.
--
-- end_date is set only on withdrawn processes; the API gives the End stage no date otherwise,
-- use stg_sejm__process_details.closure_date.
{%- set date_milestones = [
    'submitted',
    'government_position',
    'first_reading_referral',
    'first_reading',
    'committee_work',
    'public_hearing',
    'committee_report',
    'second_reading',
    'third_reading',
    'senate_position',
    'senate_position_consideration',
    'to_president',
    'president_signature',
    'president_veto',
    'president_to_tribunal',
    'veto_consideration',
    'end',
] %}

WITH milestone_map AS (
    SELECT
        stage_level,
        parent_stage_name,
        stage_name,
        milestone
    FROM {{ ref('process_stage_milestones') }}
    WHERE milestone IS NOT NULL
),

stages AS (
    SELECT
        s.process_key,
        s.term,
        s.process_number,
        s.stage_name,
        s.stage_date,
        s.decision,
        s.senate_position,
        s.voting_key,
        s.voted_at,
        m.milestone,
        -- order of the stage within the process, sub-stages right after their stage
        s.stage_position * 1000 + coalesce(s.sub_stage_position, 0) AS stage_order
    FROM {{ ref('int_sejm__process_stages') }} AS s
    LEFT JOIN milestone_map AS m
        ON
            s.stage_level = m.stage_level
            AND s.parent_stage_name IS NOT DISTINCT FROM m.parent_stage_name
            AND s.stage_name = m.stage_name
)

SELECT
    process_key,
    term,
    process_number,
    {%- for m in date_milestones %}
        min(stage_date) FILTER (WHERE milestone = '{{ m }}') AS {{ m }}_date,
    {%- endfor %}

    -- I reading in a committee or at a sitting of the Sejm
    arg_min(
        CASE stage_name
            WHEN 'Skierowano do I czytania w komisjach' THEN 'committee'
            WHEN 'Skierowano do I czytania na posiedzeniu Sejmu' THEN 'plenary'
        END,
        stage_order
    ) FILTER (WHERE milestone = 'first_reading_referral') AS first_reading_venue,
    count(*) FILTER (WHERE milestone = 'first_reading') AS first_readings_count,
    count(*) FILTER (WHERE milestone = 'second_reading') AS second_readings_count,

    arg_min(decision, stage_order) FILTER (WHERE milestone = 'third_reading')
        AS third_reading_decision,
    arg_min(voting_key, stage_order) FILTER (WHERE milestone = 'third_reading_voting')
        AS third_reading_voting_key,
    arg_min(voted_at, stage_order) FILTER (WHERE milestone = 'third_reading_voting')
        AS third_reading_voted_at,

    arg_min(senate_position, stage_order) FILTER (WHERE milestone = 'senate_position')
        AS senate_position,

    arg_min(voting_key, stage_order) FILTER (WHERE milestone = 'veto_consideration_voting')
        AS veto_consideration_voting_key,
    arg_min(voted_at, stage_order) FILTER (WHERE milestone = 'veto_consideration_voting')
        AS veto_consideration_voted_at,

    -- Uchwalono, Odrzucono, odrzucono na wniosek Senatu, Wycofano,
    -- nie uchwalona ponownie po wecie Prezydenta
    arg_min(stage_name, stage_order) FILTER (WHERE milestone = 'end') AS end_outcome,

    -- any stage, milestone or not: the latest dated step of the process
    max(stage_date) AS last_activity_date
FROM stages
GROUP BY process_key, term, process_number
