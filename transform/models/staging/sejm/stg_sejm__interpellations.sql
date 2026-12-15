-- raw.interpellations is appended: each load adds the inquiries modified since the previous one
-- (a new reply, a prolongation, ...), so an inquiry has a row per version as it was loaded.
-- The latest version wins: the newest last_modified, then the latest load.
with source as (
    select * from {{ source('raw', 'interpellations') }}
),

latest as (
    {{ dbt_utils.deduplicate('source', 'term, num', 'last_modified desc, _loaded_at desc') }}
)

select
    -- same as stg_sejm__inquiry_texts / stg_sejm__inquiry_duplicates.inquiry_key, shared with
    -- the other kind of inquiry (numbers alone repeat between interpellations and questions)
    {{ dbt_utils.generate_surrogate_key(["'interpellation'", 'term', 'num']) }} as inquiry_key,
    -- record key of the raw table, sha256 of num|term
    interpellation_key,
    'interpellation' as kind,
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
    repeated_interpellation,
    links,
    text_raw as body_html,
    _loaded_at as loaded_at
from latest
