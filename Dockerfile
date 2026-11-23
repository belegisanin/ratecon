# syntax=docker/dockerfile:1

# Pin the toolchain so image builds are reproducible. Override with
# --build-arg UV_VERSION=... / PYTHON_VERSION=... when needed.
ARG UV_VERSION=0.13.9
ARG PYTHON_VERSION=3.13

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---------------------------------------------------------------------------
# builder: install locked runtime dependencies, then the app itself.
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS builder

COPY --from=uv /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# Dependency metadata changes far less often than source: copy it first so the
# dependency layer stays cached across code edits. Dev deps and the project
# itself are deliberately skipped here.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Install ratecon as a regular wheel so the runtime needs only /opt/venv, not
# the source tree (no editable-install paths pointing back at /app/src).
COPY src ./src
RUN uv pip install --python /opt/venv/bin/python --no-deps .

# ---------------------------------------------------------------------------
# test: optional target (`docker build --target test`). BuildKit skips this
# stage for the default runtime target, so normal builds stay fast.
# ---------------------------------------------------------------------------
FROM builder AS test

RUN uv sync --frozen
COPY tests ./tests
COPY docs/example_response.json ./docs/example_response.json
RUN uv run --frozen pytest

# ---------------------------------------------------------------------------
# runtime: only the interpreter, the venv, and a non-root user.
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    RATECON_LOG_FORMAT=json \
    RATECON_LOG_LEVEL=INFO

RUN groupadd --gid 10001 ratecon \
 && useradd --uid 10001 --gid ratecon --create-home --shell /usr/sbin/nologin ratecon

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv

USER ratecon

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

# The app emits its own structured request logs, so uvicorn's access log is off.
CMD ["uvicorn", "ratecon.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
