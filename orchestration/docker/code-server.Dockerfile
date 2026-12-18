FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# Tesseract with the Polish model: OCR of scanned print pages (sejm.derived.print_ocr).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-pol \
    && rm -rf /var/lib/apt/lists/*

# Install dependencies first (cached layer, independent of source changes). uv's download
# cache lives in a BuildKit cache mount, shared with the other images: a uv.lock change
# downloads only what changed, and the cache stays out of the image.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --group orchestration

# docker-compose.yml runs this image as the host user, which has no home directory here.
# DuckDB keeps extensions under $HOME/.duckdb, so give it a world-writable home with the
# lake's extensions pre-installed - runs then never download them.
ENV HOME=/home/app
# extensions.duckdb.org can be slow; retry a failed download instead of failing the build.
RUN mkdir -p "$HOME" \
    && for attempt in 1 2 3; do \
        .venv/bin/python -c "import duckdb; duckdb.sql('INSTALL ducklake; INSTALL postgres')" \
        && break; \
        [ "$attempt" = 3 ] && exit 1; sleep 10; \
    done \
    && chmod -R a+rwX "$HOME"

# Now add the actual code and install the project itself
COPY src/ ./src/
COPY orchestration/ ./orchestration/
COPY transform/ ./transform/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --group orchestration

# The container runs as the host user, and outside dev (where the host's transform/ is
# mounted over this one) the first load of the code location runs `dbt deps`, which writes
# package-lock.yml and dagster-dbt's lock file into the project directory.
RUN chmod -R a+rwX /app/transform

# The project is not installed as a package (tool.uv.package = false), so put src/ on the path
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    DAGSTER_HOME=/app/orchestration/dagster_home

EXPOSE 4000

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=10 \
  CMD ["dagster", "api", "grpc-health-check", "-p", "4000"]

CMD ["dagster", "code-server", "start", "-h", "0.0.0.0", "-p", "4000", \
     "-m", "orchestration.definitions", "-a", "defs", "-d", "/app"]
