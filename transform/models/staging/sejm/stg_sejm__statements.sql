-- Metadata of the statements; their text, parsed from the HTML, is in
-- stg_sejm__statement_transcripts and stg_sejm__statement_utterances (same statement_key).
-- Statement 0 of a sitting day (is_proceedings_record) is the course of the whole day as
-- recorded by the presiding officers, not one speaker's statement: no member_id, no function.
with source as (
    select * from {{ source('raw', 'statements') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['term', 'proceeding_num', 'date', 'num']) }}
        as statement_key,
    _dagster_partition_key as sitting_day_key,
    term,
    -- raw.statements.sitting is never filled by the ingestion; proceedingNum is the sitting
    proceeding_num as sitting_number,
    date as sitting_date,
    num as statement_number,
    -- statement 0: the course of the whole sitting day as recorded by the presiding officers
    num = 0 as is_proceedings_record,
    nullif(member_id, 0) as member_id,
    name as speaker_name,
    nullif(function, '') as speaker_function,
    rapporteur as is_rapporteur,
    secretary as is_secretary,
    unspoken as is_unspoken,
    start_date_time as started_at,
    end_date_time as ended_at,
    link as api_path,
    _loaded_at as loaded_at
from source
