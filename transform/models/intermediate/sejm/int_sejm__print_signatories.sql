-- Deputies who signed the cover letter of a deputies' bill or draft resolution, one row per
-- (print, signature): the name as printed resolved to the deputy (macros/resolve_deputy_names,
-- shared with the transcripts), with the deputy's club on the day the submission was received
-- and that club's side: coalition when the seed coalition_clubs lists it for that day,
-- opposition otherwise. club_side is NULL for a deputy outside any club (niez.) and in a term
-- the seed has no coalition for.
{% set labels %}
    SELECT DISTINCT
        term,
        unnest(signatory_labels) AS name_label
    FROM {{ ref('stg_sejm__print_cover_texts') }}
{% endset %}

WITH signatures AS (
    SELECT
        term,
        print_number,
        unnest(signatory_labels) AS name_label,
        generate_subscripts(signatory_labels, 1) AS signatory_position
    FROM {{ ref('stg_sejm__print_cover_texts') }}
),

resolved AS (
    {{ resolve_deputy_names(labels) | indent(4) }}
),

-- the day the deputies submitted it; a print can carry a bill and its corrections
submissions AS (
    SELECT
        term,
        trim(print_number) AS print_number,
        min(receipt_date) AS receipt_date
    FROM {{ ref('stg_sejm__bills') }}
    WHERE
        applicant_type = 'DEPUTIES'
        AND submission_type IN ('BILL', 'DRAFT_RESOLUTION')
        AND print_number IS NOT NULL
    GROUP BY ALL
),

club_periods AS (
    SELECT
        deputy_key,
        club_id,
        valid_from,
        valid_to
    FROM {{ ref('int_sejm__deputy_club_periods') }}
),

coalition_clubs AS (
    SELECT
        term,
        club_id,
        valid_from,
        valid_to
    FROM {{ ref('coalition_clubs') }}
),

seeded_terms AS (
    SELECT DISTINCT term FROM coalition_clubs
)

SELECT
    {{ dbt_utils.generate_surrogate_key(['s.term', 's.print_number', 's.signatory_position']) }}
        AS print_signatory_key,
    s.term,
    s.print_number,
    s.signatory_position,
    s.name_label,
    r.deputy_key,
    r.match_method,
    sub.receipt_date,
    cp.club_id,
    CASE
        WHEN cp.club_id IS NULL OR cp.club_id = 'niez.' OR st.term IS NULL THEN NULL
        WHEN cc.club_id IS NOT NULL THEN 'coalition'
        ELSE 'opposition'
    END AS club_side
FROM signatures AS s
LEFT JOIN resolved AS r
    ON s.term = r.term AND s.name_label = r.name_label
LEFT JOIN submissions AS sub
    ON s.term = sub.term AND s.print_number = sub.print_number
LEFT JOIN club_periods AS cp
    ON
        r.deputy_key = cp.deputy_key
        AND sub.receipt_date >= cp.valid_from
        AND sub.receipt_date < cp.valid_to
LEFT JOIN coalition_clubs AS cc
    ON
        s.term = cc.term
        AND cp.club_id = cc.club_id
        AND sub.receipt_date >= cc.valid_from
        AND sub.receipt_date < cc.valid_to
LEFT JOIN seeded_terms AS st
    ON s.term = st.term
