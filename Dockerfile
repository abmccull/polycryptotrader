# Multi-stage build for polybot
FROM python:3.12-slim AS base

# Install uv for fast dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml .python-version ./

# Install dependencies (cached layer)
RUN uv sync --no-dev --no-install-project

# Copy source code
COPY src/ src/
COPY config/ config/

# Install the project itself
RUN uv sync --no-dev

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

# Default command
CMD ["python", "-m", "polybot", "--config", "config/settings.yaml"]
