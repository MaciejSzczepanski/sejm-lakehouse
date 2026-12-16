-- fields the API served and the ingestion left out
--
-- Created 2026-12-15
--
-- Found by comparing the API's answers (terms 9 and 10) with the schemas in sejm.ingestion.
-- Rows loaded before this migration have NULL in the new columns. A new load of the term fills
-- them in where it replaces the partition (sittings, committees, committees_sittings);
-- process_details loads only the processes changed since the last time, and the earlier daily
-- snapshots in deputies stay as they are.
--
-- Fields added inside the JSON columns need no change here: committees_sittings.video got
-- subcommittee, committees.members mandateExpired, bilateral_groups.members mandateEnd,
-- prints.additional_prints additionalPrints, process_details.stages otherDocuments and
-- continuedOn, and in children otherDocuments, remarks and comment.

ALTER TABLE raw.deputies ADD COLUMN oath_date DATE;
ALTER TABLE raw.deputies ADD COLUMN mandate_expiry_date DATE;
COMMENT ON COLUMN raw.deputies.mandate_expiry_date IS
    'NULL while the mandate lasts; the reason is in inactive_cause and waiver_desc';

ALTER TABLE raw.sittings ADD COLUMN agenda VARCHAR;
ALTER TABLE raw.sittings ADD COLUMN schedule VARCHAR;
ALTER TABLE raw.sittings ADD COLUMN current_affairs VARCHAR;
ALTER TABLE raw.sittings ADD COLUMN votings VARCHAR;
COMMENT ON COLUMN raw.sittings.agenda IS 'HTML';
COMMENT ON COLUMN raw.sittings.schedule IS 'HTML; only while the sitting is coming or on';
COMMENT ON COLUMN raw.sittings.current_affairs IS
    'HTML; only while the sitting is coming or on';
COMMENT ON COLUMN raw.sittings.votings IS
    'HTML, the planned votings; only while the sitting is coming or on';

ALTER TABLE raw.committees ADD COLUMN dismissal_date DATE;
COMMENT ON COLUMN raw.committees.dismissal_date IS 'NULL while the committee exists';

ALTER TABLE raw.committees_sittings ADD COLUMN audio VARCHAR;
COMMENT ON COLUMN raw.committees_sittings.audio IS 'URL of an mp3; rare, video has the rest';

ALTER TABLE raw.process_details ADD COLUMN other_documents JSON;
COMMENT ON COLUMN raw.process_details.other_documents IS
    'corrections to the print: [{number, registeredDate, documentDate, title}]';

COMMENT ON COLUMN raw.bilateral_groups.members IS
    'one member object: club, id, mandateEnd (the mandate expired during the term), membershipEnd (null while still a member), membershipStart, name, senator, type';
