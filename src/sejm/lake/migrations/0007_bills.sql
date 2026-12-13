-- raw.bills
--
-- Created 2026-12-11
--
-- Bills and draft resolutions submitted to the Sejm (api: term{N}/bills), one row per
-- submission. One partition per term, replaced on every run: the API serves only the current
-- state (status, withdrawal, public consultation).

CREATE TABLE raw.bills (
    term BIGINT NOT NULL,
    number VARCHAR NOT NULL,
    print VARCHAR,
    title VARCHAR,
    description VARCHAR,
    applicant_type VARCHAR,
    submission_type VARCHAR,
    status VARCHAR,
    date_of_receipt DATE,
    withdrawn_date DATE,
    eu_related BOOLEAN,
    public_consultation BOOLEAN,
    public_consultation_start_date DATE,
    public_consultation_end_date DATE,
    consultation_results BOOLEAN,
    senders_number VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.bills.number IS
    'internal Sejm document number as published, untrimmed (some carry stray spaces)';
COMMENT ON COLUMN raw.bills.print IS 'Sejm print number, once the submission has one';
COMMENT ON COLUMN raw.bills.senders_number IS 'number given by the sender, e.g. KPRM';
