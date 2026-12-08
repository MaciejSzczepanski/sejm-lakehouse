-- Deputy names as written in committee records, resolved to deputies of the term. One row per
-- (term, name label); deputy_key is NULL when no rule gives exactly one deputy. The matching
-- rules are in macros/resolve_deputy_names.sql, shared with the plenary statements.
{% set labels %}
    SELECT DISTINCT
        term,
        deputy_name AS name_label
    FROM {{ ref('stg_sejm__committee_utterances') }}
    WHERE
        speaker_type IN ('deputy', 'sejm_presidium')
        AND deputy_name IS NOT NULL
{% endset %}

{{ resolve_deputy_names(labels) }}
