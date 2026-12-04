# 물리 마이그레이션

`0009_store_onboarding.sql`은 신규 매장의 고객용 비공개 플래그와 등록 중복 요청 기록을 추가합니다. 기존 매장의 공개 상태는 유지됩니다.

`0001_auth.sql`~`0003_mock_person_uniqueness.sql`은 A01~A02 인증과 가상 인물의 최소 스키마입니다. `0004_store_catalog.sql`은 매장·메뉴·운영시간·배치도·매장별 고객, `0005_booking_visits.sql`은 예약·웨이팅·실제 방문·자리 배정, `0006_visit_sales.sql`은 주문·결제·개인별 이용 메뉴 귀속·매장 요청을 추가합니다. `0007_waitlist_seat_links.sql`은 호출된 웨이팅의 임시 테이블 배정과 명시적 재웨이팅의 원예약 연결을 추가합니다. `0008_walk_in_idempotency.sql`은 현장 착석 재시도의 중복 방문을 막는 키를 추가합니다. 범위와 후속 API는 [고객·매장 DB 계약](../../docs/architecture/customer-store-db-contract.md), [자리·시간·상태 계약](../../docs/architecture/seat-time-state-contract.md), [현장 방문·POS 계약](../../docs/architecture/rewait-walkin-pos-api.md)에 정리했습니다. 전체 논리 ERD를 자동으로 테이블화한 것은 아닙니다.

저장소 루트에서 `DATABASE_URL`을 설정한 뒤 `uv run --project apps/api python scripts/migrate_auth.py`를 실행합니다. 스크립트 이름은 초기 인증 작업에서 정해졌지만 숫자 순서의 **모든** 마이그레이션을 적용하고 `schema_migrations`에 이력을 남깁니다. 2026-12-03 로컬 PostgreSQL 17의 개발·테스트 DB에 `0001`~`0008` 적용을 확인했습니다. 전체 마이그레이션은 별도 테스트 DB의 롤백되는 임시 스키마에서 제약 검증을 수행했습니다. 운영 DB에 적용했다는 의미는 아닙니다.

재현: `EATLOG_TEST_DATABASE_URL`을 로컬 테스트 DB로 지정하고 `apps/api/.venv/Scripts/python.exe tests/integration_schema.py`를 실행합니다. 테스트는 임시 스키마를 생성하고 전체 마이그레이션을 적용한 뒤 트랜잭션을 롤백합니다. 비밀값이나 실제 개인정보를 사용하지 않습니다.
