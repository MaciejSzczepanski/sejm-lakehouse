with source as (
    select * from {{ source('derived', 'inquiry_duplicates') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['kind', 'term', 'num', 'deputy_id']) }}
        as inquiry_author_key,
    -- with kind: interpellations and written questions are numbered separately, so
    -- (term, num) alone is not unique across the two (unlike raw interpellation_key and
    -- written_question_key, which leave kind out)
    {{ dbt_utils.generate_surrogate_key(['kind', 'term', 'num']) }} as inquiry_key,
    -- same as stg_sejm__deputies.deputy_key
    {{ dbt_utils.generate_surrogate_key(['term', 'deputy_id']) }} as deputy_key,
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
