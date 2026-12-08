-- Incremental by whole sitting days, see macros/unprocessed_sitting_days.sql. Every row
-- depends only on its own voting (the party lines are computed per voting), so the rows
-- of new sitting days can be built without touching the rest. sitting_day_key and loaded_at
-- are kept for that bookkeeping only (macros/unprocessed_sitting_days.sql reads them from
-- {{ this }}), not for analysis.
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='sitting_day_key',
    on_schema_change='fail'
) }}

WITH
deputy_voting AS (
    SELECT
        dv.deputy_key,
        dv.deputy_id,
        dv.voting_key,
        dv.vote,
        dv.club AS deputy_club,
        dv.sitting_day_key,
        dv.loaded_at
    FROM {{ ref("sejm", "int_sejm__deputy_voting") }} AS dv
    WHERE
        TRUE
        {{ unprocessed_sitting_days('dv') }}
),

dates AS (
    SELECT
        date,
        year,
        month,
        day,
        day_of_week,
        day_name
    FROM {{ ref("sejm", "int__dates") }}
),

votings AS (
    SELECT
        v.voting_key,
        v.term,
        v.sitting_number,
        v.sitting_day_number,
        v.voting_number,
        v.voted_at,
        v.voted_date,
        v.majority_type,
        v.voting_kind,
        v.title,
        v.description,
        v.topic,
        {{ date_columns('d', 'voting') | indent(4) }}

    FROM {{ ref("sejm", "int_sejm__votings") }} AS v
    LEFT JOIN dates AS d ON v.voted_date = d.date
),


party_line AS (
    SELECT
        voting_key,
        club,
        voting_fraction,
        voting_fraction_wo_absent,
        voting_line_majority,
        voting_line_majority_wo_absent,
        voting_line_most_votes,
        voting_line_most_votes_wo_absent
    FROM {{ ref("sejm", "int_sejm__parties_voting_line") }}
)

-- the key first and the incremental bookkeeping last, hence the noqa
SELECT  -- noqa: ST06
    -- grain: (voting, deputy, club whose line the vote is compared with)
    {{ dbt_utils.generate_surrogate_key(['dv.voting_key', 'dv.deputy_key', 'pl.club']) }}
        AS deputy_voting_club_key,
    dv.deputy_id,
    dv.deputy_club,
    dv.vote,
    pl.club AS voting_club,
    pl.voting_fraction,
    pl.voting_fraction_wo_absent,
    pl.voting_line_majority,
    pl.voting_line_majority_wo_absent,
    pl.voting_line_most_votes,
    pl.voting_line_most_votes_wo_absent,
    v.term,
    v.sitting_number,
    v.sitting_day_number,
    v.voting_number,
    v.voted_at,
    v.voted_date,
    v.majority_type,
    v.voting_kind,
    v.title,
    v.description,
    v.topic,
    v.voting_year,
    v.voting_month,
    v.voting_day_of_month,
    v.voting_day_of_week,
    v.voting_day_name,
    COALESCE(pl.voting_line_majority = dv.vote, FALSE) AS is_majority_line,
    COALESCE(pl.voting_line_majority_wo_absent = dv.vote, FALSE) AS is_majority_line_wo_absent,
    COALESCE(pl.voting_line_most_votes = dv.vote, FALSE) AS is_most_votes_line,
    COALESCE(pl.voting_line_most_votes_wo_absent = dv.vote, FALSE) AS is_most_votes_line_wo_absent,
    -- incremental bookkeeping (see the header)
    dv.sitting_day_key,
    dv.loaded_at
FROM deputy_voting AS dv
INNER JOIN party_line AS pl
    ON
        dv.voting_key = pl.voting_key
        -- AND dv.deputy_club = pl.club
LEFT JOIN votings AS v ON dv.voting_key = v.voting_key
