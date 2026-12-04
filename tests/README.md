# 검증

A02·M01의 신규 매장 등록→CRM 진입 API는 `0009`까지 적용한 별도 `*_test` DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_onboarding -v`로 확인합니다. 신규 소셜 계정, 원자적 매장·owner 생성, 재시도·동시 요청 중복 방지, 타 계정 접근 거부, 고객 비공개 경계를 검증합니다.

A01~A02의 인증·권한 계약을 `test_auth_contract.py`와 `integration_auth.py`로 검증합니다. 저장소 루트에서 `uv run --project apps/api python -m unittest discover -s tests -p test_auth_contract.py -v`를 실행합니다. 실제 DB 검증은 별도의 `*_test` PostgreSQL 데이터베이스에 마이그레이션을 적용하고 `EATLOG_TEST_DATABASE_URL`을 지정한 뒤 `uv run --project apps/api python tests/integration_auth.py -v`를 실행합니다. 시드 계정 검증은 가상 계정을 심은 DB와 개인 `.private` 코드 파일을 준비한 뒤 `uv run --project apps/api python tests/smoke_seed_auth.py`로 실행합니다. 통합 테스트는 가상 계정·매장 행을 테스트 DB에 남깁니다. 자세한 결과는 [인증 구현 현황](../docs/architecture/auth-implementation.md)을 참조합니다.

고객 라우터의 `tests/customer/`에는 모의 콜백 계약 테스트와 PostgreSQL 조회·예약/웨이팅 저장 테스트가 있습니다. `EATLOG_TEST_DATABASE_URL`을 지정하고 `uv run --project apps/api python tests/integration_schema.py`를 실행하면 전체 SQL을 별도의 임시 스키마에 적용하고 다른 매장 FK, 자리 중복·차단, 활성 대기 중복, 호출 웨이팅의 차단 배정·방문 연결, 명시적 재웨이팅의 원예약 소유권, 익명 방문, 가상 POS 중복 키를 검증한 뒤 롤백합니다. 이 스키마 테스트는 매장 호출·입장 API나 동시 요청 경쟁을 검증하지 않습니다.

매장 예약 지각 API는 `EATLOG_TEST_DATABASE_URL`에 `0007`까지 적용한 뒤 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_reservation_writes -v`로 검증합니다. 테스트는 트랜잭션을 롤백하며 유예 경계·자리 해제·늦은 입장·수동 노쇼·권한·중복 요청을 확인합니다.

매장 웨이팅 호출·만료·재호출 API는 같은 테스트 DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_waitlist_calls -v`로 검증합니다. 대기 순서, 예약 자리 차단, 앱 고객 재응대, 호출 만료와 재호출을 확인합니다.

고객 명시적 재웨이팅과 매장 웨이팅 입장·현장 착석·가상 POS의 교차 흐름은 `0008`까지 적용한 테스트 DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_seat_lifecycle_flow -v`로 검증합니다. 원예약 보존·CRM 경과, 익명/확인 고객 방문, 자리 차단·퇴장 해제, 같은 방문의 주문·결제와 재시도 키를 확인합니다. `test_reservation_expiry_rewait_call_recall_admit_pos_and_departure`는 예약 유예 만료부터 고객 재웨이팅·매장 호출·재호출·실제 입장·POS·퇴장까지 한 흐름으로 확인합니다.
