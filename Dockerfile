# ---------------------------------------------------------------------------
# Base — shared layer: Python 3.12, git, uv, and project dependencies
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS base

# Install git (required by both scripts) and curl for uv installer
RUN apt-get update && \
    apt-get install -y --no-install-recommends git curl && \
    rm -rf /var/lib/apt/lists/*
RUN curl -LsSf https://astral.sh/uv/install.sh | sh

ENV PATH="/root/.local/bin:$PATH"

WORKDIR /app

# Copy only the dependency spec first → cacheable install layer
COPY pyproject.toml uv.lock ./

# Install project dependencies into a separate location
# (frozen = uv.lock only, no network needed, --all-extras includes dev deps)
ENV UV_PROJECT_ENVIRONMENT="/opt/venv"
RUN uv sync --frozen --compile-bytecode --all-extras --python 3.12 --python-preference only-managed
ENV PATH="/opt/venv/bin:$PATH"

# ---------------------------------------------------------------------------
# Dev — full repo code + tools for local development
# ---------------------------------------------------------------------------
FROM base AS dev

COPY . .

ENTRYPOINT ["/bin/bash"]

# ---------------------------------------------------------------------------
# Test — runs the test suite on Linux, like GitHub's ubuntu runners
#   docker build --target test -t versioned-md-test . && docker run --rm versioned-md-test
# ---------------------------------------------------------------------------
FROM base AS test

# Node.js for the Starlight site build test (Astro 7 needs Node 22.23 or later)
COPY --from=node:24-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:24-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && \
    ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# Fill npm's cache with the site's dependencies, so the test installs them offline
COPY versioned_md/templates/framework/starlight/package.json /tmp/site/package.json
RUN cd /tmp/site && sed -i 's/{{ package_name }}/site/' package.json && \
    npm install --no-audit --no-fund && rm -rf /tmp/site

COPY . .
RUN uv pip install --python /opt/venv/bin/python --no-deps -e .
RUN git config --global user.name "Test Runner" && \
    git config --global user.email "test-runner@example.com" && \
    git config --global init.defaultBranch main

ENTRYPOINT ["python", "-m", "pytest"]
CMD ["-q"]

# ---------------------------------------------------------------------------
# Demo — seeds and serves the self-hosted Forgejo demo (demo/forgejo/)
#   docker compose -f demo/forgejo/docker-compose.yml up --build
# ---------------------------------------------------------------------------
FROM test AS demo

ENTRYPOINT []
CMD ["python", "demo/forgejo/seed.py"]
