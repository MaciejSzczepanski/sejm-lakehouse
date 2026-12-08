with source as (
    select * from {{ source('derived', 'statement_interjections') }}
)

select
    {{ dbt_utils.generate_surrogate_key([
        'term', 'sitting', 'date', 'num', 'seq', 'interjection_seq'
    ]) }} as interjection_key,
    -- same as stg_sejm__statement_utterances.utterance_key
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting', 'date', 'num', 'seq']) }}
        as utterance_key,
    -- same as stg_sejm__statements.statement_key
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting', 'date', 'num']) }}
        as statement_key,
    term,
    sitting as sitting_number,
    date as sitting_date,
    num as statement_number,
    num = 0 as is_proceedings_record,
    seq as utterance_number,
    interjection_seq as interjection_number,
    char_offset,
    kind as interjection_kind,
    event_types,
    note_text,
    speaker_label,
    speaker_type,
    speaker_name,
    government_function,
    content as interjection_text,
    _loaded_at as loaded_at
from source
