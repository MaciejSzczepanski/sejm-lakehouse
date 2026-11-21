with source as (
    select * from {{ source('raw', 'prints') }}
)

select
    term,
    number as print_number,
    title,
    document_date,
    delivery_date,
    change_date as changed_at,
    attachments,
    process_print,
    additional_prints,
    _loaded_at as loaded_at
from source
