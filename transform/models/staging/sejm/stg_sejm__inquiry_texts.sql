-- Text of interpellations and written questions parsed from the body HTML (stg_sejm__
-- interpellations / stg_sejm__written_questions body_html), a paragraph per line. Inquiries
-- the API has no body for yet have no row.
with source as (
    select * from {{ source('derived', 'inquiry_texts') }}
)

select
    -- same as stg_sejm__inquiry_duplicates.inquiry_key
    {{ dbt_utils.generate_surrogate_key(['kind', 'term', 'num']) }} as inquiry_key,
    kind,
    term,
    num as inquiry_number,
    text as body_text,
    char_count,
    _loaded_at as loaded_at
from source
