-- Committees and subcommittees, one row per term and committee code (committee_key), with the
-- committee a subcommittee belongs to. The API lists a subcommittee as a committee of its own
-- and links it only from the parent's sub_committees.
WITH committees AS (
    SELECT
        term,
        committee_code,
        committee_name,
        committee_type,
        appointment_date,
        sub_committee_codes
    FROM {{ ref('stg_sejm__committees') }}
),

parents AS (
    SELECT
        c.term,
        s.code AS committee_code,
        c.committee_code AS parent_committee_code
    FROM committees AS c,
        UNNEST(FROM_JSON(c.sub_committee_codes, '["VARCHAR"]')) AS s (code)
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['c.term', 'c.committee_code']) }} AS committee_key,
    c.term,
    c.committee_code,
    c.committee_name,
    c.committee_type,
    c.appointment_date,
    p.parent_committee_code,
    p.parent_committee_code IS NOT NULL AS is_subcommittee
FROM committees AS c
LEFT JOIN parents AS p
    ON
        c.term = p.term
        AND c.committee_code = p.committee_code
