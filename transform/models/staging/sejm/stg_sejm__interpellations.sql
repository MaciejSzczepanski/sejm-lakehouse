with source as (
    select * from {{ source('raw', 'interpellations') }}
)

select
    interpellation_key,
    term,
    num as interpellation_number,
    title,
    receipt_date,
    sent_date,
    last_modified as modified_at,
    answer_delayed_days,
    "from" as author_ids,
    "to" as recipients,
    recipient_details,
    replies,
    links,
    text_raw as body_html,
    _loaded_at as loaded_at
from source
