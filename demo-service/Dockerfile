# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Dependencies first so the layer only invalidates when pyproject/lock change,
# not on every source edit.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---------------------------------------------------------------------------
FROM python:3.11-slim AS runtime

# Set by CI to the commit SHA; this is what GET /api/version reports.
# Never "latest" - see docs/adr/0003-immutable-image-tagging.md.
ARG APP_VERSION=unknown
ENV APP_VERSION=${APP_VERSION} \
    PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

# python:3.11-slim ships pip, setuptools and wheel preinstalled via ensurepip,
# on the system interpreter rather than in /app/.venv. This app never runs
# pip or setuptools: uv builds the venv in the builder stage and uvicorn is
# the only thing on PATH at runtime. Left in place, those three packages
# still get scanned and periodically carry a fixed-but-unpatched CVE for a
# tool nothing here calls, which is exactly the kind of finding that trains
# people to ignore the scanner. Removed instead of upgraded, since the goal
# is no pip in the runtime image, not a newer pip in the runtime image.
RUN python -m pip uninstall -y pip setuptools wheel \
    && rm -rf /usr/local/lib/python3.11/site-packages/pip* \
              /usr/local/lib/python3.11/site-packages/setuptools* \
              /usr/local/lib/python3.11/site-packages/wheel* \
              /usr/local/lib/python3.11/site-packages/pkg_resources* \
              /usr/local/lib/python3.11/site-packages/_distutils_hack \
              /usr/local/bin/pip*

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY src ./src

USER app
EXPOSE 8000

CMD ["sh", "-c", "uvicorn demo_service.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
