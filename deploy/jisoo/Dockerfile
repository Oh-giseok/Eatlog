FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never \
    EATLOG_AUTH_DEV_MODE=0 EATLOG_LEGACY_AUTH_ENABLED=0 EATLOG_COOKIE_SECURE=1 EATLOG_SEED_DEMO_STORES=0
COPY apps/api/pyproject.toml apps/api/uv.lock ./apps/api/
RUN uv sync --project apps/api --locked --no-dev --no-install-project
COPY apps/api/src ./apps/api/src
COPY scripts/migrate_auth.py ./scripts/
COPY database/migrations ./database/migrations
ENV PYTHONPATH=/app/apps/api/src PATH="/app/apps/api/.venv/bin:$PATH"
RUN mkdir -p /app/var/media && chown -R 10001:10001 /app/var
ENV EATLOG_MEDIA_ROOT=/app/var/media
COPY webp/ /opt/webp/
RUN python -c "import json,shutil,pathlib; root=pathlib.Path('/app/var/media/menu'); refs=json.load(open('/opt/webp/index.json')); [(p.parent.mkdir(parents=True,exist_ok=True),shutil.copyfile('/opt/webp/'+k,p)) for path,k in refs.items() for p in [root/path]]" && chown -R 10001:10001 /app/var/media
USER 10001:10001
CMD ["sh", "-c", "exec python -m uvicorn eatlog_api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
