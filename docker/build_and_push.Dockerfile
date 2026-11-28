# syntax=docker/dockerfile:1
# Keep this syntax directive! It's used to enable Docker BuildKit

ARG NODE_VERSION=22.14.0

################################
# BUILDER-BASE
# Used to build deps + create our virtual environment
################################

# 1. use python:3.12.3-slim as the base image until https://github.com/pydantic/pydantic-core/issues/1292 gets resolved
# 2. do not add --platform=$BUILDPLATFORM because the pydantic binaries must be resolved for the final architecture
# Use a Python image with uv pre-installed
FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim AS builder

ARG NODE_VERSION

# Install the project into `/app`
WORKDIR /app

# Enable bytecode compilation
ENV UV_COMPILE_BYTECODE=1

# Copy from the cache instead of linking since it's a mounted volume
ENV UV_LINK_MODE=copy

# Set RUSTFLAGS for reqwest unstable features needed by apify-client v2.0.0
ENV RUSTFLAGS='--cfg reqwest_unstable'

RUN apt-get update \
    && apt-get install --no-install-recommends -y \
    # deps for building python deps
    build-essential \
    ca-certificates \
    curl \
    gcc \
    git \
    xz-utils \
   && ARCH=$(dpkg --print-architecture) \
    && if [ "$ARCH" = "amd64" ]; then NODE_ARCH="x64"; \
       elif [ "$ARCH" = "arm64" ]; then NODE_ARCH="arm64"; \
       else NODE_ARCH="$ARCH"; fi \
    && curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz" \
    | tar -xJ -C /usr/local --strip-components=1 \
    && node --version \
    && npm --version \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copy files first to avoid permission issues with bind mounts
COPY ./uv.lock /app/uv.lock
COPY ./README.md /app/README.md
COPY ./pyproject.toml /app/pyproject.toml
COPY ./src/backend/base/README.md /app/src/backend/base/README.md
COPY ./src/backend/base/pyproject.toml /app/src/backend/base/pyproject.toml
COPY ./src/lfx/README.md /app/src/lfx/README.md
COPY ./src/lfx/pyproject.toml /app/src/lfx/pyproject.toml
COPY ./src/sdk/README.md /app/src/sdk/README.md
COPY ./src/sdk/pyproject.toml /app/src/sdk/pyproject.toml

# Workspace members must exist before the first uv sync resolves local
# workspace distributions declared in pyproject.toml / uv.lock.
COPY ./src/bundles /app/src/bundles
COPY ./src/langflow-stepflow /app/src/langflow-stepflow

# RBAC is force-included by langflow-base's wheel build, so it must
# exist before the first uv sync builds langflow-base.
COPY ./src/rbac/__init__.py /app/src/rbac/__init__.py
COPY ./src/rbac/backend /app/src/rbac/backend

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-editable --extra postgresql --no-group dev

# Install frontend dependencies from package metadata before copying the full
# frontend source. The production build invokes vite from devDependencies, so
# dev dependencies must be installed in the builder image.
COPY ./src/frontend/package.json ./src/frontend/package-lock.json /tmp/src/frontend/
WORKDIR /tmp/src/frontend
RUN --mount=type=cache,target=/root/.npm \
    npm ci --include=dev

WORKDIR /app
COPY ./src /app/src

# Frontend is built from /tmp/src/frontend, but routes/query adapters import
# the RBAC frontend package through ../../rbac/frontend.
COPY ./src/frontend /tmp/src/frontend
COPY ./src/rbac/frontend /tmp/src/rbac/frontend

WORKDIR /tmp/src/frontend
RUN --mount=type=cache,target=/root/.npm \
    ESBUILD_BINARY_PATH="" NODE_OPTIONS="--max-old-space-size=4096" JOBS=1 npm run build \
    && rm -rf /app/src/backend/langflow/frontend \
    && mkdir -p /app/src/backend/langflow \
    && cp -r build /app/src/backend/langflow/frontend \
    && rm -rf /tmp/src/frontend

WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-editable --extra postgresql --no-group dev

