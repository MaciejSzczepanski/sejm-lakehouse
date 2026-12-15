-- raw.interpellations gets the repeated interpellations (API field repeatedInterpellation)
--
-- Created 2026-12-15
--
-- The only field interpellations have and written questions don't, so raw.written_questions
-- stays as it is. It was dropped on ingestion until now: rows loaded before this migration
-- have NULL here, the same as an interpellation that was not repeated, until the column is
-- filled in from the API's listing.

ALTER TABLE raw.interpellations ADD COLUMN repeated_interpellation JSON;
COMMENT ON COLUMN raw.interpellations.repeated_interpellation IS
    'the author asked again, not satisfied with the answer: [{receiptDate, sentDate, lastModified, links, replies}]; NULL when not repeated';
COMMENT ON COLUMN raw.interpellations.sent_date IS
    'the API replaces it with the repeat''s once repeated; recipient_details.sent keeps the first one';
