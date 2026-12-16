import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import DuckLakeResource
from sejm.derived.print_cover_texts import build_cover_texts
from sejm.derived.print_ocr import TesseractOcr


class PrintCoverConfig(dg.Config):
    # pages read at most when looking for the end of the cover letter
    max_pages: int = 3
    # read every file of the term again, not only new ones - after a change in the reading
    # or a new Tesseract
    reread_all: bool = False


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="derived",
    group_name="legislation",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    metadata={"write_mode": "append"},
    deps=[dg.AssetKey(["raw", "print_files"])],
)
def print_cover_texts(
    context: dg.AssetExecutionContext,
    config: PrintCoverConfig,
    lake: DuckLakeResource,
) -> pl.DataFrame | None:
    """Cover letters of the prints of deputies' bills and draft resolutions, read from the
    PDFs in the landing zone (raw.print_files): the text of the first page(s), where the
    submitting deputies sign. A page with a text layer is read from it, a scanned one is
    OCR-ed (Tesseract, Polish); text_source says which. No API calls.

    Incremental, appended: a run reads the files not read yet, those downloaded again
    (another sha256) and those that failed (read_error, retried); reread_all reads the whole
    term. Each read adds a row, the latest row of a print is its current reading."""
    term = int(context.partition_key)
    ocr = TesseractOcr()
    with lake.connect() as con:
        files = con.sql(
            """
-- both tables are appended: the latest download attempt and the latest reading of a print
WITH files AS (
    SELECT DISTINCT ON (print_file_key)
        print_file_key,
        term,
        print_number,
        file_path,
        sha256,
        http_status
    FROM raw.print_files
    WHERE term = $term
    ORDER BY print_file_key, _loaded_at DESC
),

covers AS (
    SELECT DISTINCT ON (print_file_key)
        print_file_key,
        file_sha256,
        read_error
    FROM derived.print_cover_texts
    WHERE term = $term
    ORDER BY print_file_key, _loaded_at DESC
)

SELECT f.print_file_key, f.term, f.print_number, f.file_path, f.sha256
FROM files AS f
LEFT JOIN covers AS c ON f.print_file_key = c.print_file_key
WHERE
    f.http_status = 200
    AND (
        $reread_all
        OR c.print_file_key IS NULL
        OR c.file_sha256 <> f.sha256
        OR c.read_error IS NOT NULL
    )
""",
            params={"term": term, "reread_all": config.reread_all},
        ).pl()
    context.log.info(
        f"{files.height} print PDFs to read for term {term} ({ocr.engine})"
    )
    if files.is_empty():
        context.add_output_metadata({"read": 0})
        return None

    result = build_cover_texts(
        files, ocr=ocr, ocr_engine=ocr.engine, max_pages=config.max_pages
    )
    without_text = result.filter(
        pl.col("text").is_null() & pl.col("read_error").is_null()
    ).height
    errors = result.filter(pl.col("read_error").is_not_null()).height
    if without_text:
        context.log.warning(f"{without_text} print PDFs with a page left without text")
    if errors:
        context.log.warning(
            f"{errors} print PDFs missing, not readable or failing OCR - retried next run"
        )
    context.add_output_metadata(
        {
            "read": result.height,
            "from_ocr": int(result["text_source"].is_in(["ocr", "mixed"]).sum()),
            "pages_ocred": int(result["ocr_page_count"].sum() or 0),
            "without_text": without_text,
            "without_end_marker": int(result["has_end_marker"].not_().sum()),
            "read_errors": errors,
            "ocr_engine": ocr.engine,
        }
    )
    return result
