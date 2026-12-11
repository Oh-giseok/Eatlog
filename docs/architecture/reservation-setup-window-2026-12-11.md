# 예약 전 좌석 확보와 조기 도착 계약 (2026-12-11)

## 확정 정책

- 매장 운영 정책 버전에 `reservation_setup_minutes`를 둔다. 기본값은 30분이고 매장은 15·30·45·60분 중 선택한다. 예약 간격, 예상 체류시간, 예약 시작 후 입장 유예시간과 별개의 값이다.
- 새 예약은 예약 시점의 확보 시간을 `reservations.reservation_setup_minutes`에 저장한다. 이후 설정을 변경해도 기존 예약의 확보 시작 시각은 바뀌지 않는다. 기존 예약은 과거 계약에 따라 0분으로 이행한다.
- 새 예약의 테이블 배정은 `예약 시작 - 확보 시간`부터 `예약 시작 + 예상 이용시간`까지 차단한다. 입장 유예시간이 예상 이용시간보다 길면 종료 시각도 유예 종료까지 늘린다. 고객 예약 가능 시간·배치도, 전화 예약, POS는 같은 배정 구간을 사용한다.
- 빈 테이블은 예약 고객이 확보 시작보다 먼저 도착해도 직원이 바로 입장시킬 수 있다. 입장 시 실제 테이블 가용성·영업시간을 다시 검사하고 예약 배정의 시작을 실제 입장 시각으로 앞당긴다.
- 일찍 도착했을 때 예약 테이블에 다른 방문객이 앉아 있으면 `pos_arrivals.early_occupied_at`에 도착 대기를 기록한다. 확보 시작 전에는 자리가 중간에 비더라도 재입장시키지 않는다. 확보 시작 이후에도 실제 점유 중이면 입장시키지 않는다. 테이블이 비면 직원이 호출·입장 처리한다.
- 현장 방문객의 새 착석은 `현재 시각 + 매장 예상 체류시간`이 다음 예약의 확보 시작을 도달하거나 넘으면 거부한다. 이미 착석한 방문객을 예상 체류시간에 자동 퇴장시키지는 않는다. 실점유 상태는 퇴장 전까지 계속 차단한다.
- POS는 다음 예약 시각, 예약 예정/입장 대기 상태를 표시하고 CRM 예약 목록은 확보 시작 시각과 조기 도착 대기를 표시한다.

## 연결 및 검증

| 흐름 | API·화면 | 엔터티 |
| --- | --- | --- |
| 정책 발행 | `store_policies.py`, `crm-store-settings.tsx` | `operating_policies` |
| 앱·전화 예약 | `booking_storage.py`, `reservation_slots.py`, `reservation_reads.py`, `store_reservation_writes.py` | `reservations`, `seat_allocations` |
| POS·예약 입장 | `store_visit_writes.py`, `store_reservation_writes.py`, `crm-pos-pages.tsx`, `crm-booking-pages.tsx` | `pos_arrivals`, `visits`, `seat_allocations` |

유즈케이스 C05·M04·M06·M08. 마이그레이션 `0038_reservation_setup_window.sql`. 검증 V82: 신규 예약의 확보 구간과 고객 조회 일치, 현장 착석 허용·거부 경계, 빈 테이블 조기 입장, 이용 중 조기 도착 대기, POS 호출·입장, 매장 권한·동시 좌석 배정 회귀 확인.
