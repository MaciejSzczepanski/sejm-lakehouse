-- Presiding officers of each sitting day: the Marshal, the vice-marshals and the senior
-- marshal (who opens the first sitting of a term), one row per sitting day, officer and role.
-- Three sources, each a column:
--   * the list in the header of statement 0 - "Na posiedzeniu przewodniczą marszałek Sejmu
--     Szymon Hołownia oraz wicemarszałkowie Monika Wielichowska, Dorota Niedziela i Krzysztof
--     Bosak" (is_listed);
--   * the notes of the day handing the chair over - "Przewodnictwo w obradach obejmuje
--     wicemarszałek Sejmu Dorota Niedziela" (chair_takeovers_count);
--   * their turns in the day's statements - "Wicemarszałek Dorota Niedziela:", bare
--     "Marszałek:" (presiding_turns_count).
-- The bare "Marszałek" label and a nameless chair-change note ("obejmuje marszałek Sejmu") are
-- the day's Marshal, if the day has one: a single officer in the marshal role.
-- Names are runs of two capitalised words: the list misses a comma at times ("Monika
-- Wielichowska Krzysztof Bosak"). The officers are resolved to deputies by the shared rules
-- (macros/resolve_deputy_names.sql).
{% set name_re = "\\p{Lu}[\\p{L}-]+ \\p{Lu}[\\p{L}-]+" %}
{% set role_re = "marszałek senior|marszałek Sejmu|wicemarsza(?:łek|łkowie) Sejmu"
    ~ "|wicemarsza(?:łek|łkowie)|marszałek" %}
{% set takeover_title =
    "regexp_extract(i.note_text, 'obejmuje ((?:wice)?marszałek(?: senior)?)', 1)" %}
{% set presiding_role %}
    CASE
        WHEN lower({0}) LIKE 'wicemarsza%' THEN 'vice_marshal'
        WHEN lower({0}) LIKE 'marszałek senior%' THEN 'senior_marshal'
        ELSE 'marshal'
    END
{%- endset %}

WITH days AS (
    SELECT
        sitting_day_key,
        term,
        sitting_number,
        sitting_date,
        -- "marszałek Sejmu X oraz wicemarszałkowie A, B i C" -> "|marszałek Sejmu#X|...#A, B i C"
        regexp_replace(
            regexp_extract(header_text, '\(Na posiedzeniu przewodnicz[yą] ([^)]*)\)', 1),
            '(?:^| oraz | )({{ role_re }}) ',
            '|\1#',
            'g'
        ) AS presiding_list
    FROM {{ ref('stg_sejm__statement_transcripts') }}
    WHERE is_proceedings_record
),

segments AS (
    SELECT
        sitting_day_key,
        unnest(string_split(presiding_list, '|')) AS segment
    FROM days
),

listed AS (
    SELECT DISTINCT
        sitting_day_key,
        {{ presiding_role.format("split_part(segment, '#', 1)") }} AS presiding_role,
        unnest(regexp_extract_all(split_part(segment, '#', 2), '{{ name_re }}'))
            AS presiding_name
    FROM segments
    WHERE segment LIKE '%#%'
),

statement_days AS (
    SELECT
        statement_key,
        sitting_day_key
    FROM {{ ref('stg_sejm__statement_transcripts') }}
),

takeovers AS (
    SELECT
        d.sitting_day_key,
        {{ presiding_role.format(takeover_title) }} AS presiding_role,
        nullif(regexp_extract(i.note_text, '(?:Sejmu|senior) ({{ name_re }})', 1), '')
            AS presiding_name,
        count(*) AS takeovers_count
    FROM {{ ref('stg_sejm__statement_interjections') }} AS i
    INNER JOIN statement_days AS d ON i.statement_key = d.statement_key
    WHERE list_contains(i.event_types, 'chair_change')
    GROUP BY ALL
),

turns AS (
    SELECT
        d.sitting_day_key,
        {{ presiding_role.format('u.speaker_label') }} AS presiding_role,
        u.speaker_name AS presiding_name,
        count(*) AS turns_count,
        count(DISTINCT u.statement_key) AS statements_count
    FROM {{ ref('stg_sejm__statement_utterances') }} AS u
    INNER JOIN statement_days AS d ON u.statement_key = d.statement_key
    WHERE u.speaker_type = 'sejm_presidium'
    GROUP BY ALL
),

officers AS (
    SELECT
        sitting_day_key,
        presiding_role,
        presiding_name
    FROM listed
    UNION
    SELECT
        sitting_day_key,
        presiding_role,
        presiding_name
    FROM takeovers
    WHERE presiding_name IS NOT NULL
    UNION
    SELECT
        sitting_day_key,
        presiding_role,
        presiding_name
    FROM turns
    WHERE presiding_name IS NOT NULL
),

day_marshals AS (
    SELECT
        sitting_day_key,
        any_value(presiding_name) AS marshal_name
    FROM officers
    WHERE presiding_role = 'marshal'
    GROUP BY sitting_day_key
    HAVING count(*) = 1
),

-- nameless takeovers and turns of the day's Marshal named
takeovers_named AS (
    SELECT
        t.sitting_day_key,
        t.presiding_role,
        coalesce(t.presiding_name, m.marshal_name) AS presiding_name,
        sum(t.takeovers_count) AS takeovers_count
    FROM takeovers AS t
    LEFT JOIN day_marshals AS m
        ON t.sitting_day_key = m.sitting_day_key AND t.presiding_role = 'marshal'
    GROUP BY ALL
),

turns_named AS (
    SELECT
        t.sitting_day_key,
        t.presiding_role,
        coalesce(t.presiding_name, m.marshal_name) AS presiding_name,
        sum(t.turns_count) AS turns_count,
        sum(t.statements_count) AS statements_count
    FROM turns AS t
    LEFT JOIN day_marshals AS m
        ON t.sitting_day_key = m.sitting_day_key AND t.presiding_role = 'marshal'
    GROUP BY ALL
),

{% set labels %}
    SELECT DISTINCT
        d.term,
        o.presiding_name AS name_label
    FROM officers AS o
    INNER JOIN days AS d ON o.sitting_day_key = d.sitting_day_key
{% endset %}
resolved AS (
    {{ resolve_deputy_names(labels) | indent(4) }}
)

SELECT
    {{ dbt_utils.generate_surrogate_key([
        'o.sitting_day_key', 'o.presiding_role', 'o.presiding_name'
    ]) }} AS presiding_officer_key,
    o.sitting_day_key,
    d.term,
    d.sitting_number,
    d.sitting_date,
    o.presiding_role,
    o.presiding_name,
    r.deputy_key,
    r.match_method AS deputy_match_method,
    l.sitting_day_key IS NOT NULL AS is_listed,
    coalesce(tk.takeovers_count, 0) AS chair_takeovers_count,
    coalesce(tn.turns_count, 0) AS presiding_turns_count,
    coalesce(tn.statements_count, 0) AS presided_statements_count
FROM officers AS o
INNER JOIN days AS d ON o.sitting_day_key = d.sitting_day_key
LEFT JOIN resolved AS r
    ON d.term = r.term AND o.presiding_name = r.name_label
LEFT JOIN listed AS l
    ON
        o.sitting_day_key = l.sitting_day_key
        AND o.presiding_role = l.presiding_role
        AND o.presiding_name = l.presiding_name
LEFT JOIN takeovers_named AS tk
    ON
        o.sitting_day_key = tk.sitting_day_key
        AND o.presiding_role = tk.presiding_role
        AND o.presiding_name = tk.presiding_name
LEFT JOIN turns_named AS tn
    ON
        o.sitting_day_key = tn.sitting_day_key
        AND o.presiding_role = tn.presiding_role
        AND o.presiding_name = tn.presiding_name
