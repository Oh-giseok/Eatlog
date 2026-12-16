"""Windows launcher for local demo-store registration."""

from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import quote, urlsplit
from uuid import uuid4

from fastapi import HTTPException
import psycopg
from psycopg.rows import dict_row

import migrate_auth
import seed_reservation_stores as seed


class LaunchError(Exception):
    pass


def docker(*args, **options):
    return subprocess.run(
        ["docker", *args], cwd=seed.ROOT, check=True, **options,
    )


def local_env():
    source = seed.ROOT / ".env"
    if source.is_file():
        for line in source.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            if key.strip() in {"DATABASE_URL", "EATLOG_MEDIA_ROOT", "EATLOG_MEDIA_STORAGE"}:
                os.environ[key.strip()] = value.strip().strip('"').strip("'")


def compose_database_url():
    raw = docker("compose", "config", "--format", "json", capture_output=True, text=True).stdout
    config = json.loads(raw)["services"]["postgres"]
    credentials = config["environment"]
    published = [port for port in config["ports"] if str(port["target"]) == "5432"]
    if credentials["POSTGRES_DB"] != "eatlog" or len(published) != 1:
        raise LaunchError("개발용 PostgreSQL 설정과 포트가 프로젝트 기본 구성과 일치하지 않습니다.")
    account = quote(credentials["POSTGRES_USER"], safe="")
    password = quote(credentials["POSTGRES_PASSWORD"], safe="")
    return f"postgresql://{account}:{password}@127.0.0.1:{published[0]['published']}/eatlog"


def ensure_local_docker():
    seed.local_docker_context()
    docker("info", "--format", "{{.ServerVersion}}", capture_output=True, text=True)


def ensure_postgres():
    docker("compose", "up", "-d", "--no-recreate", "postgres", capture_output=True)
    containers = docker("compose", "ps", "-q", "postgres", capture_output=True, text=True).stdout.splitlines()
    if len(containers) != 1:
        raise LaunchError("현재 프로젝트의 PostgreSQL 컨테이너를 하나로 식별할 수 없습니다.")
    container = containers[0]
    for _ in range(30):
        ready = subprocess.run(
            ["docker", "exec", container, "pg_isready", "-U", "eatlog", "-d", "eatlog"],
            capture_output=True,
        )
        if ready.returncode == 0:
            return container
        time.sleep(1)
    raise LaunchError("로컬 PostgreSQL이 30초 안에 준비되지 않았습니다.")


def pending_migrations(conn):
    paths = sorted((seed.ROOT / "database/migrations").glob("[0-9]*.sql"))
    versions = {path.name.split("_")[0] for path in paths}
    if len(versions) != len(paths):
        raise LaunchError("마이그레이션 번호가 중복되어 중단했습니다.")
    history = conn.execute("SELECT to_regclass('public.schema_migrations') AS id").fetchone()
    applied = {r["version"] for r in conn.execute("SELECT version FROM public.schema_migrations")} if history["id"] else set()
    files = {path.name for path in paths}
    if seed.unexpected_migrations(files, applied):
        raise LaunchError("이 코드에 없는 마이그레이션이 DB에 적용돼 있습니다. 팀의 최신 코드를 받아 주세요.")
    pending = [path.name for path in paths if path.name not in applied]
    if applied and any(name < max(applied) for name in pending):
        raise LaunchError("마이그레이션 적용 순서에 빈 구간이 있습니다. 적용 이력을 확인해 주세요.")
    if not history["id"] and conn.execute(
        "SELECT count(*) AS count FROM pg_tables WHERE schemaname='public'"
    ).fetchone()["count"]:
        raise LaunchError("테이블은 있지만 마이그레이션 이력이 없는 DB입니다. 기존 데이터를 보호하기 위해 중단했습니다.")
    return pending


def backup(container):
    seed.MANIFEST_DIR.mkdir(exist_ok=True)
    name = f"eatlog-pre-launcher-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.dump"
    path = seed.MANIFEST_DIR / name
    pending = path.with_suffix(".partial")
    created = False
    try:
        with pending.open("xb") as output:
            created = True
            docker("exec", container, "pg_dump", "-U", "eatlog", "-d", "eatlog", "-Fc", stdout=output, stderr=subprocess.PIPE)
        with pending.open("rb") as source:
            docker("exec", "-i", container, "pg_restore", "-f", "/dev/null", stdin=source, capture_output=True)
        pending.rename(path)
    finally:
        if created:
            pending.unlink(missing_ok=True)
    print(f"백업 확인 완료 (.private/{name})")


def main():
    stage = "환경 확인"
    try:
        local_env()
        ensure_local_docker()
        dsn = os.environ.get("DATABASE_URL") or compose_database_url()
        parsed = urlsplit(dsn)
        if (parsed.scheme not in ("postgresql", "postgres") or parsed.hostname not in ("localhost", "127.0.0.1", "::1")
                or parsed.path != "/eatlog" or parsed.query or parsed.fragment):
            raise LaunchError("DATABASE_URL이 로컬 개발 DB eatlog를 가리키지 않아 중단했습니다.")
        os.environ["DATABASE_URL"] = dsn
        container = ensure_postgres()
        identity = seed.local_database_identity(dsn)
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row, connect_timeout=5) as conn:
            target = conn.execute("SELECT current_database() AS name, system_identifier::text AS id FROM pg_control_system()").fetchone()
            if target != {"name": "eatlog", "id": identity}:
                raise LaunchError("연결된 DB가 현재 프로젝트의 로컬 PostgreSQL과 일치하지 않습니다.")
            if not conn.execute("SELECT pg_try_advisory_lock(%s) AS locked", (478224785125,)).fetchone()["locked"]:
                raise LaunchError("다른 등록 작업이 실행 중입니다. 완료 후 다시 실행해 주세요.")
            if (seed.MANIFEST_DIR / f"reservation-stores-{identity}.pending").exists():
                raise LaunchError("이전 등록 작업의 소유권 기록이 미완료 상태입니다. DB와 이미지 상태를 먼저 확인해 주세요.")
            pending = pending_migrations(conn)
            if pending:
                stage = "마이그레이션 백업"
                print(f"로컬 eatlog의 미적용 마이그레이션 {len(pending)}개를 확인했습니다.")
                backup(container)
                stage = "마이그레이션 적용"
                with redirect_stdout(StringIO()):
                    migrate_auth.main(seed_demo=False)
                for name in pending:
                    print(f"마이그레이션 적용 완료 · {name}")
            else:
                print("마이그레이션이 모두 적용돼 있습니다.")
            stage = "테스트 매장 등록"
            added, retained = seed.register_development_stores()
            print(f"신규 등록 {added}곳 · 기존 매장 유지 {retained}곳")
    except LaunchError as exc:
        print(f"{stage} 오류: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"{stage} 오류: 필요한 Docker 실행 파일 또는 테스트 데이터 파일을 찾지 못했습니다.", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError:
        print(f"{stage} 오류: 로컬 Docker 명령을 실행하지 못했습니다. Docker Desktop과 프로젝트 연결을 확인해 주세요.", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("사용자가 실행을 중단했습니다.", file=sys.stderr)
        return 1
    except HTTPException as exc:
        print(f"{stage} 오류: 매장 설정 또는 예약 가능 시간 검증에 실패했습니다. (HTTP {exc.status_code})", file=sys.stderr)
        return 1
    except (psycopg.Error, OSError, ValueError, TypeError, KeyError, RuntimeError):
        print(f"{stage} 오류: 개발 DB 접근 권한, 마이그레이션 이력, 시드 소유권 기록 및 이미지 파일을 확인해 주세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
