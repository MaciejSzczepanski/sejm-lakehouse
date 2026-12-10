-- derived.inquiry_texts
--
-- Created 2026-12-10
--
-- Plain text of interpellations and written questions (raw.*.text_raw, HTML) without the
-- header (number, recipient, title, authors, receipt date): a paragraph per line, list items
-- numbered as published. One row per inquiry with a body; one partition per term, both kinds
-- in it. derived.inquiry_duplicates compares these texts.

CREATE TABLE derived.inquiry_texts (
    kind VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    num BIGINT NOT NULL,
    text VARCHAR NOT NULL,
    char_count INTEGER NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.inquiry_texts.kind IS 'interpellation or written_question';
COMMENT ON COLUMN derived.inquiry_texts.text IS
    'body without its header, a paragraph per line, closing formula and signature included';
