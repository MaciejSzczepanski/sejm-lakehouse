with source as (
    select * from {{ source('derived', 'statement_utterances') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting', 'date', 'num', 'seq']) }}
        as utterance_key,
    -- same as stg_sejm__statements.statement_key
    {{ dbt_utils.generate_surrogate_key(['term', 'sitting', 'date', 'num']) }}
        as statement_key,
    term,
    sitting as sitting_number,
    date as sitting_date,
    num as statement_number,
    -- statement 0: the course of the whole sitting day as recorded by the presiding officers
    num = 0 as is_proceedings_record,
    seq as utterance_number,
    is_statement_speaker,
    speaker_label,
    speaker_type,
    speaker_name,
    is_rapporteur,
    is_secretary,
    is_unspoken,
    government_function,
    text as utterance_text,
    char_count,
    speech_text,
    speech_char_count,
    interjections_count,
    -- statement 0: statements whose links follow the turn - the presiding officer giving the floor
    statement_links as linked_statement_numbers,
    _loaded_at as loaded_at
from source
