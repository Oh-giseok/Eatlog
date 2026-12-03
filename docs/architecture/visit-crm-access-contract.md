# 방문·CRM 조회 권한 검토안

갱신일: 2026-12-03. 상태: **검토안**. A01~A02 로그인·매장 접근 API와 C08·M06·M09 방문/CRM 화면을 연결할 때 적용할 권한 기준이다. 상세 화면·역할별 열람 범위는 아직 확정되지 않았다.

| 흐름 | 권한·조회 기준 | 관련 데이터 |
| --- | --- | --- |
| 고객 CM15 방문 이력 | 서버 세션의 `account_id`로 계정을 확인한다. 예약자라는 이유만으로 방문·단체 주문을 자동 공개하지 않는다. 본인으로 확인되어 연결된 `store_customers`와 `visit_customers`의 실제 방문만 조회한다. | `accounts`, `store_customers`, `visit_customers`, `visits` |
| 고객 이용 메뉴 | 동일 `visit_id`의 `item_customer_attributions`가 해당 식별 고객을 가리킬 때만 개인 메뉴로 표시한다. | `sales_orders`, `sales_order_items`, `item_customer_attributions` |
| 매장 B07·B35 CRM/가상 POS | `GET /auth/stores/{store_id}/access`에 준하는 서버 측 유효 소속·역할 검사를 매 요청에 다시 한다. 경로의 `store_id`와 예약·방문·주문·결제·고객의 `store_id`를 일치시킨다. | `store_staff`, `visits`, `store_customers`, `sales_orders`, `payments` |
| 익명 현장 방문 | `visits`에 식별 고객 없이 기록한다. 매장 CRM의 방문 건수에는 포함할 수 있으나 임의의 EatLog 계정이나 매장 고객으로 승격하지 않는다. | `visits` |
| 취소·노쇼 | 실제 입장이 없으면 방문을 만들지 않는다. 예약·대기 상태만 남긴다. | `reservations`, `waitlist_entries` |

## 검증용 데이터와 기대 결과

| 시나리오 | 기대 결과 |
| --- | --- |
| T01: 고객 A가 다른 고객 B의 방문 ID를 요청 | 404 또는 권한 거부; B의 주문 내용 미노출 |
| T02: 매장 X 직원이 매장 Y의 방문·주문 ID를 요청 | 유효 소속·역할 검사와 매장 ID 일치 검사에서 거부 |
| T03: 취소 예약과 노쇼 예약 | `visits`가 생성되지 않음 |
| T04: 익명 현장 방문 | 계정·`store_customers` 없이 `visits` 생성 가능 |
| T05: 예약 방문과 매장 POS 결제 | 동일 `visit_id`로 주문을 연결하고 재시도 `source_key` 중복 저장 거부 |
| T06: 단체 주문 | 귀속 근거가 없는 메뉴를 대표 예약자의 개인 식사 이력으로 표시하지 않음 |

현재 [DB 마이그레이션](../../database/migrations/README.md)은 매장 일치·익명 방문·중복 키의 저장 제약을 갖춘다. [현장 방문·POS API](rewait-walkin-pos-api.md)는 매장 직원의 최소 권한, 현장 착석·방문 연결·가상 POS 쓰기 트랜잭션을 구현했다. 전체 역할별 조회 정책과 회원 연결의 과거 이력 공개 조건은 별도 결정이 필요하다.
