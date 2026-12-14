-- Cover letters of the prints of deputies' bills and draft resolutions, with the signatures
-- split out: one row per print raw.print_files has tried to download, with the letter read
-- from the file (derived.print_cover_texts).
--
-- The letter lists the submitting deputies as "(-) Name Surname; (-) Name Surname; ...",
-- wrapped over lines; a name broken at a hyphen ("Hennig-" / "Kloska") is joined back. The
-- list runs from the first "(-)" to "Tłoczono z polecenia" (or to the end of the text read).
-- Scanned letters come through OCR (text_source ocr / mixed), which leaves noise the same
-- rules then clean up: "(=)" or "(—)" for "(-)", stray marks between first name and surname
-- from justified lines ("Krzysztof _ Tuduj", "Marek . Gróbarczyk"), anything after the full
-- stop closing the list.
--
-- parse_status says why a print has no signatures: not_found (404), not_read (downloaded,
-- derived.print_cover_texts not run since), unreadable (missing from the landing zone, not a
-- PDF or OCR failed - retried on the next run), no_text (a page with no text even through
-- OCR), no_signatures (text without "(-)");
-- no_end_marker when signatures were found but the letter's last line was not, so the list
-- may be cut short.
with print_files as (
    select * from {{ source('raw', 'print_files') }}
),

cover_texts as (
    select * from {{ source('derived', 'print_cover_texts') }}
),

-- both tables are appended: a row per download attempt, a row per reading of the file; the
-- latest of each print is its state
files as (
    {{ dbt_utils.deduplicate('print_files', 'print_file_key', '_loaded_at desc') }}
),

covers as (
    {{ dbt_utils.deduplicate('cover_texts', 'print_file_key', '_loaded_at desc') }}
),

source as (
    select
        f.term,
        f.print_number,
        f.file_name,
        f.file_path,
        f.http_status,
        f.attempts,
        f.last_attempt_at,
        c.page_count,
        c.pages_read,
        c.has_text_layer,
        c.has_end_marker,
        c.text_source,
        c.ocr_engine,
        c.read_error,
        c.text,
        c._loaded_at,
        -- FALSE when the file was not read yet, or an older download of it was: the next run
        -- of derived.print_cover_texts catches up (no file on a 404, nothing to read)
        coalesce(c.file_sha256 = f.sha256, false) or f.sha256 is null as is_read_current
    from files as f
    left join covers as c
        on
            f.term = c.term
            and f.print_number = c.print_number
),

flattened as (
    select
        *,
        -- non-breaking spaces (chr 160) are common in the text layer, RE2's \s misses them;
        -- then lines broken at a hyphen are joined, OCR variants of "(-)" unified
        regexp_replace(
            regexp_replace(
                regexp_replace(replace(text, chr(160), ' '), '-[ \t]*\r?\n[ \t]*', '-', 'g'),
                '\(\s*[-=—–~_]\s*\)', '(-)', 'g'
            ),
            '\s+', ' ', 'g'
        ) as flat_text
    from source
),

signature_blocks as (
    select
        *,
        coalesce(
            nullif(regexp_extract(flat_text, '\(-\)(.*?)T[łl]oczono\s+z\s+po[lł]ecenia', 1), ''),
            regexp_extract(flat_text, '\(-\)(.*)$', 1)
        ) as signature_block
    from flattened
),

-- the words of each signature, those without a letter (OCR marks: "_", "'", "—") left out
signature_words as (
    select
        *,
        list_transform(
            string_split('(-)' || signature_block, '(-)'),
            lambda label: list_filter(
                string_split(trim(label), ' '),
                lambda word: regexp_matches(word, '\pL')
            )
        ) as label_words
    from signature_blocks
),

-- a name ends with the first word closing in punctuation (";" between names, "." after the
-- last, then anything else); marks around a word are dropped
parsed as (
    select
        *,
        list_filter(
            list_transform(
                label_words,
                lambda words: array_to_string(
                    list_transform(
                        words[1:coalesce(
                            list_position(
                                list_transform(
                                    words, lambda word: regexp_matches(word, '[.;:,][^\pL]*$')
                                ),
                                true
                            ),
                            len(words)
                        )],
                        lambda word: regexp_replace(word, '^[^\pL]+|[^\pL]+$', '', 'g')
                    ),
                    ' '
                )
            ),
            lambda label: label <> ''
        ) as signatory_labels
    from signature_words
)

select
    term,
    print_number,
    file_name,
    file_path,
    http_status,
    page_count,
    pages_read,
    has_text_layer,
    has_end_marker,
    text_source,
    ocr_engine,
    read_error,
    text as cover_text,
    signatory_labels,
    attempts as fetch_attempts,
    last_attempt_at as fetched_at,
    _loaded_at as read_at,
    len(signatory_labels) as signatories_count,
    case
        when http_status = 404 then 'not_found'
        when not is_read_current then 'not_read'
        when read_error is not null then 'unreadable'
        when text is null then 'no_text'
        when len(signatory_labels) = 0 or signatory_labels is null then 'no_signatures'
        when not has_end_marker then 'no_end_marker'
        else 'ok'
    end as parse_status
from parsed
