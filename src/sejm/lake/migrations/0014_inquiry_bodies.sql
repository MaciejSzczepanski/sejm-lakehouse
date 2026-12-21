-- raw.inquiry_bodies: the texts of interpellations and written questions, on their own
--
-- Created 2026-12-21
--
-- raw.interpellations and raw.written_questions were appended a new version of an inquiry on
-- every change, its text included. A term's listing is now loaded whole and replaces the
-- previous one, as answerDelayedDays grows without a change of lastModified; a text doesn't
-- change, so it is fetched once and kept here.
--
-- The texts loaded so far are moved, not fetched again, and of the versions of an inquiry
-- only the latest stays: staging takes the tables as one row per inquiry from now on, also
-- before their next load.

CREATE TABLE raw.inquiry_bodies (
    kind VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    num BIGINT NOT NULL,
    body_html VARCHAR NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.inquiry_bodies.kind IS 'interpellation or written_question';
COMMENT ON COLUMN raw.inquiry_bodies.body_html IS
    'as first published; an inquiry without a row has no text in the API yet';

INSERT INTO raw.inquiry_bodies
SELECT 'interpellation', term, num, text_raw, _loaded_at, _dagster_partition_key
FROM raw.interpellations
WHERE text_raw IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY term, num ORDER BY last_modified DESC, _loaded_at DESC) = 1;

INSERT INTO raw.inquiry_bodies
SELECT 'written_question', term, num, text_raw, _loaded_at, _dagster_partition_key
FROM raw.written_questions
WHERE text_raw IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY term, num ORDER BY last_modified DESC, _loaded_at DESC) = 1;

DELETE FROM raw.interpellations AS i
WHERE EXISTS (
    SELECT 1 FROM raw.interpellations AS newer
    WHERE
        newer.term = i.term AND newer.num = i.num
        AND (newer.last_modified, newer._loaded_at) > (i.last_modified, i._loaded_at)
);

DELETE FROM raw.written_questions AS q
WHERE EXISTS (
    SELECT 1 FROM raw.written_questions AS newer
    WHERE
        newer.term = q.term AND newer.num = q.num
        AND (newer.last_modified, newer._loaded_at) > (q.last_modified, q._loaded_at)
);

ALTER TABLE raw.interpellations DROP COLUMN text_raw;
ALTER TABLE raw.written_questions DROP COLUMN text_raw;
