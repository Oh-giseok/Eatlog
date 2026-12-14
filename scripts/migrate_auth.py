"""Apply versioned PostgreSQL migrations from database/migrations."""

import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

import psycopg


ROOT = Path(__file__).resolve().parents[1]


def register_local_dev_stores(dsn: str) -> None:
    if os.environ.get("EATLOG_SEED_DEMO_STORES") == "0":
        return
    try:
        endpoint = urlsplit(dsn)
        if (endpoint.scheme not in ("postgresql", "postgres")
                or endpoint.hostname not in ("localhost", "127.0.0.1", "::1")
                or endpoint.path != "/eatlog" or endpoint.query or endpoint.fragment):
            return
        # Import this optional development hook only after migrations have committed.
        from seed_reservation_stores import register_development_stores

        added, retained = register_development_stores()
        print(f"개발용 테스트 매장 신규 등록 {added}곳 · 기존 유지 {retained}곳")
    except Exception as exc:
        # Seeding owns its transaction and must never fail the migration command.
        print(
            f"마이그레이션은 완료됐습니다. 개발용 테스트 매장 자동 등록은 완료되지 않았습니다 ({type(exc).__name__}). "
            "로컬 Docker 연결, 시드 소유권 기록과 이미지 파일을 확인한 뒤 다시 실행해 주세요.",
            file=sys.stderr,
        )


def main(*, seed_demo: bool = True) -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    with psycopg.connect(dsn) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        for migration in sorted((ROOT / "database" / "migrations").glob("[0-9]*.sql")):
            if conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (migration.name,)).fetchone():
                print(f"already applied: {migration.name}")
                continue
            conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (migration.name,))
            conn.commit()
            print(f"applied: {migration.name}")
    if seed_demo:
        register_local_dev_stores(dsn)


if __name__ == "__main__":
    main()
