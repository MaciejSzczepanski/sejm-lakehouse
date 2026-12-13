-- Every stage of int_sejm__process_stages must have a row in the seed
-- process_stage_milestones, even one that maps it to no milestone: a stage name the API
-- starts using shows up here instead of silently missing from int_sejm__process_milestones.
-- Add the new name to the seed (with an empty milestone if it is not one).
SELECT
    s.stage_level,
    s.parent_stage_name,
    s.stage_type,
    s.stage_name,
    count(*) AS stages_count
FROM {{ ref('int_sejm__process_stages') }} AS s
LEFT JOIN {{ ref('process_stage_milestones') }} AS m
    ON
        s.stage_level = m.stage_level
        AND s.parent_stage_name IS NOT DISTINCT FROM m.parent_stage_name
        AND s.stage_name = m.stage_name
WHERE m.stage_name IS NULL
GROUP BY ALL
