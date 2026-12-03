-- Members of committees and subcommittees over the whole term (raw.committees.members holds
-- only the current composition). One row per membership period: a deputy who left a
-- committee and rejoined it has a row per period.
CREATE TABLE raw.committees_members (
    term BIGINT NOT NULL,
    committee_code VARCHAR NOT NULL,
    id BIGINT NOT NULL,
    first_name VARCHAR,
    last_name VARCHAR,
    function VARCHAR,
    functions JSON,
    join_date DATE,
    leave_date DATE,
    mandate_expired DATE,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN raw.committees_members.committee_code IS
    'committee or subcommittee code, raw.committees.code or one of its sub_committees';
COMMENT ON COLUMN raw.committees_members.id IS 'deputy id';
COMMENT ON COLUMN raw.committees_members.function IS
    'current function in the committee; NULL once the membership period has ended';
COMMENT ON COLUMN raw.committees_members.functions IS
    'functions held within the period: [{appointmentDate, dismissalDate, functionType, name}]';
COMMENT ON COLUMN raw.committees_members.leave_date IS 'NULL while still a member';
COMMENT ON COLUMN raw.committees_members.mandate_expired IS
    'set when the membership ended because the deputy''s mandate expired';
