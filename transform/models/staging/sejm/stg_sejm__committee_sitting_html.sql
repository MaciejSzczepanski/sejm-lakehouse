-- raw.committee_sitting_html is a log of the ingestion's fetch attempts, appended: a row per
-- attempt carrying the attempts so far, so the latest row of a sitting is its state. It also
-- keeps sittings whose record the API hasn't published yet (http_status 404, html NULL).
-- Staging exposes only the published records; sittings still without one are an anti-join
-- with stg_sejm__committee_sittings.
with source as (
    select * from {{ source('raw', 'committee_sitting_html') }}
),

latest as (
    {{ dbt_utils.deduplicate('source', 'committee_sitting_key', '_loaded_at desc') }}
)

select
    committee_sitting_key,
    term,
    code as committee_code,
    num as sitting_number,
    html as sitting_html,
    attempts as fetch_attempts,
    first_attempt_at,
    last_attempt_at as fetched_at,
    _loaded_at as loaded_at
from latest
where http_status = 200
