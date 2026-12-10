-- move surrogate keys to staging
--
-- Created 2026-12-10
--
-- These keys were sha256 hashes computed in Python, while dbt builds keys with
-- generate_surrogate_key (md5), so the same key computed in both places never matched.
-- They are now generated in dbt staging only:
-- - raw.deputies.deputy_key was sha256(id || load date), a snapshot row id that staging
--   already replaced with surrogate(term, id);
-- - raw.clubs.club_key -> stg_sejm__clubs, surrogate(term, club_id);
-- - derived.inquiry_duplicates.inquiry_author_key and inquiry_key -> stg_sejm__inquiry_duplicates.
--   inquiry_key was the raw interpellation_key / written_question_key, sha256(num|term),
--   which is the same for an interpellation and a written question with one number.
--
-- Keys used for upserts (interpellation_key, written_question_key, committee_sitting_key)
-- stay in raw: the IO manager's upsert takes a single key column.

ALTER TABLE raw.deputies DROP COLUMN deputy_key;
ALTER TABLE raw.clubs DROP COLUMN club_key;
ALTER TABLE derived.inquiry_duplicates DROP COLUMN inquiry_author_key;
ALTER TABLE derived.inquiry_duplicates DROP COLUMN inquiry_key;
