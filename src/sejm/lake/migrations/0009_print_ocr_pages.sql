-- derived.print_ocr_pages, derived.print_cover_texts.text_source
--
-- Created 2026-12-13
--
-- OCR of the pages of print PDFs without a text layer (scanned cover letters), the step
-- between raw.print_files and derived.print_cover_texts: one row per OCR-ed page, upserted on
-- print_ocr_page_key. A file is OCR-ed once - keyed by its content hash, so a new download of
-- a print is OCR-ed again. derived.print_cover_texts reads a page without a text layer from
-- here and says which source its text came from.

CREATE TABLE derived.print_ocr_pages (
    print_ocr_page_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    print_number VARCHAR NOT NULL,
    file_sha256 VARCHAR NOT NULL,
    page_number INTEGER NOT NULL,
    text VARCHAR NOT NULL,
    ocr_engine VARCHAR NOT NULL,
    ocr_lang VARCHAR NOT NULL,
    dpi INTEGER NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.print_ocr_pages.print_ocr_page_key IS 'sha256 of file_sha256|page_number';
COMMENT ON COLUMN derived.print_ocr_pages.file_sha256 IS 'raw.print_files.sha256 of the file OCR-ed';
COMMENT ON COLUMN derived.print_ocr_pages.page_number IS '1-based';
COMMENT ON COLUMN derived.print_ocr_pages.ocr_engine IS 'tesseract --version, e.g. tesseract 5.5.0';

ALTER TABLE derived.print_cover_texts ADD COLUMN text_source VARCHAR;
COMMENT ON COLUMN derived.print_cover_texts.text_source IS
    'text_layer, ocr or mixed (pages of both); NULL when a page without a text layer has no OCR yet';
COMMENT ON COLUMN derived.print_cover_texts.text IS
    'text of the pages read (text layer, or OCR for pages without one), line breaks kept; NULL while a page lacks both';
