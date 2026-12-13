"""Cover letters of Sejm prints, read from their PDFs in the landing zone.

A deputies' bill or draft resolution opens with a letter to the Marshal signed by the
deputies who submit it - "(-) Name Surname; (-) Name Surname; ..." - ending with
"Tłoczono z polecenia Marszałka Sejmu". The letter usually fits on page 1; with many signatures
it can run onto the next page, so pages are read until that line (at most `max_pages`).

Most PDFs carry a text layer. Some letters are scans (the signed paper): a page without a text
layer is OCR-ed on the spot (sejm.derived.print_ocr), and from there on it is read the same
way - one reading for both, text_source says where the text came from. Splitting the signatures is left to dbt
(stg_sejm__print_cover_texts).
"""

import io
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

import polars as pl
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from sejm.derived.print_ocr import OcrFailed
from utils.landing import landing_path

logger = logging.getLogger(__name__)

# The last line of the cover letter ("Tłoczono z polecenia Marszałka Sejmu"); the text layer
# sometimes doubles the spaces, OCR may read "ł" for "l".
COVER_END_MARKER = re.compile(r"T[łl]oczono\s+z\s+po[lł]ecenia")
# A page whose text layer gives fewer characters than this has none (a scan gives 0); a
# continuation page of signatures can be short, so the bar is low.
MIN_PAGE_TEXT_CHARS = 20

COVER_TEXTS_SCHEMA = pl.Schema(
    {
        "print_file_key": pl.String,
        "term": pl.Int64,
        "print_number": pl.String,
        "file_sha256": pl.String,
        "page_count": pl.Int32,
        "pages_read": pl.Int32,
        "has_text_layer": pl.Boolean,
        "has_end_marker": pl.Boolean,
        "text_source": pl.String,
        "ocr_page_count": pl.Int32,
        "ocr_engine": pl.String,
        "read_error": pl.String,
        "text": pl.String,
    }
)

# Text of a page without a text layer of the document being read (0-based page index)
PageOcr = Callable[[int], str | None]
# OCR of a page of a PDF: (content, 0-based page index) -> text; sejm.derived.print_ocr
Ocr = Callable[[bytes, int], str]


@dataclass(frozen=True)
class CoverText:
    page_count: int
    pages_read: int
    # page 1 has a text layer (FALSE for a scan)
    has_text_layer: bool
    # True when the end-of-letter line was found within the pages read
    has_end_marker: bool
    # text_layer, ocr, or mixed (some pages each); None when a page read had no text at all
    text_source: str | None
    # pages read through OCR
    ocr_page_count: int
    text: str | None


def _starts_bill_text(page_text: str) -> bool:
    """The page after the letter starts the bill itself ("Projekt" over "USTAWA")."""
    return page_text.lstrip().startswith("Projekt")


def has_page_text(page_text: str | None) -> bool:
    return len((page_text or "").strip()) >= MIN_PAGE_TEXT_CHARS


def extract_cover_text(
    content: bytes, max_pages: int = 3, page_ocr: PageOcr | None = None
) -> CoverText:
    """Text of the cover letter of a print: pages from the first one up to the page with
    COVER_END_MARKER, stopping before a page that starts the bill text, at most max_pages.

    A page without a text layer takes its text from page_ocr; without OCR text for it, the
    reading stops there and the cover has no text (text_source None)."""
    reader = PdfReader(io.BytesIO(content))
    page_count = len(reader.pages)
    pages: list[str] = []
    sources: set[str] = set()
    has_end_marker = False
    ocr_page_count = 0
    missing_text = False
    has_text_layer = False
    for index, page in enumerate(reader.pages[:max_pages]):
        page_text = page.extract_text() or ""
        if index == 0:
            has_text_layer = has_page_text(page_text)
        if has_page_text(page_text):
            source = "text_layer"
        else:
            page_text = (page_ocr(index) if page_ocr else None) or ""
            source = "ocr"
            ocr_page_count += 1
            if not page_text.strip():
                missing_text = True
                break
        if pages and _starts_bill_text(page_text):
            break
        pages.append(page_text)
        sources.add(source)
        if COVER_END_MARKER.search(page_text):
            has_end_marker = True
            break

    text_source = None
    if pages and not missing_text:
        text_source = sources.pop() if len(sources) == 1 else "mixed"
    return CoverText(
        page_count=page_count,
        pages_read=len(pages),
        has_text_layer=has_text_layer,
        has_end_marker=has_end_marker,
        text_source=text_source,
        ocr_page_count=ocr_page_count,
        text="\n".join(pages) if text_source else None,
    )


def build_cover_texts(
    files: pl.DataFrame,
    ocr: Ocr | None = None,
    ocr_engine: str | None = None,
    max_pages: int = 3,
) -> pl.DataFrame:
    """Cover letters of the files in `files` (print_file_key, term, print_number, file_path,
    sha256), one row per file. Pages without a text layer are read with ocr (without it the
    cover of a scan has no text); ocr_engine is noted on the rows that used it. A file
    missing from the landing zone, not readable as a PDF or failing OCR gets read_error
    instead of the text."""
    root = landing_path()
    rows = []
    for file in files.iter_rows(named=True):
        row = {
            "print_file_key": file["print_file_key"],
            "term": file["term"],
            "print_number": file["print_number"],
            "file_sha256": file["sha256"],
        }
        path = root / file["file_path"]
        try:
            content = path.read_bytes()
            cover = extract_cover_text(
                content,
                max_pages=max_pages,
                page_ocr=(lambda index, c=content: ocr(c, index)) if ocr else None,
            )
        except FileNotFoundError:
            logger.warning(
                f"print {file['print_number']}: {path} missing from the landing zone"
            )
            rows.append({**row, "read_error": "file missing from the landing zone"})
            continue
        except PdfReadError as exc:
            logger.warning(
                f"print {file['print_number']}: {path} is not a readable PDF: {exc}"
            )
            rows.append({**row, "read_error": f"not a readable PDF: {exc}"})
            continue
        except OcrFailed as exc:
            logger.warning(f"print {file['print_number']}: OCR of {path} failed: {exc}")
            rows.append({**row, "read_error": f"OCR failed: {exc}"})
            continue
        rows.append(
            {
                **row,
                "page_count": cover.page_count,
                "pages_read": cover.pages_read,
                "has_text_layer": cover.has_text_layer,
                "has_end_marker": cover.has_end_marker,
                "text_source": cover.text_source,
                "ocr_page_count": cover.ocr_page_count,
                "ocr_engine": ocr_engine if cover.ocr_page_count else None,
                "text": cover.text,
            }
        )
    return pl.DataFrame(rows, schema=COVER_TEXTS_SCHEMA)
