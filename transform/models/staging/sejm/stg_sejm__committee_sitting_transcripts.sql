-- Joint sittings share one record: their rows carry the same transcript_key, and the
-- utterances of that record are in stg_sejm__committee_utterances once.
with source as (
    select
        *,
        -- The API gives the record of ESK/18 (2024-05-14) under ESK/19 and none under ESK/18.
        -- It is moved, not left out: no other sitting carries it.
        committee_sitting_key = '7797be9e87a92ba74540bb88df894daf64ccecccc859c46c7e049177182c364c'
        and transcript_key = 'ddce3d24a63c5c6fedee17986d35bad5860d30dc0ec77b1f17281ab3bf220184'
            as is_record_of_esk_18
    from {{ source('derived', 'committee_sitting_transcripts') }}
)

-- the key and the number stay in front although they are computed, hence the noqa
select  -- noqa: ST06
    case
        when is_record_of_esk_18
            then '902667f9428b8382650cc11a3374cf190c34a136c6dee284415410d94041f778'
        else committee_sitting_key
    end as committee_sitting_key,
    term,
    code as committee_code,
    case when is_record_of_esk_18 then 18 else num end as sitting_number,
    transcript_key,
    committees,
    listed_speakers,
    header_text,
    utterances_count,
    _loaded_at as loaded_at
from source
-- The API gives the record of STR03S/22 (2026-11-06) under STR03S/21 (2026-10-07), which put one
-- meeting on two dates. Only this record is left out; the sitting still gets its own one through
-- joint_with of ASW03S/26.
where not (
    committee_sitting_key = 'ff767a530a3f504e02a293af395f9268e23047c401dcace4a8ad14aec8d4e6d7'
    and transcript_key = '1cacee878dcac6e7f5f8a967e32ee23b2f22c64a346cd48c9a3eebdc8ed26398'
)
