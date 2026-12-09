# 고객 웨이팅 버튼 조회 계약 — 2026-12-09

## 범위

C04 매장 상세·C07 웨이팅 신청 화면에서 현재 매장 정책과 실제 좌석 조건에 맞춰 버튼을 제어한다. 1번 고객 와이어프레임의 매장 상세→웨이팅 신청 흐름을 사용하고, 2번은 시각 배치 참고로 둔다. 매장 CRM의 웨이팅 취소·호출 로직은 변경하지 않는다.

## API

- `GET /customer/stores/{store_id}`는 기존 응답에 `reservation_enabled`, `waitlist_enabled`를 추가한다. 해당 시점에 유효한 운영 정책이 없으면 둘 다 `false`다. 비공개·비활성 매장은 계속 404다.
- `GET /customer/stores/{store_id}/waitlist-eligibility?party_size=2`는 로그인 계정의 신청 가능 여부를 읽기 전용으로 반환한다. `party_size`는 1~100이고 응답 캐시는 `no-store`다.

```json
{"store_id":"<UUID>","party_size":2,"can_join":false,"reason":"NOT_ELIGIBLE"}
```

`reason`은 `AVAILABLE`, `WAITLIST_DISABLED`, `ALREADY_WAITING`, `NOT_ELIGIBLE`, `SETUP_UNAVAILABLE` 중 하나다. `NOT_ELIGIBLE`에는 영업시간·브레이크타임·날짜 예외 밖인 경우, 신청 인원에 맞는 테이블이 전혀 없는 경우, 해당 인원이 바로 앉을 수 있는 테이블이 있는 경우가 포함된다. 비공개·비활성 매장은 404다.

## 화면 연결

1. 매장 상세의 정책 `waitlist_enabled=false`면 웨이팅 진입 버튼을 비활성화한다. 이 필드가 로딩 중일 때는 활성화로 추정하지 않는다.
2. 정책이 켜져 있으면 매장 선택·인원 변경·웨이팅 화면 진입 시 eligibility를 조회한다. `can_join=false`면 신청 버튼을 비활성화하고 `reason`에 맞는 문구를 표시한다. 조회 실패 시 버튼을 활성화로 추정하지 않고 재시도를 제공한다.
3. 좌석·영업 상태는 변한다. 버튼을 누른 직후 `POST /customer/me/waitlist`가 기존 트랜잭션에서 정책·좌석·중복 신청을 다시 검사하며, 409면 조회값을 갱신한다. 이 GET은 신청 확정이나 좌석 보장이 아니다.

## 데이터·검증

새 마이그레이션은 없다. `stores`, `operating_policies`, `operating_hours`, `operating_exceptions`, `floor_plan_versions`, `floor_plan_placements`, `seating_resources`, `seating_blocks`, `seat_allocations`, `waitlist_entries`를 읽는다. 좌석 가능성은 실제 신청의 `eligible_waitlist_day`를 재사용하며, 인원 수용 범위 밖 테이블은 웨이팅 자격을 만들지 않는다. 계정별 활성 웨이팅 중복도 조회에서 거절한다.

검증 시나리오 V60: 정책 꺼짐→비활성, 빈 적합 테이블→비활성, 적합 테이블 없음→비활성, 적합 테이블 차단→활성, 비공개 매장→404. `tests.customer.test_booking_storage`·`tests.customer.test_store_detail`·`tests.customer.test_waitlist` 23건 통과. 고객 상세·웨이팅 화면에 인원별 조회를 연결했고 15초마다 재조회한다. 빌드는 통과했으며 실제 버튼 클릭 검증은 후속이다.
