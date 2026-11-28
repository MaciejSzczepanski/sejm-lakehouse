with source as (
    select * from {{ source('derived', 'committee_utterances') }}
)

select
    utterance_key,
    transcript_key,
    term,
    seq as utterance_number,
    speaker_label,
    speaker_type,
    is_presiding,
    deputy_name,
    club as club_label,
    outside_committee,
    government_function,
    text as utterance_text,
    char_count,
    _loaded_at as loaded_at
from source
