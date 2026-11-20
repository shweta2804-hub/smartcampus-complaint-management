# SmartCampus backend — FastAPI modular monolith + background worker.
# One image, two entry points:
#   api     -> uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
#   migrate -> alembic upgrade head        (one-shot, see docker-compose.yml)
#   worker  -> python -m app.worker.worker
# See docker-compose.yml for how all three are wired.
#
# Phase 16 hardening: runs as the unprivileged `app` user (uid/gid 1000);
# /app/uploads is pre-created and owned by that user so the local storage
# provider (STORAGE_DIR=uploads) can write attachments at runtime.
#
# PORT support: the CMD uses shell form so ${PORT:-8000} is expanded at
# runtime. Render injects PORT automatically; local Compose keeps working
# because the default is 8000 (matching docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN groupadd --system --gid 1000 app \
    && useradd --system --uid 1000 --gid app app \
    && mkdir -p /app/uploads \
    && chown -R app:app /app

USER app

EXPOSE 8000

# Shell-form CMD so ${PORT:-8000} is expanded at runtime.
# Render injects PORT (typically 8000); local Compose uses the default 8000.
# Run Alembic migrations before starting uvicorn so the production database
# schema is always up to date when the API begins serving traffic.
# If migrations fail, the container exits and uvicorn never starts.
CMD ["sh", "-c", "alembic upgrade head && python -m app.db.seed && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]