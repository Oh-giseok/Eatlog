# 1D 매장 영업시간·날짜 예외 계약

작성일: 2026-12-07 (Asia/Seoul). 상태: **기존 DB·CRM 설정·POS 표시·고객 공개 상세 연결.** M01·M03·M04, C04·C05·C07과 매장 설정 B20·고객 예약 화면을 연결한다. [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)와 [V23](../requirements/verification-scenarios.md) 참고.

## 데이터·시간 기준

기존 `operating_hours`의 요일별 `open`·`break`, `operating_exceptions`의 날짜별 휴무·특별 영업을 사용한다. 새 테이블이나 마이그레이션은 필요하지 않다. 시간은 매장 `stores.timezone` 기준의 **HH:MM 현지 시각**이며 요일은 월요일 0~일요일 6이다. `crosses_midnight`는 종료 시각이 시작보다 이른 경우에만 `true`다. 같은 주의 영업/브레이크 구간끼리 겹치면 거부하고, 브레이크는 같은 영업 구간 안에 있어야 한다. 두 요일에 걸친 구간도 주 경계에서 중복 검사한다.

날짜 예외는 해당 **영업 시작일(service_date)**의 정규 일정을 대체한다. 휴무는 그날의 정규 영업을 없애고, 특별 영업은 그날 정규 영업과 브레이크를 모두 대체하는 단일 시간 구간이다. 자정을 넘긴 이전 날짜의 영업은 이전 날짜의 예외가 결정한다. 기존 예약의 상태·시간·정책 버전은 설정 수정으로 다시 쓰지 않는다. 새 예약·웨이팅 가용 시간 계산은 수정된 설정을 읽는다. 노쇼는 영업 종료가 아니라 예약 정책의 유예시간과 직원 처리에 따른다.

## API

| 요청 | 동작 |
| --- | --- |
| `GET /stores/{store_id}/settings/hours` | `stores.settings.read` 권한으로 주간 구간과 날짜 예외 조회 |
| `PUT /stores/{store_id}/settings/hours` | `stores.settings.manage` 권한으로 `{ "periods": [...] }`를 한 트랜잭션에 전체 교체. `[]`는 주간 영업 비우기 |
| `PUT /stores/{store_id}/settings/hours/exceptions/{YYYY-MM-DD}` | 같은 관리 권한으로 해당 날짜의 휴무 또는 특별 영업을 한 건으로 교체. 휴무 `{ "is_closed": true, "note": "..." }`, 특별 영업 `{ "is_closed": false, "starts_at": "10:00", "ends_at": "15:00" }` |
| `DELETE /stores/{store_id}/settings/hours/exceptions/{YYYY-MM-DD}` | 날짜 예외를 삭제해 주간 일정으로 복귀. 성공 204, 없는 예외 404 |
| `GET /stores/{store_id}/pos/hours` | `pos.manage` 권한으로 CRM 설정과 같은 `periods`·`exceptions` 조회. POS 표시용 `timezone`, `local_date`, `current_status`(`open`·`break`·`closed`·`unset`)를 함께 반환 |
| `GET /customer/stores/{store_id}` | 공개 매장의 같은 영업시간·날짜 예외를 고객 상세에 표시. 비공개 매장은 404 |

쓰기 API는 같은 매장의 설정 잠금을 사용하며 권한·매장 ID를 서버에서 재검증한다. 잘못된 시각·중복 구간·범위 밖 브레이크·휴무와 시간의 동시 입력은 422다. 직원의 권한이 없으면 403이다. 예약 가능 시간은 기존 `booking_schedule.operating_windows`에서 읽고, 특별 영업일에 정규 브레이크가 남지 않도록 보정했다.

## 검증·화면 인계

`tests.test_store_onboarding`에서 저장→재조회→POS 동일 구간, 중복·자정 불일치·브레이크 범위 거부, 자정 넘김, 특별 영업·휴무가 예약 시간 계산에 반영되는지, 고객 공개 상세와 타 매장 거부를 확인한다. CRM 설정 화면은 주간 시간표와 날짜 예외를 저장·재조회한다. POS는 매장 현지 날짜의 영업·브레이크 요약과 서버가 계산한 현재 상태를 표시하고 전체 일정 보기에서 요일별 시간·날짜 예외를 펼친다. 고객 공개 매장 상세에도 활성 메뉴·영업시간·날짜 예외를 표시한다. 노쇼 여부는 이 현재 영업 상태로 판정하지 않는다.
