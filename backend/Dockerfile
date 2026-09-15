# SmartCampus backend — FastAPI modular monolith + background worker.
# One image, two entry points:
#   api     -> uvicorn app.main:app --host 0.0.0.0 --port 8000
#   migrate -> alembic upgrade head        (one-shot, see docker-compose.yml)
#   worker  -> python -m app.worker.worker
# See docker-compose.yml for how all three are wired.
#
# Phase 16 hardening: runs as the unprivileged `app` user (uid/gid 1000);
# /app/uploads is pre-created and owned by that user so the local storage
# provider (STORAGE_DIR=uploads) can write attachments at runtime.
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

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]