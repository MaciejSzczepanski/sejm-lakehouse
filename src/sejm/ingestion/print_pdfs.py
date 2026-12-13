"""PDFs of Sejm prints, downloaded into the landing zone as they are.

The files are kept so that reading them (sejm.derived.print_cover_texts) can change and rerun
without the API, which allows about 60 requests a minute. Downloads are sequential for the
same reason: the client's rate limit keeps to it.
"""

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import quote

from sejm.ingestion.client import SejmApiClient, SejmApiNotFound
from utils.landing import write_landing_file


def print_file_path(term: int, print_number: str, file_name: str) -> str:
    """Path of a print's file under the landing root."""
    safe_name = file_name.replace("/", "_")
    return f"sejm/prints/term{term}/{print_number}/{safe_name}"


@dataclass(frozen=True)
class PrintFile:
    """Result of downloading one print's file: http_status 200 with where it was written,
    or 404 with nothing."""

    http_status: int
    file_path: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None


def download_print_files(
    client: SejmApiClient,
    prints: Sequence[tuple[str, str]],
    term: int,
    progress_every: int = 25,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[PrintFile]:
    """Download the files of (print_number, file_name) one by one into the landing zone, in
    the order given. Each file is written as soon as it arrives and not held in memory."""
    results: list[PrintFile] = []
    total = len(prints)
    for done, (number, file_name) in enumerate(prints, start=1):
        endpoint = f"prints/{quote(number)}/{quote(file_name)}"
        try:
            response = client.fetch_data(endpoint, term=term)
        except SejmApiNotFound:
            results.append(PrintFile(http_status=404))
        else:
            content = response.content
            path = print_file_path(term, number, file_name)
            write_landing_file(path, content)
            results.append(
                PrintFile(
                    http_status=200,
                    file_path=path,
                    sha256=hashlib.sha256(content).hexdigest(),
                    size_bytes=len(content),
                )
            )
        if on_progress is not None and (done % progress_every == 0 or done == total):
            on_progress(done, total)
    return results
