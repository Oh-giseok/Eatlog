# 고객·매장 공통 DB 구현 범위

갱신일: 2026-12-03. 기준: [논리 ERD](../../database/reference/eatlog-erd.dbml), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [결정·검토 사항](../decisions/open-questions.md). 로컬 `main`의 고객용 라우터 계약과 `kdk`의 인증 DB를 맞춘 물리 스키마다. 사용자 정책이 미정인 상태값·예약 승인 방식·자리 단위는 확정하지 않는다.

| 유즈케이스·화면 | API 모듈 | 마이그레이션의 주요 테이블 | 검증 |
| --- | --- | --- | --- |
| C01~C02·C04 / CM03·CM04·CM07 | `domains/discovery/store_discovery.py`, `store_search.py`, `store_detail.py` | `stores`, `store_images`, `media_assets`, `food_categories`, `menu_items`, `operating_hours`, `operating_exceptions` | 고객 라우터 모의 콜백 테스트, 전체 SQL 적용 테스트 |
| M01~M03 / B20·B26 | 매장 API 미연결 | 위 매장·메뉴 테이블, `operating_policies`, `seating_resources`, `floor_plan_versions`, `floor_plan_placements`, `seating_blocks` | 매장 ID가 다른 배치도·자리·정책 연결 거부 |
| C05~C06 / CM08~CM10·CM26 | `domains/booking/customer_reservations.py` | `reservations`, `reservation_events`, `seat_allocations`, `operating_policies` | 정책 매장 일치, 동일 자리 시간 중복·차단 구간 거부 |
| C07 / CM11·CM12 | `domains/booking/customer_waitlist.py` | `waitlist_entries`, `waitlist_events`, `visits` | 동일 계정·매장 활성 대기 중복 거부 |
| M04~M05 / B02·B03·B04 | 매장 API 미연결 | `reservations`, `waitlist_entries`, `visits`, `visit_events`, `seat_allocations` | 예약/대기와 실제 방문 ID 분리, 한 예약/대기에서 방문 중복 거부 |
| C08·M06·M08~M09 / CM15·B07·B35 | `domains/customer_crm/visit_history.py`; 매장 API 미연결 | `store_customers`, `visit_customers`, `sales_orders`, `sales_order_items`, `item_customer_attributions`, `payments`, `payment_adjustments`, `service_requests`, `customer_notes` | 익명 방문에 계정·고객 생성 불필요, 주문·방문의 매장 일치, 가상 POS 입력 키 중복 거부 |

## 적용한 데이터 경계

- `accounts`는 EatLog 로그인 계정이다. `store_customers`는 특정 매장의 식별 고객이다. 매장별 식별 고객은 계정 없이도 존재할 수 있다. 익명 방문은 `visits` 행만으로 표현하며 가짜 계정·고객을 만들지 않는다.
- `reservations`·`waitlist_entries`는 신청/대기 기록이다. 실제 입장이 확인된 경우에만 `visits`를 만든다. 한 방문은 예약과 대기 중 하나만 연결하거나 둘 다 없이 현장 방문으로 기록한다. 취소·노쇼는 방문으로 만들지 않는다.
- 매장별 업무 테이블에는 `store_id`를 두고 주요 관계에 복합 FK를 적용한다. 요청한 계정의 본인 범위·직원의 유효 소속/역할 검사는 여전히 API와 DB 조회에서 수행해야 한다. DB의 외래 키만으로 읽기 권한이 생기지 않는다.
- `seat_allocations.is_blocking`은 점유 제약에 사용하는 저장 상태다. 트리거가 같은 자리·부모/자식 자리·차단 구간의 시간 중복을 매장 단위 트랜잭션 잠금 후 거부한다. 예약 변경·취소 시 이 값을 업무 트랜잭션에서 함께 갱신해야 한다. 다단계 부모 관계와 배치도 버전 전환 정책은 아직 정하지 않았다.
- `waitlist_entries.is_active`는 동일 계정·매장의 활성 신청 중복을 막는다. 취소·입장 처리 시 업무 트랜잭션에서 해제해야 한다. `sales_orders`·`payments`·`payment_adjustments`의 `source_key`는 가상 POS 재시도 중복을 막기 위한 매장 범위 키다. 키 생성 규칙과 환불 한도·금액 합산 검증은 후속 업무 로직이 필요하다.
- `item_customer_attributions`는 **같은 방문**의 주문 항목과 식별 고객만 연결할 수 있다. 단체 주문을 대표 예약자에게 자동 귀속하지 않는다. 메뉴·사진은 자체 가상 매장의 데이터이며 외부 식당 API의 정보를 예약 가능한 자체 매장으로 자동 변환하지 않는다.

## 남은 연결 작업

현재 고객용 파일은 라우터 생성 함수와 의존성 인터페이스이며 `apps/api/src/eatlog_api/main.py`에 등록되지 않았다. 실제 SQL 저장소, 로그인 계정 의존성, 매장 소속 재검증, 화면 호출 연결도 없다. 고객 테스트 25개는 모의 콜백 기반으로 통과했으며 DB 저장·권한을 검증하지 않는다. `tests/integration_schema.py`는 전체 마이그레이션을 임시 PostgreSQL 스키마에 적용하고 DB 제약만 검증한다.

예약 확정·취소·노쇼 시간, 테이블/좌석 단위, 대기 호출 만료, 매장 직원 역할, 포스 환불 규칙을 [결정 목록](../decisions/open-questions.md)에 따라 팀에서 정한 뒤 상태 전이와 API 트랜잭션을 구현한다. 홍지수의 `store_crm_rules.py`는 현재 `main`에 없고 `origin/jisoo`에만 있어 이 문서는 매장 API가 구현됐다고 표시하지 않는다.
