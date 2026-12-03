# 명시적 재웨이팅과 현장 방문·가상 POS 계약

갱신일: 2026-12-03. 범위: C07·M04·M06·M08·M17, 1번 와이어프레임 CM11·CM12·B04·B35. [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)와 [자리·시간·상태 계약](seat-time-state-contract.md)을 따른다.

## 고객의 명시적 재웨이팅

기존 `POST /customer/me/waitlist`에 선택 필드 `origin_reservation_id`를 추가했다. 고객이 직접 신청할 때만 원예약 ID를 보내며, 서버는 같은 매장·같은 계정의 `grace_expired` 예약인지 매장 단위 잠금과 예약 행 잠금 아래 확인한다. 신청 가능 조건·순번은 일반 웨이팅과 동일하다. 새 `waitlist_entries.origin_reservation_id`와 신청 이벤트를 만들고 원예약 상태·이벤트는 변경하지 않는다. 응답과 본인 웨이팅 조회에도 원예약 ID를 반환한다. `GET /stores/{store_id}/reservations/{reservation_id}/journey`는 매장 권한 아래 원예약 상태·이벤트와 명시적으로 연결된 새 웨이팅 건·이벤트를 함께 반환한다. `0007`은 같은 매장·같은 앱 계정의 원예약만 참조하도록 FK를 강제한다.

## 현장 착석·퇴장·가상 POS

| 경로 | 입력·저장 결과 |
| --- | --- |
| `POST /stores/{store_id}/visits/walk-in` | `source_key`, `table_id`, `party_size`, 선택 `verified_store_customer_id`. 실제 `visits(entry_channel=walk_in)`와 같은 `visit_id`의 차단 `seat_allocations`를 한 트랜잭션에 기록한다. 직원이 확인한 활성 매장 고객 ID만 `visit_customers`에 연결한다. 값이 없으면 익명 방문이며 계정·매장 고객 행을 만들지 않는다. |
| `GET /stores/{store_id}/visits/{visit_id}` | 방문·테이블·확인된 고객과 같은 방문의 주문·결제 목록을 조회한다. |
| `POST /stores/{store_id}/visits/{visit_id}/orders` | `source_key`, `currency`, 메뉴 이름·수량·가격·할인 배열. `sales_orders.visit_id`와 `sales_order_items.visit_id`를 같은 방문으로 저장한다. |
| `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments` | `source_key`, `amount`, `method_code`. URL의 매장·방문에 속한 주문만 결제한다. 누적 결제금액이 주문 금액을 넘으면 거부하고 완납 시 주문을 `paid`로 표시한다. |
| `POST /stores/{store_id}/visits/{visit_id}/depart` | 방문을 `completed`로 바꾸고 `completed_at`·방문 이벤트를 기록하며 차단 배정을 해제한다. 재요청은 중복 이벤트를 만들지 않는다. |

현장 착석은 운영시간·발행 배치도·인원·기존 예약/배정 충돌을 매장 잠금 아래 재검사한다. 열린 현장 방문의 배정 종료는 DB의 `infinity`로 저장해 **퇴장 전까지** 고객 예약을 막는다. 따라서 그 테이블에 미래 예약이 이미 있으면 현장 착석을 거부한다. 퇴장 시 실제 종료 시각으로 배정 종료를 갱신한다. 미래 예약과 현장 고객의 예상 체류시간을 조정하는 운영 정책은 별도 결정 사항이다.

모든 매장 경로는 서버 세션과 유효한 매장 소속·매장 ID를 확인한다. 현재 최소 권한은 `owner` 또는 착석·퇴장 `seating.manage`, POS 쓰기 `pos.manage`, 방문 조회 `visits.read`, 예약 경과 조회 `reservations.manage` 권한이다. 역할별 전체 권한 표준은 미결정이다. `source_key`는 클라이언트가 한 업무 동작마다 새로 만들고 네트워크 재시도에는 그대로 보내야 한다. 같은 키의 같은 요청은 기존 ID를 반환하며 다른 내용이면 충돌로 거부한다. `0008`은 현장 방문 중복 키를 DB에서 제한하고 기존 `0006`은 주문·결제 중복 키를 제한한다.

검증: `tests/test_seat_lifecycle_flow.py`는 원예약 보존·신청 순번·CRM 경과, 익명/확인 고객 방문, 예약 차단, 같은 방문의 주문·결제, 재시도, 퇴장 해제와 매장 권한을 실제 API·PostgreSQL로 검증한다. 한 테스트는 예약 유예 만료부터 재웨이팅·호출·만료·재호출·[웨이팅 실제 입장](store-waitlist-call-api.md)·결제·퇴장까지 연속 호출하고, 원예약/호출 만료는 방문이 아니며 입장 때만 방문 1건이 생기는지 확인한다. `tests/integration_schema.py`는 `0008`의 방문 중복 키 제약을 포함해 전체 마이그레이션을 임시 스키마에서 검증한다.
