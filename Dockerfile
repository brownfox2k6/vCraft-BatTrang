FROM python:3.15-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# --- Development stage (keeps local docker compose tests and linters intact) ---
FROM base AS dev

COPY pyproject.toml ./
RUN pip install --upgrade pip \
    && mkdir -p app \
    && pip install -e ".[dev]"

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

# --- Production runtime stage (no dev tooling, non-root execution) ---
FROM base AS prod

COPY pyproject.toml ./
RUN pip install --upgrade pip \
    && mkdir -p app \
    && pip install . \
    && pip uninstall -y vcraft-battrang \
    && rm -rf app *.egg-info

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts/__init__.py scripts/bootstrap_admin.py ./scripts/
COPY scripts/seed_assets ./scripts/seed_assets

ENV PYTHONPATH=/app

RUN useradd --system --uid 10001 --create-home appuser \
    && mkdir -p /app/storage/media /app/storage/rfq_attachments \
    && chown -R appuser:appuser /app/storage /app/app

USER appuser

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-2} --proxy-headers --forwarded-allow-ips='*'"]
