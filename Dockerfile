FROM ghcr.io/astral-sh/uv:0.12.3 AS uv

FROM python:3.12-slim-bookworm

COPY --from=uv /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/apps/api/.venv/bin:${PATH}"

WORKDIR /app

COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/
COPY apps/api/src/ apps/api/src/
RUN uv sync --project apps/api --locked --no-dev --no-cache

COPY database/migrations/ database/migrations/
COPY scripts/migrate_auth.py scripts/migrate_auth.py

RUN useradd --system --uid 10001 --create-home eatlog \
    && mkdir -p /app/var/media \
    && chown -R eatlog:eatlog /app/var

USER eatlog
EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn eatlog_api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
