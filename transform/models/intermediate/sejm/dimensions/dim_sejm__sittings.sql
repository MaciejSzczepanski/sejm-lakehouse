-- Sittings of the Sejm, one row per term and sitting number (sitting_key). The API also lists
-- the planned sittings that have no number yet, all as number 0; those are left out.
SELECT
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting_number']) }} AS sitting_key,
    term,
    sitting_number,
    title AS sitting_title,
    sitting_dates,
    is_current
FROM {{ ref('stg_sejm__sittings') }}
WHERE NOT is_planned
