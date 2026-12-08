{#
    Deputy names as written in transcripts, resolved to deputies of the term. `labels` is a
    query giving distinct (term, name_label); the result has one row per label with
    deputy_key (NULL when no rule gives exactly one deputy), candidates_count and
    match_method.

    Transcripts often drop or add a second first name, swap first name and surname, write a
    double-barrelled surname with a space, or misspell a name. Rules, strongest first; a label
    takes the strongest rule that matches any deputy, and only if it matches exactly one:
      0 alias        - listed in the deputy_name_aliases seed
      1 exact        - equal to the deputy's full name (stg_sejm__deputies.first_last_name)
      2 tokens       - contains the first name and every part of the surname, in any order
      3 surname_only - only the surname, borne by a single deputy of the term
      4 fuzzy        - one of first name / last surname part exact, the other within an edit
                       distance (first name <= 1, surname <= 2)
#}
{% macro resolve_deputy_names(labels) %}
WITH labels AS (
    SELECT
        term,
        name_label,
        string_split(lower(replace(name_label, '-', ' ')), ' ') AS tokens
    FROM ({{ labels }})
),

deputies AS (
    SELECT
        deputy_key,
        term,
        deputy_id,
        first_last_name,
        lower(first_name) AS first_name,
        string_split(lower(replace(last_name, '-', ' ')), ' ') AS surname_tokens,
        count(*) OVER (PARTITION BY term, lower(last_name)) AS surname_deputies
    FROM {{ ref('stg_sejm__deputies') }}
),

aliases AS (
    SELECT
        term,
        name_label,
        deputy_id
    FROM {{ ref('deputy_name_aliases') }}
),

candidates AS (
    SELECT
        l.term,
        l.name_label,
        d.deputy_key,
        CASE
            WHEN a.deputy_id = d.deputy_id THEN 0
            WHEN l.name_label = d.first_last_name THEN 1
            WHEN
                list_contains(l.tokens, d.first_name)
                AND list_has_all(l.tokens, d.surname_tokens)
                THEN 2
            WHEN
                len(l.tokens) = len(d.surname_tokens)
                AND list_has_all(l.tokens, d.surname_tokens)
                AND d.surname_deputies = 1
                THEN 3
            WHEN
                (
                    l.tokens[1] = d.first_name
                    AND levenshtein(l.tokens[-1], d.surname_tokens[-1]) <= 2
                )
                OR (
                    levenshtein(l.tokens[1], d.first_name) <= 1
                    AND l.tokens[-1] = d.surname_tokens[-1]
                )
                THEN 4
        END AS match_rank
    FROM labels AS l
    INNER JOIN deputies AS d ON l.term = d.term
    LEFT JOIN aliases AS a
        ON
            l.term = a.term
            AND l.name_label = a.name_label
),

best AS (
    SELECT
        term,
        name_label,
        min(match_rank) AS match_rank
    FROM candidates
    WHERE match_rank IS NOT NULL
    GROUP BY term, name_label
),

resolved AS (
    SELECT
        c.term,
        c.name_label,
        b.match_rank,
        count(*) AS candidates_count,
        any_value(c.deputy_key) AS deputy_key
    FROM candidates AS c
    INNER JOIN best AS b
        ON
            c.term = b.term
            AND c.name_label = b.name_label
            AND c.match_rank = b.match_rank
    GROUP BY c.term, c.name_label, b.match_rank
)

SELECT
    l.term,
    l.name_label,
    coalesce(r.candidates_count, 0) AS candidates_count,
    CASE WHEN r.candidates_count = 1 THEN r.deputy_key END AS deputy_key,
    CASE
        WHEN r.candidates_count > 1 THEN 'ambiguous'
        WHEN r.match_rank = 0 THEN 'alias'
        WHEN r.match_rank = 1 THEN 'exact'
        WHEN r.match_rank = 2 THEN 'tokens'
        WHEN r.match_rank = 3 THEN 'surname_only'
        WHEN r.match_rank = 4 THEN 'fuzzy'
        ELSE 'unresolved'
    END AS match_method
FROM labels AS l
LEFT JOIN resolved AS r
    ON
        l.term = r.term
        AND l.name_label = r.name_label
{% endmacro %}