# Private semantic dependencies are enabled by the semantic Compose build.
# Other existing JAI image builds do not need cross-repository credentials.
ARG JAI_SEMANTIC_STACK=false
COPY ./docker/semantic/requirements.txt /tmp/jai-semantic-requirements.txt
COPY ./docker/semantic/check_imports.py /tmp/jai-semantic-check.py
COPY ./docker/semantic/git-askpass.sh /tmp/jai-git-askpass.sh
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=GIT_AUTH_TOKEN \
    if [ "$JAI_SEMANTIC_STACK" = "true" ]; then \
      set -eu; \
      echo "[1/5] Checking BuildKit private repository token"; \
      if [ ! -s /run/secrets/GIT_AUTH_TOKEN ]; then \
        echo "FAIL: BuildKit secret GIT_AUTH_TOKEN is missing or empty. Check JAI_SEMANTIC_REPO_TOKEN in GitHub Actions." >&2; exit 1; \
      fi; \
      echo "PASS: BuildKit secret is present"; \
      chmod 700 /tmp/jai-git-askpass.sh; \
      export GIT_ASKPASS=/tmp/jai-git-askpass.sh GIT_TERMINAL_PROMPT=0; \
      echo "[2/5] Checking private Git access inside Docker"; \
      for private_url in \
        https://github.com/Srujan-DiagonalMatrix/JAI-sqlvalidator.git \
        https://github.com/Srujan-DiagonalMatrix/JAI-ResultInspector.git \
        https://github.com/Srujan-DiagonalMatrix/JAI-SQLGen.git; do \
        if ! git -c credential.helper= ls-remote --exit-code "$private_url" HEAD >/dev/null 2>&1; then \
          echo "FAIL: Git access to $private_url. Check token permissions and network." >&2; exit 1; \
        fi; \
        echo "PASS: $private_url"; \
      done; \
      echo "[3/5] Capturing existing locked package versions"; \
      /app/.venv/bin/python -c 'from importlib.metadata import distributions; print("\n".join(sorted({d.metadata["Name"]+"=="+d.version for d in distributions()})))' > /tmp/jai-existing-constraints.txt; \
      echo "PASS: existing package constraints captured"; \
      echo "[4/5] Resolving and installing private Python dependencies"; \
      export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=submodule.sqlglot-integration-tests.update GIT_CONFIG_VALUE_0=none; \
      if ! uv pip install --python /app/.venv/bin/python --constraint /tmp/jai-existing-constraints.txt -r /tmp/jai-semantic-requirements.txt; then \
        echo "FAIL: semantic dependency installation. See resolver or package build error above." >&2; exit 1; \
      fi; \
      echo "PASS: semantic dependencies installed"; \
      echo "[5/5] Checking dependencies, imports and source provenance"; \
      if ! uv pip check --python /app/.venv/bin/python; then \
        echo "FAIL: installed dependency compatibility" >&2; exit 1; \
      fi; \
      if ! /app/.venv/bin/python /tmp/jai-semantic-check.py; then \
        echo "FAIL: semantic package import or source provenance validation" >&2; exit 1; \
      fi; \
      echo "PASS: semantic stack validation completed"; \
    fi

################################
# RUNTIME
# Setup user, utilities and copy the virtual environment only
################################
FROM python:3.14-slim-trixie AS runtime

RUN apt-get update \
    && apt-get install --no-install-recommends -y \
        ca-certificates \
        curl \
        git \
        gnupg \
        libpq5 \
        xz-utils \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /usr/local/bin/uv /usr/local/bin/uv
COPY --from=builder /usr/local/bin/uvx /usr/local/bin/uvx

# Reuse the fixed Node.js/npm version installed in the builder image instead of
# resolving latest-v22.x dynamically during runtime image construction.
#
# Do not COPY npm/npx from /usr/local/bin directly. In the Node.js tarball these
# entries are symlinks into /usr/local/lib/node_modules/npm/bin. Copying them
# directly across stages can materialize the target JS file at /usr/local/bin,
# which breaks npm's relative require("../lib/cli.js") resolution.
COPY --from=builder /usr/local/bin/node /usr/local/bin/node
COPY --from=builder /usr/local/lib/node_modules /usr/local/lib/node_modules

RUN rm -f /usr/local/bin/npm /usr/local/bin/npx \
    && ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && node --version \
    && npm --version \
    && npx --version

RUN useradd user -u 1000 -g 0 --no-create-home --home-dir /app/data

COPY --from=builder --chown=1000:0 /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# Make npm/npx usable by the non-root runtime user when MCP stdio servers are
# started with commands such as:
#   npx -y @modelcontextprotocol/server-everything
ENV HOME=/app/data
ENV NPM_CONFIG_CACHE=/app/data/.npm

# Pre-create LANGFLOW_CONFIG_DIR (the default location used by the docker_example
# compose file) with the non-root user as owner. When the official compose mounts
# a fresh named volume at /app/langflow, Docker copies this directory's ownership
# and permissions into the new volume, so the in-container uid=1000 user can
# write secret_key, profile_pictures, etc. Without this, the volume is created
# as root:root and Langflow crashes during startup with PermissionError on
# /app/langflow/secret_key. See https://github.com/langflow-ai/langflow/issues/10437
RUN mkdir -p /app/langflow /app/data /app/data/.npm \
    && chown -R 1000:0 /app/langflow /app/data \
    && chmod -R g+rwX /app/langflow /app/data

LABEL org.opencontainers.image.title=JAI
LABEL org.opencontainers.image.authors=['JAI']
LABEL org.opencontainers.image.licenses=MIT
LABEL org.opencontainers.image.url=https://github.com/Srujan-DiagonalMatrix/JAI
LABEL org.opencontainers.image.source=https://github.com/Srujan-DiagonalMatrix/JAI

USER user
WORKDIR /app

ENV LANGFLOW_HOST=0.0.0.0
ENV LANGFLOW_PORT=7860

CMD ["langflow", "run"]