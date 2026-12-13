-- raw.bills is loaded in replace mode: each run swaps the term's partition for the current
-- list, so there is one row per submission and nothing to deduplicate.
with source as (
    select * from {{ source('raw', 'bills') }}
)

select
    -- the API publishes a few numbers with stray spaces; the key and bill_number are trimmed
    {{ dbt_utils.generate_surrogate_key(['term', 'trim(number)']) }} as bill_key,
    term,
    trim(number) as bill_number,
    print as print_number,
    title,
    description,
    applicant_type,
    submission_type,
    status,
    date_of_receipt as receipt_date,
    withdrawn_date,
    eu_related as is_eu_related,
    public_consultation as has_public_consultation,
    public_consultation_start_date,
    public_consultation_end_date,
    consultation_results as has_consultation_results,
    senders_number,
    _loaded_at as loaded_at
from source
