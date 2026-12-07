# 검증

2026-12-07 3~6단계 백엔드 및 AI 인계 전 검증: 로컬 전용 `*_test` DB에 `0001`~`0020` 적용 상태를 확인하고 `tests/integration_schema.py`의 새 스키마·기존 데이터 이행 검증을 통과했다. `tests/`의 139건과 `tests/customer/`의 44건이 모두 통과했으며 `apps/web`의 `npm.cmd run build`도 통과했다. 검증 범위는 예약·웨이팅·방문·CRM·불편 접수·리뷰·AI 세션·읽기 도구·실행 기록을 포함한다. 실제 외부 AI 공급자 호출과 두 역할의 브라우저 연속 시연은 별도 확인 대상이다. 검증용 가상 대기 시드는 전용 테스트 DB에서 반복 실행 시 3건 최초 삽입, 두 번째 실행 0건을 확인했다.

2026-12-07 1D 영업시간 검증: 전용 `eatlog_test` DB에서 `tests.test_store_onboarding` 7건과 예약·웨이팅·착석·고객 조회를 포함한 관련 64건이 통과했다. CRM 설정 주간 영업/브레이크·날짜 예외 저장과 POS 동일 조회, 예약 시간 계산의 특별 영업·휴무 반영, 자정 넘김·중복 구간·타 매장 거부를 확인했다. [1D 계약](../docs/architecture/store-hours-1d-contract.md). 실제 브라우저 화면 연결은 기석 작업본 인수 후 검증한다.

2026-12-07 1C 메뉴·이미지 검증: 전용 `eatlog_test` DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_onboarding -v` 6건 통과. 새 메뉴·가격·판매 상태의 POS 조회, 서버 가격 주문·과거 주문 ID/이름/단가 보존, 영구 삭제·동일 주문 재시도·새 주문 거부, 이미지 파일 WebP 변환·공유 참조·마지막 참조 삭제·비공개/공개 고객 접근 경계를 포함한다. `0013`은 `tests/integration_schema.py`의 새 DB·기존 DB 이행에서 확인했다. `apps/api/.venv/Scripts/python.exe -m unittest tests.test_seat_lifecycle_flow tests.customer.test_store_detail tests.customer.test_postgres_reads -q` 회귀 16건도 통과했다. 이 테스트의 매장 공개는 테스트 DB 직접 변경으로만 시뮬레이션했으며 공개 API 구현을 뜻하지 않는다. 실제 웹 화면 연결은 별도 작업이다.

2026-12-07 1A·1B DB 통합 검증: Docker Compose PostgreSQL의 **전용 `eatlog_test` DB**에서 기존 마이그레이션 `0001`~`0012` 적용 상태를 확인했다. `EATLOG_TEST_DATABASE_URL`을 이 DB로 지정한 뒤 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_onboarding -v` 4건, `apps/api/.venv/Scripts/python.exe tests/integration_schema.py`의 새 스키마·0009→0012 이행, `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_reservation_writes tests.test_store_waitlist_calls tests.test_seat_lifecycle_flow -q` 38건이 통과했다. 테이블·배치도 설정/발행, POS 같은 테이블 조회, 착석 중 변경 거부, 권한·중복과 기존 예약·웨이팅·POS 경계를 포함한다. CRM 설정·POS 화면의 실제 브라우저 연결은 별도 확인 대상이다.

2026-12-04 V22 예약·웨이팅 화면 연결: `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_reservation_writes tests.test_store_waitlist_calls tests.test_seat_lifecycle_flow -q`를 로컬 DB URL로 실행해 38건 통과. 신규 검사에는 고객 예약 API→매장 예약 목록(입장 전 POS 방문 없음), 이름·연락처 전화 예약 재시도, 익명 현장 웨이팅 접수→호출→입장 후 방문이 포함됩니다. POS 직접 현장 착석은 기존 `tests.test_seat_lifecycle_flow`에서 검증합니다. `apps/web`에서 `npm.cmd run build` 통과. 실제 브라우저 두 계정 시현은 남아 있습니다.

