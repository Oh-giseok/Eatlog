# 고객·매장 공통 DB 구현 범위

갱신일: 2026-12-03. 기준: [논리 ERD](../../database/reference/eatlog-erd.dbml), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [결정·검토 사항](../decisions/open-questions.md). 공통 인증과 고객용 PostgreSQL API·매장 상태 판단 규칙을 공유하는 물리 스키마다. 사용자 정책이 미정인 예약 승인 방식·자리 단위는 확정하지 않는다. 호출 좌석과 지각자의 명시적 재웨이팅은 [자리·시간·상태 계약](seat-time-state-contract.md)을 따른다.

| 유즈케이스·화면 | API 모듈 | 마이그레이션의 주요 테이블 | 검증 |
| --- | --- | --- | --- |
| C01~C02·C04 / CM03·CM04·CM07 | `domains/discovery/store_discovery.py`, `store_search.py`, `store_detail.py` | `stores`, `store_images`, `media_assets`, `food_categories`, `menu_items`, `operating_hours`, `operating_exceptions` | 고객 라우터 모의 콜백 테스트, 전체 SQL 적용 테스트 |
| M01~M03 / B20·B26 | 매장 API 미연결 | 위 매장·메뉴 테이블, `operating_policies`, `seating_resources`, `floor_plan_versions`, `floor_plan_placements`, `seating_blocks` | 매장 ID가 다른 배치도·자리·정책 연결 거부 |
| C05~C06 / CM08~CM10·CM26 | `domains/booking/customer_reservations.py` | `reservations`, `reservation_events`, `seat_allocations`, `operating_policies` | 정책 매장 일치, 동일 자리 시간 중복·차단 구간 거부 |
| C07 / CM11·CM12 | `domains/booking/customer_waitlist.py`, `booking_writes.py` | `waitlist_entries`, `waitlist_events`, `visits`, `seat_allocations` | 동일 계정·매장 활성 대기 중복, 호출 자리 중복·원예약 소유권 거부 |
| M04~M05 / B02·B03·B04 | `domains/store_crm_rules.py`; 매장 쓰기 API 미연결 | `reservations`, `waitlist_entries`, `visits`, `visit_events`, `seat_allocations` | 예약/대기와 실제 방문 ID 분리, 호출 배정의 방문 ID 일치 |
| C08·M06·M08~M09 / CM15·B07·B35 | `domains/customer_crm/visit_history.py`; 매장 API 미연결 | `store_customers`, `visit_customers`, `sales_orders`, `sales_order_items`, `item_customer_attributions`, `payments`, `payment_adjustments`, `service_requests`, `customer_notes` | 익명 방문에 계정·고객 생성 불필요, 주문·방문의 매장 일치, 가상 POS 입력 키 중복 거부 |

## 적용한 데이터 경계

- `accounts`는 EatLog 로그인 계정이다. `store_customers`는 특정 매장의 식별 고객이다. 매장별 식별 고객은 계정 없이도 존재할 수 있다. 익명 방문은 `visits` 행만으로 표현하며 가짜 계정·고객을 만들지 않는다.
- `reservations`·`waitlist_entries`는 신청/대기 기록이다. 실제 입장이 확인된 경우에만 `visits`를 만든다. 한 방문은 예약과 대기 중 하나만 연결하거나 둘 다 없이 현장 방문으로 기록한다. 취소·노쇼는 방문으로 만들지 않는다.
- 매장별 업무 테이블에는 `store_id`를 두고 주요 관계에 복합 FK를 적용한다. 요청한 계정의 본인 범위·직원의 유효 소속/역할 검사는 여전히 API와 DB 조회에서 수행해야 한다. DB의 외래 키만으로 읽기 권한이 생기지 않는다.
- `seat_allocations.is_blocking`은 점유 제약에 사용하는 저장 상태다. 트리거가 같은 자리·부모/자식 자리·차단 구간의 시간 중복을 매장 단위 트랜잭션 잠금 후 거부한다. 예약 변경·취소 시 이 값을 업무 트랜잭션에서 함께 갱신해야 한다. 다단계 부모 관계와 배치도 버전 전환 정책은 아직 정하지 않았다.
- `waitlist_entries.is_active`는 동일 계정·매장의 활성 신청 중복을 막는다. 취소·입장 처리 시 업무 트랜잭션에서 해제해야 한다. `sales_orders`·`payments`·`payment_adjustments`의 `source_key`는 가상 POS 재시도 중복을 막기 위한 매장 범위 키다. 키 생성 규칙과 환불 한도·금액 합산 검증은 후속 업무 로직이 필요하다.
- `item_customer_attributions`는 **같은 방문**의 주문 항목과 식별 고객만 연결할 수 있다. 단체 주문을 대표 예약자에게 자동 귀속하지 않는다. 메뉴·사진은 자체 가상 매장의 데이터이며 외부 식당 API의 정보를 예약 가능한 자체 매장으로 자동 변환하지 않는다.

## 남은 연결 작업

현재 고객용 PostgreSQL 조회·예약/웨이팅 쓰기 라우터는 `apps/api/src/eatlog_api/main.py`에 등록되어 있다. 매장 운영은 순수 상태 판단 함수와 읽기 라우터가 있으나 호출·입장·현장 착석 쓰기 API는 아직 없다. 매장 읽기 라우터도 역할 정책이 정해지기 전까지 메인 앱에 등록되지 않는다. 프론트 화면 호출 연결도 남아 있다. `tests/integration_schema.py`는 전체 마이그레이션을 임시 PostgreSQL 스키마에 적용하고 DB 제약을 검증한다.

예약 확정·취소·노쇼 시간, 테이블/좌석 단위, 대기 호출 만료, 매장 직원 역할, 포스 환불 규칙을 [결정 목록](../decisions/open-questions.md)에 따라 팀에서 정한 뒤 매장 상태 전이와 API 트랜잭션을 구현한다. `store_crm_rules.py`는 현재 `main`에 있지만 저장·권한·매장 쓰기 API는 제공하지 않는다.
