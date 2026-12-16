from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SEJM_API_POOL, DuckLakeResource, SejmApiResource
from sejm.ingestion.print_pdfs import download_print_files
from src.sejm.ingestion.prints import (
    fetch_prints,
    fetch_process_details,
    fetch_processes_list,
    process_details_schema,
)
from utils.hashing import to_sha256
from utils.polars_schema import from_json

WARSAW_TZ = ZoneInfo("Europe/Warsaw")


@dg.asset(
    kinds={"python", "polars"},
    name="prints",
    io_manager_key="lake_io_manager",
    group_name="legislation",
    key_prefix="raw",
    partitions_def=term_partition,
    metadata={"write_mode": "append"},
    pool=SEJM_API_POOL,
)
def prints(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
) -> pl.DataFrame:
    term = int(context.partition_key)
    prints = fetch_prints(sejm_api.client, term=term)
    return prints


@dg.asset(
    kinds={"python", "polars"},
    name="process_details",
    io_manager_key="lake_io_manager",
    group_name="legislation",
    key_prefix="raw",
    partitions_def=term_partition,
    # Incremental: only processes changed since the term's last load are fetched, so the
    # rows are appended (replace would drop the unchanged ones); stg_sejm__process_details
    # keeps the latest version of each process.
    metadata={"write_mode": "append", "allow_empty": True},
    pool=SEJM_API_POOL,
)
def process_details(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    term = int(context.partition_key)

    with lake.connect() as con:
        (last_modified,) = con.execute(
            "SELECT MAX(change_date) FROM raw.process_details WHERE term = $term",
            {"term": term},
        ).fetchall()[0]
    processes = fetch_processes_list(
        sejm_api.client, term=term, last_modified=last_modified
    )
    context.log.info(
        f"{processes.height} processes changed since {last_modified} in term {term}"
    )
    details = [
        fetch_process_details(sejm_api.client, term, process)
        for process in processes["number"].to_list()
    ]
    if not details:
        return from_json([], process_details_schema)
    return pl.concat(details, how="vertical")


# Columns of raw.print_files written by the asset; _loaded_at and _dagster_partition_key are
# added by the IO manager.
_PRINT_FILES_SCHEMA = pl.Schema(
    {
        "print_file_key": pl.String,
        "term": pl.Int64,
        "print_number": pl.String,
        "file_name": pl.String,
        "http_status": pl.Int16,
        "file_path": pl.String,
        "sha256": pl.String,
        "size_bytes": pl.Int64,
        "attempts": pl.Int32,
        "first_attempt_at": pl.Datetime(time_zone="Europe/Warsaw"),
        "last_attempt_at": pl.Datetime(time_zone="Europe/Warsaw"),
    }
)

# Prints of the term's deputies' bills and draft resolutions not fetched yet, or 404 last
# time. The file is <print>.pdf; a few prints only have a PDF merged with the author's
# corrections ("2530-wraz z 3 autopoprawkami.pdf"), which opens with the same letter.
_PRINTS_TO_FETCH_QUERY = """
WITH deputies_prints AS (
    SELECT DISTINCT trim(print) AS print_number
    FROM raw.bills
    WHERE
        term = $term
        AND applicant_type = 'DEPUTIES'
        AND submission_type IN ('BILL', 'DRAFT_RESOLUTION')
        AND print IS NOT NULL
),

latest_prints AS (
    SELECT DISTINCT ON (number)
        number AS print_number,
        from_json(attachments, '["VARCHAR"]') AS files
    FROM raw.prints
    WHERE term = $term
    ORDER BY number, _loaded_at DESC
),

files AS (
    SELECT
        d.print_number,
        CASE
            WHEN list_contains(p.files, d.print_number || '.pdf') THEN d.print_number || '.pdf'
            ELSE list_filter(p.files, lambda f: lower(f) LIKE '%.pdf')[1]
        END AS file_name
    FROM deputies_prints AS d
    INNER JOIN latest_prints AS p USING (print_number)
),

-- raw.print_files is a log of download attempts; the latest of a print is its state
latest_attempts AS (
    SELECT DISTINCT ON (print_number)
        print_number,
        http_status,
        attempts,
        first_attempt_at
    FROM raw.print_files
    WHERE term = $term
    ORDER BY print_number, _loaded_at DESC
)

SELECT
    f.print_number,
    f.file_name,
    c.attempts,
    c.first_attempt_at
FROM files AS f
LEFT JOIN latest_attempts AS c ON c.print_number = f.print_number
WHERE
    f.file_name IS NOT NULL
    AND (c.print_number IS NULL OR c.http_status = 404)
ORDER BY f.print_number
"""


@dg.asset(
    kinds={"python", "polars"},
    name="print_files",
    io_manager_key="lake_io_manager",
    group_name="legislation",
    key_prefix="raw",
    partitions_def=term_partition,
    # A log of download attempts: a row per attempt, never changed (see the docstring).
    metadata={"write_mode": "append", "allow_empty": True},
    # Only the tables have to be there - the prints to fetch are queried below.
    deps=[dg.AssetKey(["raw", "bills"]), prints],
    pool=SEJM_API_POOL,
)
def print_files(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    """PDF of the print of every deputies' bill and draft resolution, downloaded into the
    landing zone (data/landing) as it is; the table records where each file went. A print is
    downloaded once; one that answered 404 is tried again on the next run. Sequential, at the
    client's rate limit (the API allows about 60 requests a minute).

    Every attempt is appended as a row carrying the running state - attempts so far, first
    and this attempt's time - so the latest row of a print is its state."""
    term = int(context.partition_key)
    with lake.connect() as con:
        rows = con.sql(_PRINTS_TO_FETCH_QUERY, params={"term": term}).pl().to_dicts()
    context.log.info(f"{len(rows)} print PDFs to download")
    if not rows:
        return pl.DataFrame([], schema=_PRINT_FILES_SCHEMA)

    def log_progress(completed: int, total: int) -> None:
        context.log.info(f"Downloaded {completed}/{total} print PDFs")

    results = download_print_files(
        sejm_api.client,
        [(row["print_number"], row["file_name"]) for row in rows],
        term,
        on_progress=log_progress,
    )

    attempted_at = datetime.now(tz=WARSAW_TZ)
    output = [
        {
            "print_file_key": to_sha256(f"{term}|{row['print_number']}"),
            "term": term,
            "print_number": row["print_number"],
            "file_name": row["file_name"],
            "http_status": result.http_status,
            "file_path": result.file_path,
            "sha256": result.sha256,
            "size_bytes": result.size_bytes,
            "attempts": (row["attempts"] or 0) + 1,
            "first_attempt_at": row["first_attempt_at"] or attempted_at,
            "last_attempt_at": attempted_at,
        }
        for row, result in zip(rows, results, strict=True)
    ]
    df = pl.DataFrame(output, schema=_PRINT_FILES_SCHEMA)
    context.add_output_metadata(
        {
            "downloaded": int((df["http_status"] == 200).sum()),
            "not_found": int((df["http_status"] == 404).sum()),
            "megabytes": round(int(df["size_bytes"].sum()) / 1e6, 1),
        }
    )
    return df