2026-12-04 CRM·가상 POS 6~7단계: `0012`까지 적용한 별도 `EATLOG_TEST_DATABASE_URL`에서 `apps/api/.venv/Scripts/python.exe tests/integration_schema.py`와 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_reservation_writes tests.test_store_waitlist_calls tests.test_seat_lifecycle_flow tests.customer.test_postgres_reads tests.customer.test_visit_history -q`를 실행했습니다. 새 0001~0012 스키마·기존 0009→0012 이행과 API 42건이 통과했습니다. 예약→입장→고객 이력/CRM→주문 수정→분할 결제→퇴장, 익명 현장 방문, 중복 키, 첫 결제 후 변경 차단, 좌석 동시 요청을 포함합니다. 재현 절차는 [팀원 인계서](../docs/team/crm-pos-backend-handoff-2026-12-04.md)에 있습니다.

2026-12-04 주문·결제 4~5단계: `tests.test_seat_lifecycle_flow`는 같은 매장 활성 메뉴 ID·수량만으로 서버 가격을 계산하고, 가격 조작·타 매장/비활성 메뉴를 거부하며, 가격 변경 후에도 동일 재시도 키로 주문을 복제하지 않는지 확인합니다. 전체/분할 결제를 확인 고객 둘과 미귀속 한 건으로 기록해 CRM 통화별 전체·개인·미귀속 금액과 고객 본인 이력을 비교하고, 초과 결제·재시도 본문 변경·방문 밖 고객 귀속을 거부합니다.

2026-12-04 방문·CRM 2~3단계: `0011`은 방문 확인 직원과 고객 계정의 스냅샷을 분리합니다. `tests/integration_schema.py`로 새 0001~0011과 기존 0009→0011 이행을 확인하고, `tests.test_store_reservation_writes`, `tests.test_store_waitlist_calls`, `tests.test_seat_lifecycle_flow`, `tests.customer.test_postgres_reads`를 별도 테스트 DB에서 실행해 예약 입장·본인 이력·CRM 권한/메모·취소/노쇼 경계를 확인합니다. POS 결제 고객 귀속과 화면은 아직 검증 범위가 아닙니다.

2026-12-04 DB 1단계: `tests/integration_schema.py`는 임시 스키마에서 전체 0001~0010 적용과 기존 방문·주문·결제 행을 보존한 0009→0010 업그레이드를 모두 롤백 검증합니다. 방문당 대표 고객 유일성과 결제 귀속의 결제·주문·방문·매장 일치도 검사합니다. 별도 테스트 DB에 0010을 적용한 뒤 `tests.test_seat_lifecycle_flow` 5건으로 기존 방문·가상 POS API 호환성을 확인했습니다. 예약 고객 연결·결제별 고객 귀속 API의 구현 검증은 다음 단계입니다.

A02·M01의 신규 매장 등록→CRM 진입 API는 `0009`까지 적용한 별도 `*_test` DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_onboarding -v`로 확인합니다. 신규 소셜 계정, 원자적 매장·owner 생성, 재시도·동시 요청 중복 방지, 타 계정 접근 거부, 고객 비공개 경계를 검증합니다.

A01~A02의 인증·권한 계약을 `test_auth_contract.py`와 `integration_auth.py`로 검증합니다. 저장소 루트에서 `uv run --project apps/api python -m unittest discover -s tests -p test_auth_contract.py -v`를 실행합니다. 실제 DB 검증은 별도의 `*_test` PostgreSQL 데이터베이스에 마이그레이션을 적용하고 `EATLOG_TEST_DATABASE_URL`을 지정한 뒤 `uv run --project apps/api python tests/integration_auth.py -v`를 실행합니다. 시드 계정 검증은 가상 계정을 심은 DB와 개인 `.private` 코드 파일을 준비한 뒤 `uv run --project apps/api python tests/smoke_seed_auth.py`로 실행합니다. 통합 테스트는 가상 계정·매장 행을 테스트 DB에 남깁니다. 자세한 결과는 [인증 구현 현황](../docs/architecture/auth-implementation.md)을 참조합니다.

고객 라우터의 `tests/customer/`에는 모의 콜백 계약 테스트와 PostgreSQL 조회·예약/웨이팅 저장 테스트가 있습니다. `EATLOG_TEST_DATABASE_URL`을 지정하고 `uv run --project apps/api python tests/integration_schema.py`를 실행하면 전체 SQL을 별도의 임시 스키마에 적용하고 다른 매장 FK, 자리 중복·차단, 활성 대기 중복, 호출 웨이팅의 차단 배정·방문 연결, 명시적 재웨이팅의 원예약 소유권, 익명 방문, 가상 POS 중복 키를 검증한 뒤 롤백합니다. 이 스키마 테스트는 매장 호출·입장 API나 동시 요청 경쟁을 검증하지 않습니다.

매장 예약 지각 API는 `EATLOG_TEST_DATABASE_URL`에 `0007`까지 적용한 뒤 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_reservation_writes -v`로 검증합니다. 테스트는 트랜잭션을 롤백하며 유예 경계·자리 해제·늦은 입장·수동 노쇼·권한·중복 요청을 확인합니다.

매장 웨이팅 호출·만료·재호출 API는 같은 테스트 DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_waitlist_calls -v`로 검증합니다. 대기 순서, 예약 자리 차단, 앱 고객 재응대, 호출 만료와 재호출을 확인합니다.

고객 명시적 재웨이팅과 매장 웨이팅 입장·현장 착석·가상 POS의 교차 흐름은 `0008`까지 적용한 테스트 DB에서 `apps/api/.venv/Scripts/python.exe -m unittest tests.test_seat_lifecycle_flow -v`로 검증합니다. 원예약 보존·CRM 경과, 익명/확인 고객 방문, 자리 차단·퇴장 해제, 같은 방문의 주문·결제와 재시도 키를 확인합니다. `test_reservation_expiry_rewait_call_recall_admit_pos_and_departure`는 예약 유예 만료부터 고객 재웨이팅·매장 호출·재호출·실제 입장·POS·퇴장까지 한 흐름으로 확인합니다.
