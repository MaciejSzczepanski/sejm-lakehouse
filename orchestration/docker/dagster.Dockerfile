FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# Dependencies only - deliberately never copy src/ or orchestration/*.py here. uv's download
# cache lives in a BuildKit cache mount (see code-server.Dockerfile).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --group orchestration

ENV PATH="/app/.venv/bin:${PATH}" \
    DAGSTER_HOME=/app/orchestration/dagster_home

RUN mkdir -p "$DAGSTER_HOME"
COPY orchestration/workspace.yaml ./orchestration/workspace.yaml
COPY orchestration/dagster_home/dagster.yaml "$DAGSTER_HOME/dagster.yaml"

EXPOSE 3000
# Command is supplied per-service in docker-compose.yml (webserver vs. daemon)
