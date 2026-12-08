-- Deputy names as written in plenary statements, resolved to deputies of the term. One row
-- per (term, name label); deputy_key is NULL when no rule gives exactly one deputy. Names of
-- turns of deputies and the Sejm presidium, of deputies and presidium members who interject,
-- and of the presiding officers of each day (the Marshal behind the bare "Marszałek" label).
-- The matching rules are in macros/resolve_deputy_names.sql, shared with the committee
-- records.
{% set labels %}
    SELECT
        term,
        speaker_name AS name_label
    FROM {{ ref('stg_sejm__statement_utterances') }}
    WHERE
        speaker_type IN ('deputy', 'sejm_presidium')
        AND speaker_name IS NOT NULL
    UNION
    SELECT
        term,
        speaker_name AS name_label
    FROM {{ ref('stg_sejm__statement_interjections') }}
    WHERE
        speaker_type IN ('deputy', 'sejm_presidium')
        AND speaker_name IS NOT NULL
    UNION
    SELECT
        term,
        presiding_name AS name_label
    FROM {{ ref('int_sejm__sitting_day_presiding_officers') }}
{% endset %}

{{ resolve_deputy_names(labels) }}
