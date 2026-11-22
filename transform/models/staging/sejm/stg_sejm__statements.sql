with source as (
    select * from {{ source('raw', 'statements') }}
)

select
    _dagster_partition_key as sitting_day_key,
    term,
    -- raw.statements.sitting is never filled by the ingestion; proceedingNum is the sitting
    proceeding_num as sitting_number,
    date as sitting_date,
    num as statement_number,
    member_i_d as member_id,
    name as speaker_name,
    function as speaker_function,
    rapporteur as is_rapporteur,
    secretary as is_secretary,
    unspoken as is_unspoken,
    start_date_time as started_at,
    end_date_time as ended_at,
    link as api_path,
    text_raw as statement_html,
    _loaded_at as loaded_at
from source
