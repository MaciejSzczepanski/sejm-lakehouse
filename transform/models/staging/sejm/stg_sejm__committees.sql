with source as (
    select * from {{ source('raw', 'committees') }}
)

select
    term,
    code as committee_code,
    name as committee_name,
    name_genitive as committee_name_genitive,
    type as committee_type,
    scope,
    phone,
    appointment_date,
    composition_date,
    members,
    sub_committees as sub_committee_codes,
    _loaded_at as loaded_at
from source
