-- One row per legislative process. The ingestion fetches only processes changed since the
-- last load, so a process can be loaded more than once; the latest version wins.
with source as (
    select * from {{ source('raw', 'process_details') }}
),

deduplicated as (
    select distinct on (term, number) *
    from source
    order by term asc, number asc, change_date desc, _loaded_at desc
)

select
    {{ dbt_utils.generate_surrogate_key(['term', 'number']) }} as process_key,
    term,
    number as process_number,
    title,
    title_final,
    description,
    comments,
    document_type,
    document_type_enum,
    urgency_status,
    ue as eu_relation,
    passed as is_passed,
    shorten_procedure as is_shortened_procedure,
    legislative_committee as is_legislative_committee,
    principle_of_subsidiarity,
    process_start_date,
    document_date,
    closure_date,
    change_date as changed_at,
    web_generated_date as web_generated_at,
    eli,
    address,
    display_address,
    rcl_num,
    rcl_link,
    prints_considered_jointly,
    stages,
    links,
    _loaded_at as loaded_at
from deduplicated
