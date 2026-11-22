-- raw.prints is loaded in append mode, so every run of a term adds the whole list again;
-- the most recent load of each print wins.
with source as (
    select * from {{ source('raw', 'prints') }}
),

deduplicated as (
    select distinct on (term, number) *
    from source
    order by term asc, number asc, _loaded_at desc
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
from deduplicated
