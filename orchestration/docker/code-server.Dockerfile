FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# Install dependencies first (cached layer, independent of source changes)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project --group orchestration

# Now add the actual code and install the project itself
COPY src/ ./src/
COPY orchestration/ ./orchestration/
COPY transform/ ./transform/
RUN uv sync --frozen --group orchestration

# The project is not installed as a package (tool.uv.package = false), so put src/ on the path
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    DAGSTER_HOME=/app/orchestration/dagster_home

EXPOSE 4000

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=10 \
  CMD ["dagster", "api", "grpc-health-check", "-p", "4000"]

CMD ["dagster", "code-server", "start", "-h", "0.0.0.0", "-p", "4000", \
     "-m", "orchestration.definitions", "-a", "defs", "-d", "/app"]
