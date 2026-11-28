-- Joint sittings share one record: their rows carry the same transcript_key, and the
-- utterances of that record are in stg_sejm__committee_utterances once.
with source as (
    select * from {{ source('derived', 'committee_sitting_transcripts') }}
)

select
    committee_sitting_key,
    term,
    code as committee_code,
    num as sitting_number,
    transcript_key,
    committees,
    listed_speakers,
    header_text,
    utterances_count,
    _loaded_at as loaded_at
from source
