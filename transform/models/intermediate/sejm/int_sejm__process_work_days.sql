-- The days the Sejm worked on a document: one row per process, day and type of work. Two
-- sources, because neither is complete:
--
--   process stages      every dated stage and sub-stage, except the government's position:
--                       it comes from outside and can arrive while the Sejm does nothing
--   committee sittings  held sittings (subcommittees' too) with the print on the agenda; the
--                       API does not list them among the stages, the only trace is the print
--                       number in the text of the agenda
--
-- The agenda tells that the print was on it, not what was done with it: a sitting that only
-- asks for more time for the report counts too. An agenda without the print number is missed.
WITH processes AS (
    SELECT
        process_key,
        term,
        process_number
    FROM {{ ref('stg_sejm__process_details') }}
),

stages AS (
    SELECT
        process_key,
        stage_date AS work_date,
        stage_name AS work_type,
        max(stage_position * 1000 + coalesce(sub_stage_position, 0)) AS stage_order
    FROM {{ ref('int_sejm__process_stages') }}
    WHERE stage_date IS NOT NULL AND stage_type IS DISTINCT FROM 'GovermentPosition'
    GROUP BY ALL
),

-- tags and repeated whitespace would split "druk nr 384"
agendas AS (
    SELECT
        term,
        sitting_date,
        regexp_replace(agenda, '(<[^>]+>|&nbsp;|\s)+', ' ', 'g') AS agenda_text
    FROM {{ ref('stg_sejm__committee_sittings') }}
    WHERE status = 'FINISHED'
),

-- "druk nr 384", "druki nr 2697 i 3440", "(druk 125)", "druki nr 827 i 827-A"
print_lists AS (
    SELECT
        term,
        sitting_date,
        unnest(
            regexp_extract_all(
                agenda_text,
                '(?i)druk(?:i|u|ów|ach|iem|ami)?(?: sejmow\w+)?(?: nr:?)? ?'
                || '(\d+(?:-[A-Z]+)?(?:(?:, ?| i | oraz )\d+(?:-[A-Z]+)?)*)',
                1
            )
        ) AS print_list
    FROM agendas
),

-- 827-A is the author's correction of the bill in print 827: the letter is dropped
agenda_prints AS (
    SELECT
        term,
        sitting_date,
        unnest(regexp_extract_all(print_list, '\d+')) AS print_number
    FROM print_lists
),

sittings AS (
    SELECT DISTINCT
        p.process_key,
        a.sitting_date AS work_date,
        'Posiedzenie komisji' AS work_type,
        0 AS stage_order
    FROM agenda_prints AS a
    INNER JOIN processes AS p
        ON a.term = p.term AND a.print_number = p.process_number
),

work_days AS (
    SELECT * FROM stages
    UNION ALL
    SELECT * FROM sittings
)

SELECT
    w.process_key,
    p.term,
    p.process_number,
    w.work_date,
    w.work_type,
    w.stage_order,
    {{ dbt_utils.generate_surrogate_key(['w.process_key', 'w.work_date', 'w.work_type']) }}
        AS process_work_day_key
FROM work_days AS w
INNER JOIN processes AS p
    ON w.process_key = p.process_key
