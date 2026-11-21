with source as (
    select * from {{ source('derived', 'inquiry_duplicates') }}
)

select
    inquiry_author_key,
    inquiry_key,
    kind,
    term,
    num as inquiry_number,
    deputy_id,
    receipt_date,
    title,
    authors_count,
    has_text,
    cluster_size,
    original_num as original_inquiry_number,
    is_duplicate,
    edit_words,
    max_similarity,
    _loaded_at as loaded_at
from source
