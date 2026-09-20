FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# Dependencies only - deliberately never copy src/ or orchestration/*.py here.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project --group orchestration

ENV PATH="/app/.venv/bin:${PATH}" \
    DAGSTER_HOME=/app/orchestration/dagster_home

RUN mkdir -p "$DAGSTER_HOME"
COPY orchestration/workspace.yaml ./orchestration/workspace.yaml
COPY orchestration/dagster_home/dagster.yaml "$DAGSTER_HOME/dagster.yaml"

EXPOSE 3000
# Command is supplied per-service in docker-compose.yml (webserver vs. daemon)
