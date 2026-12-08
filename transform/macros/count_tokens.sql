{#
    Words of a text: runs of letters and digits, Polish letters included (\p{L}); 0 for NULL.
    Punctuation and the transcriber's parentheses don't count. Used for the length of turns
    of committee records and plenary statements, next to their character counts.
#}
{% macro count_tokens(text) -%}
    coalesce(len(regexp_extract_all({{ text }}, '[\p{L}\p{N}]+')), 0)
{%- endmacro %}
