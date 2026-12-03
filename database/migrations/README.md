# 물리 마이그레이션

`0001_auth.sql`은 A01~A02의 최소 PostgreSQL 물리 스키마, `0002_mock_people.sql`은 서버 관리 가상 인물 명부, `0003_mock_person_uniqueness.sql`은 가상 인물 FK·유일성 제약을 추가합니다. 저장소 루트에서 `DATABASE_URL`을 설정한 뒤 `uv run --project apps/api python scripts/migrate_auth.py`로 적용합니다. `schema_migrations`에 적용 이력을 기록합니다. 2026-12-03 로컬 PostgreSQL 17의 개발/테스트 DB에 적용했습니다. 예약 단위·동시 점유·매장 범위 제약 등은 후속 업무 단계에서 합의합니다. 논리 ERD의 전체 엔터티를 자동으로 테이블화하지 않습니다.
