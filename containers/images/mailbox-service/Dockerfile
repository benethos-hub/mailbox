# syntax=docker/dockerfile:1
#
# The service, benethos-mailbox-service. Build context: the repository root, where
# the workspace lockfile lives:
#
#   docker build -f containers/images/mailbox-service/Dockerfile .
#
# Only the service package and the common package go into the image,
# installed from the lockfile without the development tools. The MCP server
# is not part of it.

# Base images are named in FROM directly, each by its tag and the digest
# of that tag, so a build is reproducible and Dependabot updates both,
# also when an image is rebuilt under the same tag.

FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

# --- build: a virtual environment with the service and its dependencies -------
FROM python:3.15-slim@sha256:41ffdbb4535cfbbf0217721cee1e491b961b3e72f2bd53b5504317a11f3ad381 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# The workspace needs every member's pyproject.toml. The lockfile pins all.
COPY pyproject.toml uv.lock ./
COPY packages packages
# With the driver of PostgreSQL, so the image runs on either database.
RUN uv sync --frozen --no-dev --no-editable --package benethos-mailbox-service \
        --extra postgres

# --- runtime -------------------------------------------------------------------
FROM python:3.15-slim@sha256:41ffdbb4535cfbbf0217721cee1e491b961b3e72f2bd53b5504317a11f3ad381

RUN useradd --system --uid 10001 --user-group --home-dir /app \
        --shell /usr/sbin/nologin mailbox \
    && mkdir -p /app /data \
    && chown mailbox:mailbox /data

COPY --from=build /opt/venv /opt/venv

# Configuration comes from the environment only. Inside the container the
# service listens on every interface. The compose file publishes the port on
# the host's loopback address alone (CONCEPT 8.1). The master key is a file,
# mounted as a secret.
# The build warns SecretsUsedInArgOrEnv for KEY_PROVIDER and KEY_FILE: the
# check reads names alone. Both say where the key comes from and hold no
# secret, so the warning stays and is no fault (containers/README.md).
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    MAILBOX_SERVICE_HOST=0.0.0.0 \
    MAILBOX_SERVICE_PORT=8080 \
    MAILBOX_SERVICE_DATA_DIR=/data \
    MAILBOX_SERVICE_STORAGE=sqlite \
    MAILBOX_SERVICE_KEY_PROVIDER=file \
    MAILBOX_SERVICE_KEY_FILE=/run/secrets/master_key

WORKDIR /app
USER 10001
VOLUME /data
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('MAILBOX_SERVICE_PORT', '8080'), timeout=4)"]

ENTRYPOINT ["benethos-mailbox-service"]
CMD ["serve"]
