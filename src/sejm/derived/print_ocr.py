"""OCR of the pages of Sejm prints that have no text layer (scanned cover letters).

The page is rendered with pdfium and read by Tesseract (the `tesseract` binary with the Polish
model, `tesseract-ocr-pol`; installed in the code-server image). sejm.derived.print_cover_texts
calls it for each page of the cover letter that has no text layer.
"""

import io
import shutil
import subprocess

import pypdfium2 as pdfium

OCR_LANG = "pol"
OCR_DPI = 300


class TesseractMissing(RuntimeError):
    pass


class OcrFailed(RuntimeError):
    """A page that could not be rendered or read (the file is kept for the next run)."""


def tesseract_version() -> str:
    """First line of `tesseract --version`, e.g. "tesseract 5.5.0"; raises TesseractMissing
    when the binary is not installed."""
    if shutil.which("tesseract") is None:
        raise TesseractMissing(
            "tesseract not found - install tesseract-ocr and tesseract-ocr-pol"
        )
    result = subprocess.run(
        ["tesseract", "--version"], capture_output=True, text=True, check=True
    )
    return (result.stdout or result.stderr).splitlines()[0].strip()


def ocr_page(
    content: bytes, page_index: int, lang: str = OCR_LANG, dpi: int = OCR_DPI
) -> str:
    """OCR text of one page (0-based) of a PDF; raises OcrFailed when the page does not
    render or Tesseract fails on it."""
    try:
        pdf = pdfium.PdfDocument(content)
        try:
            image = pdf[page_index].render(scale=dpi / 72, grayscale=True).to_pil()
        finally:
            pdf.close()
    except pdfium.PdfiumError as exc:
        raise OcrFailed(f"page {page_index + 1} does not render: {exc}") from exc
    png = io.BytesIO()
    image.save(png, format="PNG")
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", lang],
        input=png.getvalue(),
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise OcrFailed(
            f"tesseract failed on page {page_index + 1}: "
            f"{result.stderr.decode('utf-8', 'replace').strip()}"
        )
    return result.stdout.decode("utf-8")


class TesseractOcr:
    """OCR of a page of a PDF, ocr(content, page_index) -> text. Checks for the binary up
    front, so a missing Tesseract fails the run instead of leaving the scans without text;
    `engine` names the version for the rows it reads."""

    def __init__(self, lang: str = OCR_LANG, dpi: int = OCR_DPI):
        self.lang = lang
        self.dpi = dpi
        self.engine = f"{tesseract_version()} {lang} {dpi}dpi"

    def __call__(self, content: bytes, page_index: int) -> str:
        return ocr_page(content, page_index, lang=self.lang, dpi=self.dpi)
