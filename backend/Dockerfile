# syntax=docker/dockerfile:1.7
# Build context must be the repository root (matching .github/workflows/release.yml and compose.yaml).

FROM python:3.13-slim AS builder

# Pin uv minor baseline aligned with versions.toml.
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Install third-party dependencies in a separate layer before copying application source.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/src ./src
COPY backend/alembic.ini ./alembic.ini
COPY backend/migrations ./migrations

# Install the package non-editably into .venv so the runtime image does not need build tooling.
RUN uv sync --frozen --no-dev --no-editable


FROM python:3.13-slim AS runtime

# ZoneInfo(TZ) validation requires system zoneinfo on Linux because uv.lock pins tzdata only for Windows.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 --system alfheim \
    && useradd --uid 10001 --gid alfheim --system --no-create-home --shell /usr/sbin/nologin alfheim

WORKDIR /app

COPY --from=builder --chown=alfheim:alfheim /app/.venv /app/.venv
COPY --from=builder --chown=alfheim:alfheim /app/alembic.ini /app/alembic.ini
COPY --from=builder --chown=alfheim:alfheim /app/migrations /app/migrations

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BACKEND_HOST=0.0.0.0 \
    BACKEND_PORT=8000

USER alfheim

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('BACKEND_PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2)"

# Exec uvicorn as PID 1 so SIGTERM drains in-flight HA callbacks and flushes OTLP telemetry cleanly.
CMD ["sh", "-c", "exec uvicorn alfheim_task.entrypoints.app:create_app --factory --host \"${BACKEND_HOST:-0.0.0.0}\" --port \"${BACKEND_PORT:-8000}\" --proxy-headers"]
