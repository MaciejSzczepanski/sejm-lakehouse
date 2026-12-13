"""The landing zone: source files kept as downloaded (PDFs of prints, ...), next to the lake.

Raw tables store paths relative to it, so the same row resolves on the host (data/landing in
the repo) and in the containers (LANDING_PATH, see docker-compose.yml). Files are written
once and never changed; a reprocessing step reads them instead of the API.
"""

import os
from pathlib import Path

LANDING_PATH_ENV_VAR = "LANDING_PATH"

_REPO_LANDING = Path(__file__).resolve().parents[2] / "data" / "landing"


def landing_path() -> Path:
    """Root of the landing zone: LANDING_PATH if set, else <repo>/data/landing."""
    value = os.environ.get(LANDING_PATH_ENV_VAR)
    return Path(value) if value else _REPO_LANDING


def write_landing_file(relative_path: str, content: bytes) -> Path:
    """Write a file under the landing root atomically (temp file + rename), so a crash never
    leaves a half-written file behind; creates the folders as needed."""
    target = landing_path() / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_bytes(content)
    tmp.replace(target)
    return target
