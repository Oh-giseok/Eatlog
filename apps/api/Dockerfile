# EatLog API 배포 이미지. 빌드 컨텍스트는 저장소 루트다.
#   docker build -f apps/api/Dockerfile -t eatlog-api .
# 마이그레이션 스크립트가 database/migrations를 읽으므로 scripts/와 database/도 포함한다.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/apps/api/.venv/bin:$PATH"

WORKDIR /app/apps/api

# 의존성 레이어: 잠금 파일이 바뀔 때만 다시 설치한다.
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY apps/api/src ./src
RUN uv sync --locked --no-dev

WORKDIR /app
COPY database/migrations ./database/migrations
COPY scripts/migrate_auth.py ./scripts/migrate_auth.py

# 리뷰 사진·영수증 등 로컬 저장 이미지. 배포 시 영구 볼륨을 이 경로에 연결한다.
ENV EATLOG_MEDIA_ROOT=/data/media
RUN mkdir -p /data/media

EXPOSE 8000

# 백그라운드 작업(예약 만료, 탈퇴 처리)이 프로세스마다 돌기 때문에 워커는 1개로 둔다.
CMD ["sh", "-c", "exec uvicorn eatlog_api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
