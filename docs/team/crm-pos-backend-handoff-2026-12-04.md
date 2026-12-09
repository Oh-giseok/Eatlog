# 2026-12-04 CRM·가상 POS 백엔드 인계

## 적용 범위와 화면

1번 와이어프레임의 고객 이용 이력 CM15, 매장 방문 등록 B04, CRM B07, 주문·결제 B35를 기준으로 C08·M04·M06~M09·M17을 연결했다. 2번 와이어프레임은 화면 배치 참고안이다. 고객·매장 **API/DB**는 예약 입장 → 동일 방문의 본인 이력·CRM → 메뉴 주문 → 결제 전 주문 수정/취소 → 분할 결제 → 퇴장을 검증했다. 화면 연결, 직원 역할별 기본 권한표, 환불·쿠폰은 아직 구현 범위가 아니다.

## 팀원 로컬 재현

1. 최신 `main`을 받아 `.env.example`을 참고해 개인 `.env`의 `DATABASE_URL`을 로컬 PostgreSQL `eatlog` DB로 설정한다. 실제 키·개인정보를 Git에 넣지 않는다. DB·API 실행은 기존 [개발환경 안내](../../README.md)를 따른다.
2. 프로젝트 루트에서 `apps/api/.venv/Scripts/python.exe scripts/migrate_auth.py`를 실행한다. 이 스크립트는 `0001`부터 `0012`까지 순서대로 적용하고 `schema_migrations`에 기록한다. 기존 DB에는 `0010` 방문/결제 귀속, `0011` 방문 당시 확인 계정, `0012` 주문 변경 이력이 추가된다. 재실행 시 이미 적용된 파일은 건너뛴다.
3. API 검증은 **별도 테스트 DB**를 `EATLOG_TEST_DATABASE_URL`에 지정한 뒤 프로젝트 루트에서 아래 명령을 실행한다. 운영·공용 DB를 테스트 URL로 지정하지 않는다.

```powershell
apps/api/.venv/Scripts/python.exe tests/integration_schema.py
apps/api/.venv/Scripts/python.exe -m unittest tests.test_store_reservation_writes tests.test_store_waitlist_calls tests.test_seat_lifecycle_flow tests.customer.test_postgres_reads tests.customer.test_visit_history -q
```

`integration_schema.py`는 새 0001~0012 스키마와 기존 0009→0012 이행을 임시 스키마에서 확인한다. API 테스트는 트랜잭션을 롤백한다. 로컬 실행 결과는 스키마 검증 통과, 관련 42개 테스트 통과다.

## API 계약

요청은 로그인 세션의 HttpOnly 쿠키를 사용한다. 매장 쓰기 경로는 유효한 `store_staff` 소속과 명시 권한을 API에서 확인한다. 주문·결제·변경은 `pos.manage`, CRM 조회는 `visits.read` 및 필요한 `crm.customers.read` 권한을 요구한다. 다른 매장/방문 데이터 연결은 거부한다. UUID는 예시 자리표시자다.

| 작업 | HTTP 경로 | 요청 JSON | 성공 응답의 핵심 |
| --- | --- | --- | --- |
| 예약 입장 | `POST /stores/{store_id}/reservations/{reservation_id}/admit` | 기존 예약 입장 계약 | `visit_id`와 실제 방문 상태 |
| 고객 본인 이력 | `GET /customer/me/visits` | 없음 | 본인 확인 방문만 조회, 개인 귀속 결제액 |
| 매장 CRM 방문 | `GET /stores/{store_id}/crm/visits/{visit_id}` | 없음 | 같은 `visit_id`, 방문 전체·고객별·미귀속 금액 |
| 주문 | `POST /stores/{store_id}/visits/{visit_id}/orders` | `{"source_key":"order-1","items":[{"menu_item_id":"<uuid>","quantity":2}]}` | `order_id`, `visit_id`, `net_amount`, `currency` |
| 주문 수정 | `PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id}` | `{"source_key":"edit-1","items":[{"menu_item_id":"<uuid>","quantity":1}]}` | `order_id`, `visit_id`, `status`, `net_amount`, `currency` |
| 주문 취소 | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel` | `{"source_key":"cancel-1"}` | `order_id`, `visit_id`, `status:"cancelled"`, `net_amount`, `currency` |
| 결제 | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments` | `{"source_key":"pay-1","amount":"5000.00","method_code":"cash","visit_customer_id":"<uuid or null>"}` | `payment_id`, `order_id`, `visit_id`, `visit_customer_id` |
| 퇴장 | `POST /stores/{store_id}/visits/{visit_id}/depart` | 기존 퇴장 계약 | 같은 `visit_id`의 완료 상태 |

