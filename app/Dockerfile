FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# Only the `app` dependency group: streamlit plus what the app imports (duckdb, polars,
# pyarrow), at the versions of uv.lock - none of Dagster, dbt or the ingestion stack.
# uv's download cache lives in a BuildKit cache mount: faster rebuilds, not in the image.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --only-group app

# DuckDB keeps extensions under $HOME/.duckdb: install the lake's extensions at build time,
# so the app never downloads them. extensions.duckdb.org can be slow; retry a failed download.
ENV HOME=/home/app
RUN mkdir -p "$HOME" \
    && for attempt in 1 2 3; do \
        .venv/bin/python -c "import duckdb; duckdb.sql('INSTALL ducklake; INSTALL postgres')" \
        && break; \
        [ "$attempt" = 3 ] && exit 1; sleep 10; \
    done \
    && chmod -R a+rwX "$HOME"

# The lake connection (src/utils/db.py) and the app itself. In dev, docker-compose.dev.yml
# mounts the host's over these, so code changes show up without a rebuild.
COPY src/utils/ ./src/utils/
COPY app/ ./app/

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app/src

EXPOSE 8501

HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=2)"]

CMD ["streamlit", "run", "app/streamlit_app.py", \
     "--server.address", "0.0.0.0", "--server.port", "8501", \
     "--server.headless", "true", "--browser.gatherUsageStats", "false"]
