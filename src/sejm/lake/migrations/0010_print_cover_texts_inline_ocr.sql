-- derived.print_cover_texts reads scans itself; derived.print_ocr_pages dropped
--
-- Created 2026-12-13
--
-- OCR is no longer a step of its own (0009): the cover letter reading OCRs a page without a
-- text layer on the spot, so the text of a print comes from one asset and one table.
-- derived.print_cover_texts turns incremental - one row per print, upserted on
-- print_file_key, a file read once per content hash - and notes the OCR it used.
--
-- Both tables are rebuilt from the PDFs in the landing zone (a minute for term 10, OCR
-- included): rematerialize derived/print_cover_texts after this migration.

DROP TABLE derived.print_ocr_pages;
DROP TABLE derived.print_cover_texts;

CREATE TABLE derived.print_cover_texts (
    print_file_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    print_number VARCHAR NOT NULL,
    file_sha256 VARCHAR NOT NULL,
    page_count INTEGER,
    pages_read INTEGER,
    has_text_layer BOOLEAN,
    has_end_marker BOOLEAN,
    text_source VARCHAR,
    ocr_page_count INTEGER,
    ocr_engine VARCHAR,
    read_error VARCHAR,
    text VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.print_cover_texts.print_file_key IS 'raw.print_files.print_file_key, sha256 of term|print_number';
COMMENT ON COLUMN derived.print_cover_texts.file_sha256 IS 'raw.print_files.sha256 of the file read';
COMMENT ON COLUMN derived.print_cover_texts.has_text_layer IS
    'page 1 has a text layer; FALSE for a scan, read through OCR';
COMMENT ON COLUMN derived.print_cover_texts.has_end_marker IS
    'the "Tłoczono z polecenia" line closing the letter was found within the pages read';
COMMENT ON COLUMN derived.print_cover_texts.text_source IS
    'text_layer, ocr or mixed (pages of both); NULL when a page gave no text at all';
COMMENT ON COLUMN derived.print_cover_texts.ocr_page_count IS 'pages read through OCR';
COMMENT ON COLUMN derived.print_cover_texts.ocr_engine IS
    'Tesseract version, language and resolution of the OCR, e.g. tesseract 5.5.0 pol 300dpi; NULL without OCR';
COMMENT ON COLUMN derived.print_cover_texts.read_error IS
    'set when the file is missing from the landing zone, is not a readable PDF or OCR failed; retried on the next run';
COMMENT ON COLUMN derived.print_cover_texts.text IS
    'text of the pages read (text layer, or OCR for pages without one), line breaks kept; NULL when a page gave none';
