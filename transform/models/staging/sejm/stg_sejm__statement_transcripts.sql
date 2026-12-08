with source as (
    select * from {{ source('derived', 'statement_transcripts') }}
)

select
    -- same as stg_sejm__statements.statement_key
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting', 'date', 'num']) }}
        as statement_key,
    _dagster_partition_key as sitting_day_key,
    term,
    sitting as sitting_number,
    date as sitting_date,
    num as statement_number,
    -- statement 0: the course of the whole sitting day as recorded by the presiding officers
    num = 0 as is_proceedings_record,
    agenda_items as agenda_item_numbers,
    agenda_title,
    speaker_label,
    header_text,
    utterances_count,
    _loaded_at as loaded_at
from source
