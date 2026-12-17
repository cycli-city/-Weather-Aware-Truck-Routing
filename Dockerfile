# syntax=docker/dockerfile:1.7
#
# One image serves the API and the compiled single-page app (WhiteNoise), so
# the browser talks to a single origin. Build: docker build -t wxroute .
# Run:   docker run -p 8000:8000 -e DJANGO_SECRET_KEY=... wxroute

# ---- 1. Frontend: type-check and build the static app -----------------------
FROM node:25-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Backend dependencies, resolved from the lockfile --------------------
FROM python:3.13-slim AS python-deps
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra redis

# ---- 3. Runtime: no build tools, unprivileged user --------------------------
FROM python:3.13-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    CACHE_BACKEND=file \
    CACHE_DIR=/tmp/wxroute-cache \
    DJANGO_TRUST_X_FORWARDED_PROTO=1
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app/backend
COPY --from=python-deps /opt/venv /opt/venv
COPY backend/ ./
COPY --from=frontend /app/frontend/dist /app/frontend/dist
# WhiteNoise answers before Django's gzip middleware, so ship pre-compressed
# copies it can serve directly (the map bundle shrinks from ~1.1 MB to ~0.3 MB).
RUN python -m whitenoise.compress --quiet /app/frontend/dist \
    && DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput --verbosity 0
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/api/v1/health\", timeout=4)"]
# Workers, threads and timeouts: see gunicorn.conf.py.
CMD ["gunicorn", "config.wsgi:application"]
