# syntax=docker/dockerfile:1
#
# Vision Lab container image.   STATUS: built and run on 2026-11-23 with tools/verify_container.sh (Docker Engine
# 29.1.3 and BuildKit inside WSL2): healthy, HTTP smoke test, unprivileged read-only run, clean stop. Hosted CI has
# never run it. The base-image digests below were resolved from Docker Hub's registry API on 2026-11-17 and pulled
# by digest on 2026-11-23.
# See docs/architecture.md section 13 and ADR-11.
#
#   docker build -t vision-lab:0.1.0 .
#   docker compose up            (publishes 127.0.0.1:8000 only; see compose.yaml)
#   docker compose --profile demo up -d demo caddy      (the public demo behind Caddy; see docs/deploy.md)
#
# Four stages: build the web app, download and check the models, build the wheel, then install only the wheel, the
# runtime lock and the checked models.
# Base images are pinned by digest. Move them deliberately (and re-run the smoke test) when you update.

# ---- 1. web app -------------------------------------------------------------------------------------------
FROM node:22.13.1-bookworm-slim@sha256:83fdfa2a4de32d7f8d79829ea259bd6a4821f8b2d123204ac467fbe3966450fc AS web
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY index.html tsconfig.json tsconfig.build.json vite.config.ts ./
COPY public ./public
COPY src ./src
# Only what ships is copied and checked: tests, tools and docs are not needed to build the bundle (the repository's own
# gates type-check those). tests/unit/webStage.test.ts rebuilds this stage's file tree and checks it without Docker.
RUN node node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit && node node_modules/vite/bin/vite.js build

# ---- 2. models ---------------------------------------------------------------------------------------------
# The neural-network lesson's weights are downloaded at build time and checked against models/register.json
# (SHA-256 and size); a mismatch stops the build. They are never in the repository.
FROM python:3.13.15-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26 AS models
WORKDIR /src
COPY models/register.json models/register.json
COPY tools/download_models.py tools/download_models.py
RUN python tools/download_models.py --dir /models && chmod -R a+rX /models

# ---- 3. wheel ---------------------------------------------------------------------------------------------
FROM python:3.13.15-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26 AS wheel
WORKDIR /src
COPY backend/requirements-build.lock.txt backend/requirements-build.lock.txt
RUN pip install --no-cache-dir --require-hashes -r backend/requirements-build.lock.txt
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/src backend/src
COPY samples ./samples
COPY public ./public
COPY models/register.json models/register.json
COPY tools/build_package.py tools/build_package.py
COPY --from=web /src/dist ./dist
RUN python tools/build_package.py

# ---- 4. runtime -------------------------------------------------------------------------------------------
FROM python:3.13.15-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26 AS runtime
LABEL org.opencontainers.image.title="Vision Lab" \
      org.opencontainers.image.description="Computer-vision fundamentals laboratory: server, web app and samples." \
      org.opencontainers.image.version="0.1.0" \
      org.opencontainers.image.source="https://github.com/computer-vision-apps/vision-lab" \
      org.opencontainers.image.licenses="MIT"

# A fixed, unprivileged user with no login shell and no home directory contents.
RUN groupadd --system --gid 10001 vision && \
    useradd --system --uid 10001 --gid vision --no-create-home --shell /usr/sbin/nologin vision

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH=/opt/venv/bin:$PATH \
    TMPDIR=/tmp \
    VISION_LAB_HOST=0.0.0.0 \
    VISION_LAB_BIND_SCOPE=container \
    VISION_LAB_PORT=8000 \
    VISION_LAB_LOG_FORMAT=json \
    VISION_LAB_MODELS_DIR=/opt/vision-lab/models

WORKDIR /app
COPY backend/requirements.lock.txt /tmp/requirements.lock.txt
# Hash-pinned runtime dependencies first (cacheable layer), then the wheel with --no-deps so nothing outside
# the lock can be pulled in. No test, lint or build tools are installed.
RUN python -m venv /opt/venv && \
    pip install --require-hashes -r /tmp/requirements.lock.txt && \
    rm /tmp/requirements.lock.txt
COPY --from=models /models /opt/vision-lab/models
COPY --from=wheel /src/release/vision_lab-0.1.0-py3-none-any.whl /tmp/
RUN pip install --no-deps /tmp/vision_lab-0.1.0-py3-none-any.whl && rm /tmp/vision_lab-0.1.0-py3-none-any.whl && \
    vision-lab check-samples > /dev/null

USER 10001:10001
EXPOSE 8000
# Readiness, not just liveness: it fails when the samples or the operator catalog did not load.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u,sys; sys.exit(0 if u.urlopen('http://127.0.0.1:8000/health/ready', timeout=3).status == 200 else 1)"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["vision-lab"]
CMD ["serve"]
