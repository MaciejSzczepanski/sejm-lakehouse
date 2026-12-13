-- raw.print_files, derived.print_cover_texts
--
-- Created 2026-12-13
--
-- PDFs of the prints of deputies' bills and draft resolutions, kept as downloaded in the
-- landing zone (data/landing, src/utils/landing.py), and the cover letters read from them.
--
-- raw.print_files: one row per print, upserted on print_file_key - a print is downloaded
-- once, a 404 is retried on later runs. file_path is relative to the landing root.
--
-- derived.print_cover_texts: the text of the PDF's first page(s), up to "Tłoczono z polecenia
-- Marszałka Sejmu", where the deputies who submit it sign ("(-) Name Surname; ..."). One
-- partition per term, reparsed from the files on every run.

CREATE TABLE raw.print_files (
    print_file_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    print_number VARCHAR NOT NULL,
    file_name VARCHAR NOT NULL,
    http_status SMALLINT NOT NULL,
    file_path VARCHAR,
    sha256 VARCHAR,
    size_bytes BIGINT,
    attempts INTEGER NOT NULL,
    first_attempt_at TIMESTAMPTZ NOT NULL,
    last_attempt_at TIMESTAMPTZ NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.print_files.print_file_key IS 'sha256 of term|print_number';
COMMENT ON COLUMN raw.print_files.file_name IS
    'PDF attachment fetched: <print>.pdf, else the first PDF attachment (e.g. with corrections)';
COMMENT ON COLUMN raw.print_files.http_status IS
    'status of the latest attempt: 200, or 404 while the file is not there';
COMMENT ON COLUMN raw.print_files.file_path IS
    'path under the landing root (sejm/prints/term<N>/<print>/<file>); NULL on 404';
COMMENT ON COLUMN raw.print_files.sha256 IS 'sha256 of the file content';

CREATE TABLE derived.print_cover_texts (
    term BIGINT NOT NULL,
    print_number VARCHAR NOT NULL,
    file_sha256 VARCHAR NOT NULL,
    page_count INTEGER,
    pages_read INTEGER,
    has_text_layer BOOLEAN,
    has_end_marker BOOLEAN,
    read_error VARCHAR,
    text VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.print_cover_texts.file_sha256 IS 'raw.print_files.sha256 of the file read';
COMMENT ON COLUMN derived.print_cover_texts.has_text_layer IS
    'FALSE for a scan (page 1 without text): text is NULL, OCR needed';
COMMENT ON COLUMN derived.print_cover_texts.has_end_marker IS
    'the "Tłoczono z polecenia" line closing the letter was found within the pages read';
COMMENT ON COLUMN derived.print_cover_texts.read_error IS
    'set when the file is missing from the landing zone or is not a readable PDF';
COMMENT ON COLUMN derived.print_cover_texts.text IS
    'text of the pages read, as extracted (line breaks kept); NULL without a text layer';
