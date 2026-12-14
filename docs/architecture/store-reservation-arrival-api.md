# 매장 예약 지각·입장·노쇼 API

갱신일: 2026-12-03. 범위: M04, C05~C06, 1번 와이어프레임 B02·B04 / CM10·CM15. [자리·시간·상태 계약](seat-time-state-contract.md)의 예약 부분을 구현한다. 앱 프론트 연동과 웨이팅 호출/현장 POS 쓰기는 별도 단계다.

2026-12-08 CRM 예약 목록 연결: `GET /stores/{store_id}/reservations`에 해당 예약 정책의 `grace_deadline`을 포함한다. 화면은 유예 전의 `confirmed` 건에 입장, 유예 종료 후 만료 처리를 표시한다. `grace_expired` 건에는 새 테이블 선택 후 입장과 사유 입력 후 수동 노쇼 확정을 제공한다. 버튼 노출은 편의 기능이며 API가 DB 시각·매장 권한·현재 상태를 다시 검사한다. 처리 후 예약 목록과 POS 좌석 조회를 새로 고친다. 자동 유예 만료 스케줄러는 없다.

| 매장 요청 | 동작 | 응답 |
| --- | --- | --- |
| `POST /stores/{store_id}/reservations/{reservation_id}/grace-expire` | 예약 시작 + 정책 `no_show_grace_minutes` 경과를 DB 시각으로 확인. `confirmed → grace_expired`, 방문 없는 예약 배정 해제, `reservation_events` 기록. 재요청은 이벤트를 늘리지 않음 | 예약 ID·매장 ID·상태·방문 ID(null) |
| `POST /stores/{store_id}/reservations/{reservation_id}/admit` | 유예 전에는 기존 예약 배정을 실제 방문과 연결. 유예 후에는 본문의 `table_id`를 요구하고 현재 영업시간·발행 배치도·수용 인원·시간 충돌을 다시 확인한 뒤 새 배정과 `visits`를 저장. `confirmed`가 이미 유예를 넘었다면 먼저 만료·자리 해제를 커밋하고 새 트랜잭션에서 입장을 시도해, 자리가 없어도 만료 상태가 유지됨 | 상태 `admitted`, 실제 `visit_id` |
| `POST /stores/{store_id}/reservations/{reservation_id}/no-show` | 본문 `{ "reason": "..." }` 필수. 유예 만료 후 직원이 노쇼로 확정하면 `no_show_assessed_at`, 처리자·사유·시각 이벤트를 저장. 방문을 만들지 않음 | 상태 `no_show` |

세 경로 모두 서버 세션과 유효한 매장 소속을 다시 확인한다. 현재 최소 권한은 매장 `owner` 또는 `store_staff.permissions`의 `reservations.manage: true`이다. 다른 역할의 권한 표준은 [미결정 목록](../decisions/open-questions.md)에 남긴다. 다른 매장 ID·비활성 계정/소속은 거부한다. 고객 예약 쓰기와 같은 매장 단위 advisory lock, 예약 행 잠금, PostgreSQL 트랜잭션을 사용한다. 같은 매장의 동시 입장 요청은 DB 잠금을 기다린 뒤 순서대로 최신 자리 가용성을 검사한다. 같은 자리를 차지하려는 두 요청 중 뒤 요청은 `TABLE_UNAVAILABLE`로 거부하며 자동 웨이팅 신청은 생성하지 않는다. 각 상태 변경의 상태·배정·방문·이벤트는 함께 커밋하거나 롤백한다.

예약 유예는 `scheduled_start`부터 시작하며 예약의 `scheduled_end`와 다르다. 예약 생성·변경 시 배정 종료는 `scheduled_end`와 유예 종료 중 늦은 시각으로 잡아, 유예가 예상 이용 시간보다 길어도 자리를 유지한다. `no_show_grace_minutes`가 없으면 유예 만료/지각 입장을 임의로 실행하지 않는다. 직원 노쇼는 유예 만료 뒤 사유가 있는 명시적 처리이며 영업 종료 자동 집계와 구분한다. 입장 후 예상 점유 시간을 초과할 때 배정 연장·후속 예약 조정 기준은 미결정이다. 2026-12-14부터 [자동 만료 작업](booking-auto-expiry-2026-12-14.md)이 같은 상태 전이를 수행한다.

검증: `tests/test_store_reservation_writes.py`에서 로컬 PostgreSQL 롤백 픽스처와 실제 FastAPI 라우트로 유예 경계, 자리 해제, 늦은 입장, 같은 테이블 동시 입장 2건 중 1건만 성공, 노쇼 사유·시각, 다른 매장/비활성 소속 거부, 중복 요청을 확인한다. `tests/customer/test_booking_storage.py`는 유예시간이 예상 이용 시간보다 길 때도 자리가 유지되는지 확인한다. `tests/test_store_status_transitions.py`는 수동 노쇼 판단의 순수 규칙을 확인한다.
