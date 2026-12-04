# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183

# Toolchain references are resolved by digest, so an unchanged Dockerfile plus
# uv.lock always resolves the exact same base layers. The version args are kept
# for documentation/readability only; if you change one, change its matching
# *_DIGEST as well. Otherwise the build fails loudly instead of silently
# pulling a different image.
ARG UV_VERSION=0.13.9
ARG UV_DIGEST=sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d
ARG PYTHON_VERSION=3.13
ARG PYTHON_DIGEST=sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90

FROM ghcr.io/astral-sh/uv:${UV_VERSION}@${UV_DIGEST} AS uv

# ---------------------------------------------------------------------------
# builder: install locked runtime dependencies, then the app itself.
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim@${PYTHON_DIGEST} AS builder

# Not --link: /bin is a symlink to /usr/bin in the slim base, and a linked
# layer would replace it with a real directory and hide /bin/sh.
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
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Install ratecon as a regular wheel so the runtime needs only /opt/venv, not
# the source tree (no editable-install paths pointing back at /app/src).
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python /opt/venv/bin/python --no-deps .

# ---------------------------------------------------------------------------
# test: optional target (`docker build --target test`). BuildKit skips this
# stage for the default runtime target, so normal builds stay fast.
# ---------------------------------------------------------------------------
FROM builder AS test

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen
COPY tests ./tests
COPY docs/example_response.json ./docs/example_response.json
RUN --mount=type=cache,target=/root/.cache/uv \
    uv run --frozen pytest

# ---------------------------------------------------------------------------
# runtime: only the interpreter, the venv, and a non-root user.
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim@${PYTHON_DIGEST} AS runtime

LABEL org.opencontainers.image.source="https://github.com/belegisanin/ratecon"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    RATECON_LOG_FORMAT=json \
    RATECON_LOG_LEVEL=INFO

RUN groupadd --gid 10001 ratecon \
 && useradd --uid 10001 --gid ratecon --create-home --shell /usr/sbin/nologin ratecon

WORKDIR /app

COPY --link --from=builder --chown=10001:10001 /opt/venv /opt/venv

USER ratecon

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

# The app emits its own structured request logs, so uvicorn's access log is off.
CMD ["uvicorn", "ratecon.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
