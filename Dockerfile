# Multi-stage build for polybot
FROM python:3.12-slim AS base

# Pin uv for reproducible image builds
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock .python-version ./

# Install dependencies (cached layer)
RUN uv sync --frozen --no-dev --no-install-project

# Copy source code
COPY src/ src/
COPY config/ config/

# Install the project itself
RUN uv sync --frozen --no-dev

# Runtime
FROM python:3.12-slim AS runtime

WORKDIR /app

# Copy virtual environment and source from build stage
COPY --from=base /app/.venv /app/.venv
COPY --from=base /app/src /app/src
COPY --from=base /app/config /app/config
COPY --from=base /app/pyproject.toml /app/pyproject.toml

# Create data directory for DB and logs
RUN mkdir -p /app/data /app/logs

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV POLYBOT_MODE=paper

# Default command
CMD ["python", "-m", "polybot", "--config", "config/settings.yaml"]
