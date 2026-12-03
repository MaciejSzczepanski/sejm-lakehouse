-- Membership periods as half-open ranges [valid_from, valid_to): a deputy is a member on day D
-- when valid_from <= D < valid_to. leave_date is the first day without the membership (the
-- API gives the day of the Sejm resolution recalling the deputy), and an open period runs
-- to 9999-12-31, so "member on D" needs no NULL handling. Periods of one deputy in one
-- committee don't overlap.
SELECT
    committee_member_key,
    deputy_key,
    term,
    committee_code,
    join_date AS valid_from,
    coalesce(leave_date, DATE '9999-12-31') AS valid_to,
    leave_date IS NULL AS is_current,
    mandate_expired_date IS NOT NULL AS ended_with_mandate
FROM {{ ref('stg_sejm__committee_members') }}
