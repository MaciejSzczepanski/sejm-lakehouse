-- Functions held in a committee (member, deputy chairman, chairman), one row per function
-- period, as half-open ranges [valid_from, valid_to) like int_sejm__committee_memberships.
-- A change of function within one membership closes one period on the day the next opens;
-- a function changed on the day it was given leaves an empty period (valid_from = valid_to),
-- which matches no date - hence function_type in the key.
WITH functions AS (
    SELECT
        m.committee_member_key,
        m.deputy_key,
        m.term,
        m.committee_code,
        f.fn
    FROM {{ ref('stg_sejm__committee_members') }} AS m,
        UNNEST(FROM_JSON(m.functions, '["JSON"]')) AS f (fn)
)

SELECT
    {{ dbt_utils.generate_surrogate_key([
        'committee_member_key', "fn ->> 'appointmentDate'", "fn ->> 'functionType'"
    ]) }} AS committee_member_function_key,
    committee_member_key,
    deputy_key,
    term,
    committee_code,
    fn ->> 'functionType' AS function_type,
    fn ->> 'name' AS function_name,
    CAST(fn ->> 'appointmentDate' AS DATE) AS valid_from,
    COALESCE(CAST(fn ->> 'dismissalDate' AS DATE), DATE '9999-12-31') AS valid_to
FROM functions
