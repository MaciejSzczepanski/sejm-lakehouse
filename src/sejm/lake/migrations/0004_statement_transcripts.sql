-- derived.statement_transcripts, derived.statement_utterances and
-- derived.statement_interjections
--
-- Created 2026-12-07
--
-- Statements of Sejm sittings (raw.statements.text_raw, HTML) parsed into the agenda item and
-- speaker turns, like the committee records (derived.committee_sitting_transcripts and
-- derived.committee_utterances), and the transcriber's notes inside the turns (heckling,
-- applause, the bell, procedural notes) taken out as interjections. Keyed by the statement's
-- term, sitting, date and num, as in raw.statements (sitting = proceeding_num); one partition
-- per sitting day.

CREATE TABLE derived.statement_transcripts (
    term BIGINT NOT NULL,
    sitting BIGINT NOT NULL,
    date DATE NOT NULL,
    num BIGINT NOT NULL,
    agenda_items BIGINT[],
    agenda_title VARCHAR,
    speaker_label VARCHAR,
    header_text VARCHAR,
    utterances_count INTEGER NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.statement_transcripts.sitting IS 'raw.statements.proceeding_num';
COMMENT ON COLUMN derived.statement_transcripts.num IS
    'statement number within the sitting day; 0 is the record of the presiding officers';
COMMENT ON COLUMN derived.statement_transcripts.agenda_items IS
    'numbers of the agenda items the statement is under: [22] or [22, 23]; [] if none';
COMMENT ON COLUMN derived.statement_transcripts.agenda_title IS
    'title of the agenda item(s) as published';
COMMENT ON COLUMN derived.statement_transcripts.speaker_label IS
    'speaker heading of the statement without the colon; NULL for statement 0';
COMMENT ON COLUMN derived.statement_transcripts.header_text IS
    'text before the first turn (statement 0: resumption of the sitting, who presides)';

CREATE TABLE derived.statement_utterances (
    term BIGINT NOT NULL,
    sitting BIGINT NOT NULL,
    date DATE NOT NULL,
    num BIGINT NOT NULL,
    seq INTEGER NOT NULL,
    is_statement_speaker BOOLEAN NOT NULL,
    speaker_label VARCHAR NOT NULL,
    speaker_type VARCHAR NOT NULL,
    speaker_name VARCHAR,
    is_rapporteur BOOLEAN NOT NULL,
    is_secretary BOOLEAN NOT NULL,
    is_unspoken BOOLEAN NOT NULL,
    government_function VARCHAR,
    text VARCHAR,
    char_count INTEGER NOT NULL,
    speech_text VARCHAR,
    speech_char_count INTEGER NOT NULL,
    interjections_count INTEGER NOT NULL,
    statement_links BIGINT[],
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.statement_utterances.seq IS 'order of the turn in the statement, from 1';
COMMENT ON COLUMN derived.statement_utterances.is_statement_speaker IS
    'turn of the statement''s own speaker (its heading), not a woven-in turn of the presiding marshal or another speaker; false throughout statement 0';
COMMENT ON COLUMN derived.statement_utterances.speaker_label IS
    'label as published, without the colon';
COMMENT ON COLUMN derived.statement_utterances.speaker_type IS
    'deputy, sejm_presidium, government or other';
COMMENT ON COLUMN derived.statement_utterances.speaker_name IS
    'name from a deputy or Sejm presidium label; NULL for the bare "Marszałek"';
COMMENT ON COLUMN derived.statement_utterances.is_rapporteur IS 'Poseł Sprawozdawca';
COMMENT ON COLUMN derived.statement_utterances.is_secretary IS 'Sekretarz Poseł';
COMMENT ON COLUMN derived.statement_utterances.is_unspoken IS
    'label marked "(tekst niewygłoszony)" - handed in, not delivered';
COMMENT ON COLUMN derived.statement_utterances.government_function IS
    'title of a government speaker: premier, wicepremier, minister, sekretarz stanu, podsekretarz stanu, pełnomocnik rządu; NULL outside the government';
COMMENT ON COLUMN derived.statement_utterances.text IS
    'one line per paragraph; transcriber''s notes in parentheses kept';
COMMENT ON COLUMN derived.statement_utterances.speech_text IS
    'text without the notes taken out as derived.statement_interjections - the speaker''s own words';
COMMENT ON COLUMN derived.statement_utterances.interjections_count IS
    'notes taken out of the turn (rows of derived.statement_interjections)';
COMMENT ON COLUMN derived.statement_utterances.statement_links IS
    'statement 0 only: numbers of the statements linked after the turn, in order - the presiding officer giving the floor; [] elsewhere and for links to unspoken texts';

CREATE TABLE derived.statement_interjections (
    term BIGINT NOT NULL,
    sitting BIGINT NOT NULL,
    date DATE NOT NULL,
    num BIGINT NOT NULL,
    seq INTEGER NOT NULL,
    interjection_seq INTEGER NOT NULL,
    char_offset INTEGER NOT NULL,
    kind VARCHAR NOT NULL,
    event_types VARCHAR[],
    note_text VARCHAR NOT NULL,
    speaker_label VARCHAR,
    speaker_type VARCHAR,
    speaker_name VARCHAR,
    government_function VARCHAR,
    content VARCHAR,
    _loaded_at TIMESTAMPTZ NOT NULL,
    _dagster_partition_key VARCHAR
);
COMMENT ON COLUMN derived.statement_interjections.seq IS
    'turn the note is in (derived.statement_utterances.seq)';
COMMENT ON COLUMN derived.statement_interjections.interjection_seq IS
    'order of the note in the turn, from 1';
COMMENT ON COLUMN derived.statement_interjections.char_offset IS
    'position of the opening parenthesis in derived.statement_utterances.text, from 0';
COMMENT ON COLUMN derived.statement_interjections.kind IS
    'verbal (someone speaks: "Poseł X: ..."), reaction (of the room: "Oklaski") or procedural ("Przewodnictwo w obradach obejmuje ...")';
COMMENT ON COLUMN derived.statement_interjections.event_types IS
    'tags: reactions - applause, bell, noise, commotion, laughter, off_microphone, desk_banging, standing, silence, walkout, chanting, other; procedural - chair_change, chair_info, microphone_off, microphone_on, gavel, break, resumption, opening, closing, ceremony, roll_call, presentation; verbal - chanting, recording (a recording played) or none';
COMMENT ON COLUMN derived.statement_interjections.note_text IS 'text inside the parentheses';
COMMENT ON COLUMN derived.statement_interjections.speaker_label IS
    'verbal only: who spoke, as written before the colon';
COMMENT ON COLUMN derived.statement_interjections.speaker_type IS
    'verbal only: deputy, sejm_presidium, government, audience (the room, the gallery, a group of deputies) or other';
COMMENT ON COLUMN derived.statement_interjections.content IS 'verbal only: what was said';
