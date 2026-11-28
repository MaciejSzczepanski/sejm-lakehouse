-- Initial DuckLake schema: the raw and derived tables as they stood after alembic revisions
-- 0001-0007 of the Postgres warehouse.
--
-- Differences from the Postgres schema, forced by DuckLake:
-- - no primary keys, unique constraints or indexes: uniqueness is kept by the IO manager
--   (delete-then-insert per partition / per key, one transaction) and checked by dbt tests;
-- - no sequences, so the surrogate *_raw_id columns are gone (nothing read them);
-- - JSONB -> JSON, CHAR(64) -> VARCHAR.
--
-- Bookkeeping columns on every table: _loaded_at (set by the IO manager) and
-- _dagster_partition_key (the partition the row was written by).

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS derived;

-- raw -------------------------------------------------------------------------------------

CREATE TABLE raw.deputies (
    deputy_key VARCHAR,
    accusative_name VARCHAR,
    active BOOLEAN,
    birth_date VARCHAR,
    birth_location VARCHAR,
    club VARCHAR,
    district_name VARCHAR,
    district_num BIGINT,
    education_level VARCHAR,
    email VARCHAR,
    first_last_name VARCHAR,
    first_name VARCHAR,
    genitive_name VARCHAR,
    id BIGINT NOT NULL,
    last_first_name VARCHAR,
    last_name VARCHAR,
    number_of_votes BIGINT,
    profession VARCHAR,
    second_name VARCHAR,
    voivodeship VARCHAR,
    inactive_cause VARCHAR,
    waiver_desc VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    term BIGINT NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.sittings (
    dates JSON,
    number BIGINT,
    current BOOLEAN,
    title VARCHAR,
    term INTEGER,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.sitting_days (
    dates DATE,
    number BIGINT,
    current BOOLEAN,
    term INTEGER,
    partition_key VARCHAR NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.statements (
    date DATE,
    proceeding_num INTEGER,
    end_date_time TIMESTAMP,
    function VARCHAR,
    member_i_d BIGINT,
    name VARCHAR,
    num BIGINT,
    rapporteur BOOLEAN,
    secretary BOOLEAN,
    start_date_time TIMESTAMP,
    unspoken BOOLEAN,
    term INTEGER,
    link VARCHAR,
    text_raw VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    sitting BIGINT,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.voting_day (
    abstain BIGINT,
    against_all BIGINT,
    date TIMESTAMP,
    description VARCHAR,
    kind VARCHAR,
    links JSON,
    majority_type VARCHAR,
    majority_votes BIGINT,
    no BIGINT,
    not_participating BIGINT,
    present BIGINT,
    sitting BIGINT,
    sitting_day BIGINT,
    term BIGINT,
    title VARCHAR,
    topic VARCHAR,
    total_voted BIGINT,
    votes JSON,
    voting_number BIGINT,
    voting_options JSON,
    yes BIGINT,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.interpellations (
    interpellation_key VARCHAR NOT NULL,
    num BIGINT,
    term BIGINT,
    title VARCHAR,
    receipt_date DATE,
    sent_date DATE,
    last_modified TIMESTAMP,
    answer_delayed_days BIGINT,
    "from" JSON,
    "to" JSON,
    links JSON,
    recipient_details JSON,
    replies JSON,
    text_raw VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.written_questions (
    written_question_key VARCHAR NOT NULL,
    num BIGINT,
    term BIGINT,
    title VARCHAR,
    receipt_date DATE,
    sent_date DATE,
    last_modified TIMESTAMP,
    answer_delayed_days BIGINT,
    "from" JSON,
    "to" JSON,
    links JSON,
    recipient_details JSON,
    replies JSON,
    text_raw VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.bilateral_groups (
    id BIGINT NOT NULL,
    term BIGINT NOT NULL,
    name VARCHAR,
    eng_name VARCHAR,
    appointment_date DATE,
    members JSON,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.bilateral_groups.members IS
    'one member object: club, id, membershipEnd (null while still a member), membershipStart, name, senator, type';

CREATE TABLE raw.clubs (
    club_key VARCHAR NOT NULL,
    name_short VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    name VARCHAR,
    members_count BIGINT,
    members JSON,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

-- Members of each club across the whole term (clubs/{club}/members), one row per function
-- held in the club; functions is NULL for a member who held none. Dates stay text, as the
-- ingestion schema reads them from the API.
CREATE TABLE raw.clubs_members (
    club_id VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    id BIGINT NOT NULL,
    first_name VARCHAR,
    last_name VARCHAR,
    function VARCHAR,
    functions JSON,
    join_date VARCHAR,
    leave_date VARCHAR,
    mandate_expired VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.clubs_members.club_id IS 'club short name, raw.clubs.name_short';
COMMENT ON COLUMN raw.clubs_members.id IS 'deputy id';
COMMENT ON COLUMN raw.clubs_members.function IS 'current function in the club';
COMMENT ON COLUMN raw.clubs_members.functions IS
    'one function object: appointmentDate, dismissalDate, functionType, name';
COMMENT ON COLUMN raw.clubs_members.leave_date IS 'NULL while still a member';

CREATE TABLE raw.committees (
    code VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    name VARCHAR,
    name_genitive VARCHAR,
    type VARCHAR,
    scope VARCHAR,
    phone VARCHAR,
    appointment_date DATE,
    composition_date DATE,
    members JSON,
    sub_committees JSON,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.prints (
    term BIGINT NOT NULL,
    number VARCHAR NOT NULL,
    title VARCHAR,
    change_date TIMESTAMP,
    delivery_date DATE,
    document_date DATE,
    attachments JSON,
    process_print JSON,
    additional_prints JSON,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

CREATE TABLE raw.committees_sittings (
    committee_sitting_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    code VARCHAR NOT NULL,
    num BIGINT NOT NULL,
    date DATE,
    start_date_time TIMESTAMP,
    end_date_time TIMESTAMP,
    agenda VARCHAR,
    closed BOOLEAN,
    remote BOOLEAN,
    room VARCHAR,
    city VARCHAR,
    status VARCHAR,
    comments VARCHAR,
    notes VARCHAR,
    joint_with JSON,
    video JSON,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

-- One row per committee sitting holding the outcome of the latest attempt to fetch its HTML
-- record; the API answers 404 until it publishes the record, days or weeks after the sitting.
-- committee_sitting_key is sha256 of "code|num|term", as in raw.committees_sittings.
CREATE TABLE raw.committee_sitting_html (
    committee_sitting_key VARCHAR NOT NULL,
    html VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR,
    term BIGINT NOT NULL,
    code VARCHAR NOT NULL,
    num BIGINT NOT NULL,
    http_status SMALLINT NOT NULL,
    attempts INTEGER NOT NULL,
    first_attempt_at TIMESTAMPTZ NOT NULL,
    last_attempt_at TIMESTAMPTZ NOT NULL
);
COMMENT ON COLUMN raw.committee_sitting_html.html IS
    'NULL until the API publishes the record (http_status 404)';
COMMENT ON COLUMN raw.committee_sitting_html.http_status IS
    'status of the latest attempt: 200, or 404 while not published yet';
COMMENT ON COLUMN raw.committee_sitting_html.attempts IS 'number of fetch attempts so far';

CREATE TABLE raw.process_details (
    term BIGINT NOT NULL,
    number VARCHAR NOT NULL,
    title VARCHAR,
    title_final VARCHAR,
    description VARCHAR,
    comments VARCHAR,
    document_type VARCHAR,
    document_type_enum VARCHAR,
    urgency_status VARCHAR,
    ue VARCHAR,
    eli VARCHAR,
    address VARCHAR,
    display_address VARCHAR,
    rcl_link VARCHAR,
    rcl_num VARCHAR,
    legislative_committee BOOLEAN,
    passed BOOLEAN,
    principle_of_subsidiarity BOOLEAN,
    shorten_procedure BOOLEAN,
    change_date TIMESTAMP,
    closure_date DATE,
    document_date DATE,
    process_start_date DATE,
    web_generated_date TIMESTAMP,
    links JSON,
    stages JSON,
    prints_considered_jointly JSON,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);

-- derived ---------------------------------------------------------------------------------

CREATE TABLE derived.inquiry_duplicates (
    inquiry_author_key VARCHAR NOT NULL,
    inquiry_key VARCHAR NOT NULL,
    kind VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    num BIGINT NOT NULL,
    deputy_id BIGINT NOT NULL,
    receipt_date DATE,
    title VARCHAR,
    authors_count INTEGER,
    has_text BOOLEAN NOT NULL,
    cluster_size INTEGER NOT NULL,
    original_num BIGINT NOT NULL,
    is_duplicate BOOLEAN NOT NULL,
    edit_words INTEGER,
    max_similarity DOUBLE,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.inquiry_duplicates.edit_words IS
    'words changed relative to original_num (distinct edits); NULL for originals';

-- Committee sitting records (raw.committee_sitting_html) parsed into a header and speaker
-- turns. A joint sitting of several committees has one record, returned identically for each
-- of them, so utterances hang off transcript_key and are stored once per record.
CREATE TABLE derived.committee_sitting_transcripts (
    committee_sitting_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    code VARCHAR NOT NULL,
    num BIGINT NOT NULL,
    transcript_key VARCHAR NOT NULL,
    committees JSON,
    listed_speakers JSON,
    header_text VARCHAR,
    utterances_count INTEGER NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.committee_sitting_transcripts.transcript_key IS
    'sha256 of the record HTML; shared by the committee sittings of a joint sitting';
COMMENT ON COLUMN derived.committee_sitting_transcripts.committees IS
    'committees of the record: [{name, sitting_num}]';
COMMENT ON COLUMN derived.committee_sitting_transcripts.listed_speakers IS
    'speaker list at the top of the record, labels as published';
COMMENT ON COLUMN derived.committee_sitting_transcripts.header_text IS
    'text before the first speaker: chair, agenda, attendees';

CREATE TABLE derived.committee_utterances (
    utterance_key VARCHAR NOT NULL,
    transcript_key VARCHAR NOT NULL,
    term BIGINT NOT NULL,
    seq INTEGER NOT NULL,
    speaker_label VARCHAR NOT NULL,
    speaker_type VARCHAR NOT NULL,
    is_presiding BOOLEAN NOT NULL,
    deputy_name VARCHAR,
    club VARCHAR,
    outside_committee BOOLEAN NOT NULL,
    government_function VARCHAR,
    text VARCHAR,
    char_count INTEGER NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.committee_utterances.utterance_key IS 'sha256 of transcript_key|seq';
COMMENT ON COLUMN derived.committee_utterances.transcript_key IS
    'sha256 of the record HTML; shared by the committee sittings of a joint sitting';
COMMENT ON COLUMN derived.committee_utterances.seq IS 'order of the turn in the record, from 1';
COMMENT ON COLUMN derived.committee_utterances.speaker_label IS
    'label as published, without the colon';
COMMENT ON COLUMN derived.committee_utterances.speaker_type IS
    'deputy, government, sejm_presidium, witness, legislator, senator, unidentified or other';
COMMENT ON COLUMN derived.committee_utterances.is_presiding IS
    'Przewodniczący/Przewodnicząca poseł - chairs the sitting';
COMMENT ON COLUMN derived.committee_utterances.deputy_name IS
    'name from a deputy or Sejm presidium label';
COMMENT ON COLUMN derived.committee_utterances.club IS
    'club from the label, as published (not normalized)';
COMMENT ON COLUMN derived.committee_utterances.outside_committee IS
    'label says ''spoza składu'' (Komisji/podkomisji)';
COMMENT ON COLUMN derived.committee_utterances.government_function IS
    'title of a government speaker: premier, wicepremier, minister, sekretarz stanu, podsekretarz stanu, pełnomocnik rządu, or for ministry/KPRM civil servants dyrektor, zastępca dyrektora, naczelnik, pracownik ministerstwa; NULL outside the government';
