# 예약·웨이팅 호출 자동 만료

기록일: 2026-12-14. 유즈케이스 C05·C07, M04·M05. 고객 예약 내역과 매장 CRM 예약·웨이팅·POS 자리 화면에 반영되는 서버 상태 전이다.

## 현재 구현

- 예약 시작 시각이 되면 앱·전화 예약 모두 `confirmed → called`로 전환하고 `reservation_start_called` 이벤트를 한 번 기록한다. DB 트리거는 앱 예약의 고객 알림함에 같은 이벤트를 저장한다. 전화 예약에는 앱 알림 수신자가 없다. 입장이나 노쇼로 바꾸지 않으며 이미 유예시간이 지난 건에는 뒤늦게 호출하지 않는다.
- 앱·현장 웨이팅은 운영 중 빈 테이블이 생기면 배치도, 인원, 대기 순서, 예약 좌석 확보 구간을 확인해 기존 직원 호출과 같은 트랜잭션으로 `called` 처리한다. 앱 계정이 있는 고객에게만 `waitlist_called` 알림함 항목을 저장한다. 현장 익명 고객의 호출 상태와 임시 배정은 CRM/POS에 표시되며 직원이 현장에서 직접 안내한다. 둘 다 실제 입장은 직원의 수동 확인 후 처리한다.
- POS 방문 상태의 예약 건도 `reservations.status='called'`와 매장 도착 유예시간으로 호출 중·입장 가능·호출 만료를 판단한다. 유예 만료 시 `grace_expired` 건은 POS 실시간·예약 방문 목록에서 제외하고 CRM 예약 목록의 이력에 유지한다. POS 만료 버튼도 자동 만료와 같은 `grace_expired` 전이를 사용한다.

- FastAPI가 시작되면 `booking_expiry.py`의 백그라운드 작업이 기본 10초마다 DB에서 만료 대상 최대 100건씩 조회한다. `EATLOG_EXPIRY_POLL_SECONDS`로 주기를 바꿀 수 있다. `DATABASE_URL`이 없는 프로세스에서는 시작하지 않는다. 이 주기는 **매장의 유예시간이 아니다**.
- 예약은 해당 예약의 `operating_policies.no_show_grace_minutes`를 읽어 `scheduled_start + 유예시간` 이후 `called → grace_expired`로 전환한다. 스케줄러 장애 등으로 호출 전 유예시간이 지난 기존 `confirmed` 건도 만료할 수 있다. 예약의 차단 중인 `seat_allocations`를 해제하고 `reservation_grace_expired` 이벤트를 같은 트랜잭션에 남긴다. `visits`나 `no_show`는 만들지 않는다. 활성 POS 예약 호출이 있으면 기존 수동 API와 같이 건너뛴다.
- 웨이팅은 호출 당시 연결된 정책의 `waitlist_call_grace_minutes`를 읽어 `called_at + 유예시간` 이후 처리한다. 수동 `call-expire` API와 동일하게 `called → call_expired`, `is_active=false`, 호출 배정 해제, `waitlist_call_expired` 이벤트를 같은 트랜잭션에 저장한다. 실제 방문이나 노쇼는 만들지 않는다. 고객 본인 조회에도 `call_expired`가 반환된다.
- 자동 작업은 요청·테스트의 공유 DB 연결을 사용하지 않고 독립 연결을 연다. 수동 API와 같은 매장 단위 PostgreSQL advisory lock을 잡고 행을 다시 읽어 처리한다. 여러 API 프로세스나 수동 버튼이 동시에 실행돼도 상태 변경과 이벤트는 한 번만 일어난다.

## 기존 설계와 다른 점

[자리·시간 상태 계약](seat-time-state-contract.md)대로 수동·자동 만료 모두 `call_expired`를 남긴다. 고객 예약·웨이팅 내역 화면은 열린 동안 10초마다 재조회해 `호출 만료`로 표시한다. 다만 CRM의 앱 고객 재호출은 현재 API가 `call_expired → called` 전이를 거부해 **미완료**다. 기존에 `cancelled`로 기록된 만료 건은 이번 변경으로 소급 변환하지 않았다.

## 검증

- `tests/test_booking_expiry.py`: 정책값 7분·3분, 유예 전 상태 유지, 자동 루프의 브라우저 요청 없는 만료, 중복 배정·이벤트 방지, 수동 API와 자동 작업의 경쟁 요청을 격리 PostgreSQL 스키마에서 확인한다.
- 기존 `tests.test_store_waitlist_calls`, `tests.test_store_reservation_writes`, `tests.test_store_crm_rules`는 현재 수동 API의 상태 규칙을 확인한다.
- 로컬 개발 DB에는 0042 마이그레이션을 적용했다. 테스트는 마이그레이션을 격리 스키마에 적용한다. 발표 환경의 스케줄러 실행, 여러 서버 인스턴스와 장애 복구는 미검증이다. 프론트는 기존 재조회 주기에 상태를 반영하므로 자동 전이 자체에 별도 버튼은 없다.

## 자동 호출 검증

- `0042_automatic_booking_calls.sql`은 예약 시작 알림의 중복 방지 제약과 고객 알림 트리거를 추가한다. 기존 0023 알림 테이블을 재사용한다.
- `tests/test_booking_expiry.py`에서 예약의 `confirmed → called → grace_expired`, CRM·고객 상태 조회, 앱·현장 웨이팅의 빈 테이블 자동 호출, 앱 고객 알림, 현장 고객의 수동 입장, 예약 자리 보호 및 중복 실행 방지를 확인한다. 직원 수동 웨이팅 호출 API도 같은 호출 함수를 사용한다.
- 알림은 앱 내 알림함에 기록되며 고객 화면의 미읽음 수는 화면이 보일 때 30초마다 재조회된다. 외부 문자·푸시 발송은 포함하지 않는다.
