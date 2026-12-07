-- rename raw.statements.member_i_d to member_id
--
-- Created 2026-12-05
--
-- member_i_d came from the old to_snake regex ("memberID" -> "member_i_d"), carried over
-- from the Postgres schema. The current one gives "member_id", so inserts by name failed.

ALTER TABLE raw.statements RENAME COLUMN member_i_d TO member_id;
