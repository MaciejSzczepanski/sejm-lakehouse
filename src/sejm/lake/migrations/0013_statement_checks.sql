-- raw.statement_checks
--
-- Created 2026-12-16
--
-- A sitting day's transcript is published some time after the day, and the API doesn't say
-- when: until then it lists no statements. This is a log of the daily checks, a row per
-- check of a day; the latest row of a day against its rows in raw.statements tells whether
-- the day is loaded (stg_sejm__sitting_days.are_statements_loaded).

CREATE TABLE raw.statement_checks (
    sitting_day_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    statements_count BIGINT NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.statement_checks.sitting_day_key IS
    'raw.sitting_days.partition_key, the partition of raw.statements';
COMMENT ON COLUMN raw.statement_checks.statements_count IS
    'statements the API listed for the day; 0 while the transcript is not published';
COMMENT ON COLUMN raw.statement_checks._loaded_at IS 'when the day was checked';
