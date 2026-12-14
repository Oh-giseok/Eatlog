# 매장 웨이팅 호출·만료·재호출 API

**2026-12-14 구현 현황:** 수동·자동 만료 모두 `call_expired`로 저장한다. 아래의 앱 고객 재호출 설명은 아직 구현되지 않았으며 현재 `call_expired → called` 요청은 거부된다. 자동 만료는 [현재 구현 계약](booking-auto-expiry-2026-12-14.md)을 따른다.

갱신일: 2026-12-03. 범위: C07·M05, 1번 와이어프레임 CM11·CM12·B03·B25·B34. [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)와 [자리·시간·상태 계약](seat-time-state-contract.md)을 따른다. 알림 발송·화면 연결은 별도 단계다.

2026-12-08 매장 화면 후속 연결: 호출 전 `waiting` 건만 인원과 현장 호칭을 수정한다. 앱 이용자의 계정 신원·표시 이름은 수정하지 않는다. 변경은 원래 대기 순번·서비스 날짜를 보존하고, 실제로 값이 달라진 경우에만 이벤트를 남긴다. 직원 취소는 `waiting`·`called`·`call_expired`에 허용하며 사유를 필수로 기록한다. `called` 취소는 해당 차단 좌석을 같은 트랜잭션에서 해제한다. `admitted`는 수정·취소하지 않는다. 두 경로 모두 기존 `reservations.manage` 소속 검사와 매장 잠금·행 잠금을 재사용하며 반복 취소는 이력을 늘리지 않는다.

| 경로 | 동작 |
| --- | --- |
| `POST /stores/{store_id}/waitlist/{entry_id}/call` | 본문 `{ "table_id": "UUID" }`. 같은 매장의 `waiting` 건은 해당 테이블에 맞는 대기열 순서를 검사한 뒤 호출한다. `call_expired` 건은 앱 계정이 있고 더 최근의 활성 신청이 없을 때 같은 웨이팅 ID로 재호출한다. 현재 영업시간·배치도·인원·예약/호출 배정과 차단 시간의 충돌을 검사한다. 호출·재호출 시 `called_at`을 갱신하고 `seat_allocations.waitlist_entry_id`에 차단 배정을 추가하며 이벤트를 남긴다. |
| `POST /stores/{store_id}/waitlist/{entry_id}/call-expire` | 호출 당시 정책 버전의 `waitlist_call_grace_minutes` 경과를 DB 시각으로 확인한다. 차단 배정을 해제하고 `call_expired`, `is_active=false`와 이벤트를 기록한다. 재요청은 중복 이벤트를 만들지 않는다. 방문·노쇼는 만들지 않는다. |
| `POST /stores/{store_id}/waitlist/{entry_id}/admit` | 직원이 실제 도착을 확인한 `called` 건만 입장 처리한다. 호출 유예 안인지, 같은 웨이팅의 차단 배정인지 재검증한다. `visits(waitlist_entry_id)`를 생성해 **기존 배정**에 같은 `visit_id`를 붙이고 퇴장 전까지 자리를 차단한다. 웨이팅을 `admitted`, `is_active=false`로 바꾸고 `admitted_at`·웨이팅/방문 이벤트를 기록한다. 재요청은 같은 방문 ID를 반환한다. |
| `GET /stores/{store_id}/waitlist/recovery` | `requested_by_account_id`가 있는 `call_expired` 건만 최대 100개 반환한다. 웨이팅 ID·앱 계정 ID·표시 이름·서비스 날짜·순번·인원·마지막 호출 시각을 포함한다. |
| `PATCH /stores/{store_id}/waitlist/{entry_id}` | `waiting` 건의 `{ "party_size": 3, "contact_name": "현장 호칭" }` 중 한 필드 이상 수정. 앱 건은 `party_size`만 수정 가능. 대기 순번은 그대로 두고 변경 이벤트를 기록한다. |
| `POST /stores/{store_id}/waitlist/{entry_id}/cancel` | `{ "reason": "..." }` 필수. `waiting`·`called`·`call_expired` 취소 및 이벤트 기록. 호출 보류 좌석은 동시에 해제한다. |

호출 배정은 `called_at`부터 **호출 유예와 예상 이용 시간 중 긴 구간**을 차단한다. 정책의 두 값 중 하나라도 없거나 0이면 호출을 거부한다. 최초 호출은 선택한 테이블에 적합한 `waiting` 건 중 `registered_at`, `queue_number` 순으로 가장 앞선 건만 허용한다. 재호출은 자동 대기열 복귀가 아니므로 직원이 대상과 자리를 명시적으로 선택한다. 호출 유예를 지났다면 먼저 만료 처리 후 앱 고객의 같은 건을 재호출해야 입장할 수 있다. 고객이 호출된 웨이팅을 취소하면 기존 고객 API가 같은 트랜잭션에서 차단 배정도 해제한다.

입장 시 기존 배정의 종료를 `infinity`로 바꿔 퇴장 전까지 예약을 막고, [퇴장 API](rewait-walkin-pos-api.md)가 실제 종료 시각에 해제한다. 미래 예약이 이미 같은 테이블에 있으면 입장은 `TABLE_UNAVAILABLE`로 거부되고 호출 상태·방문 생성은 롤백된다. 기존 매장 고객이 같은 앱 계정과 확인되어 연결돼 있으면 방문 고객으로 기록한다. 2026-12-11부터 로그인 앱 계정이 신청한 웨이팅은 예약 입장과 같이, 직원의 실제 입장 확인 시 그 계정의 해당 매장 고객 행을 재사용하거나 한 번 생성해 방문 고객으로 연결한다(`(store_id, current_account_id)` 유일 제약, 재시도 시 기존 방문 반환). 활성 상태가 아닌 매장 고객 행이 있으면 `WAITLIST_CUSTOMER_IDENTITY_CONFLICT`로 거부한다. 계정 없는 익명 웨이팅에는 매장 고객 행을 만들지 않는다. 고객의 웨이팅 상태 조회는 `admitted`를 반환하며, 별도 방문 이력 공개는 [본인 확인 계약](visit-crm-access-contract.md)을 따른다.

세 경로 모두 서버 세션, 활성 계정·매장·직원 소속을 재검증한다. 현재 최소 권한은 매장 `owner` 또는 `store_staff.permissions["reservations.manage"] = true`이며 역할별 전체 권한은 미결정이다. 고객 예약과 같은 매장 단위 advisory lock, 웨이팅 행 잠금, PostgreSQL 트랜잭션 및 0007의 FK·중복 배정 제약을 사용한다. 같은 자리의 경쟁 요청은 순서대로 최신 배정을 검사한다. 다른 매장 ID는 거부한다.

검증: `tests/test_store_waitlist_calls.py`는 실제 API와 로컬 PostgreSQL 픽스처로 호출 배정, 대기 순서, 기존 예약 충돌, 같은 테이블 동시 호출 2건 중 1건만 성공, 유예 전 거부, `call_expired` 전환·자리 해제·앱 고객 재응대 목록 조회, 실제 입장·중복 방지·미래 예약 충돌 롤백, 고객 취소 시 자리 해제, 익명 건의 재호출 거부, 다른 매장 권한 거부를 확인한다. `tests/test_seat_lifecycle_flow.py`는 입장 이후 POS와 퇴장까지 이어 검증한다. 2026-12-14부터 [자동 만료 작업](booking-auto-expiry-2026-12-14.md)이 수동 만료와 같은 전이를 수행한다. 앱 고객의 실제 재호출은 미완료다.