고객 이력과 CRM의 정확한 GET 경로·응답 필드 정의는 해당 라우터와 OpenAPI `/openapi.json`이 기준이다. 메뉴 ID·수량만 주문에 보내며 클라이언트 단가·할인액은 422다. 주문 수정 시 현재 서버 가격으로 다시 계산한다. 취소는 결제 전만 허용하고 주문/항목을 `cancelled`로 남긴다. 첫 결제 뒤 수정·취소는 409다. 변경 전후 항목과 귀속 정보는 `sales_order_events`에 남는다. 같은 `source_key`와 동일 요청의 재시도는 같은 결과를 반환하고, 키 재사용에 다른 내용은 409다.

주요 오류의 `detail.code`: `STORE_ACCESS_DENIED`(403), `VISIT_NOT_FOUND`·`ORDER_NOT_FOUND`(404), `MENU_ITEM_UNAVAILABLE`, `ORDER_CHANGE_NOT_ALLOWED`, `ORDER_HAS_PAYMENT`, `ORDER_CHANGE_SOURCE_KEY_CONFLICT`, `ORDER_CANCELLED`, `PAYMENT_EXCEEDS_ORDER`, `PAYMENT_SOURCE_KEY_CONFLICT`(409). Pydantic 요청 형식 위반은 422다. 취소·노쇼는 `visits`로 집계하지 않고, 익명 방문에는 가짜 계정/고객을 만들지 않는다.

## 검증 결과와 담당 인계

`tests.test_store_reservation_writes`는 예약→입장→동일 방문 ID의 고객 이력·CRM→주문·수정→확인 고객과 익명으로 분할 결제→퇴장을 한 시나리오로 검증한다. `tests.test_seat_lifecycle_flow`는 변경 전후 이력, 첫 결제 후 변경 차단, 재시도, 익명 현장 방문을 확인한다. 동시 입장·호출 경쟁 테스트는 한 테이블에 한 건만 남기는지 확인한다. 화면은 이 계약을 붙인 뒤 고객/매장 양쪽에서 직접 시현해야 한다.

현재 결제 귀속은 **결제 건별** 확인 고객 또는 미귀속이다. 일행 총액을 예약자에게 자동 배분하지 않는다. 환불·분할 환불, 직원 초대 및 역할별 기본 권한, 쿠폰·멤버십 정책은 [결정 목록](../decisions/open-questions.md)의 후속이다.

## 2026-12-09 문정님 POS 추가 주문 연결

- 첫 주문은 기존 `POST /stores/{store_id}/visits/{visit_id}/orders`를 사용하고 반환된 `order_id`를 유지한다.
- 같은 방문의 결제 전 추가 주문은 `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items`에 `{"source_key":"<새 UUID>","items":[{"menu_item_id":"<uuid>","quantity":2}]}`를 보낸다. `201` 응답의 `net_amount`는 **누적 주문 합계**다. 해당 요청이 성공한 뒤 `GET /stores/{store_id}/visits/{visit_id}`를 다시 읽어 결제 금액과 내역을 갱신한다.
- 추가 주문 버튼은 결제 기록이 없는 `placed` 주문에만 연결한다. 같은 테이블의 미결제 주문이 여러 개 남은 기존 데이터는 임의로 합치지 않고 각 주문을 표시한다. 첫 결제 이후 추가는 `ORDER_HAS_PAYMENT`(409), 방문 종료·취소 주문은 `ORDER_CHANGE_NOT_ALLOWED`(409), 키 재사용 충돌은 `ORDER_CHANGE_SOURCE_KEY_CONFLICT`(409)로 안내한다.
- 고객 귀속·쿠폰·포인트는 결제 입력 시 기존 계약을 따른다. 서버는 현재 메뉴 가격으로 추가분을 계산하고 기존 메뉴의 주문 당시 가격은 유지한다. 새 마이그레이션은 없다. API/DB 검증은 [V57](../requirements/verification-scenarios.md), 브라우저 시현은 화면 연결 뒤 진행한다.
