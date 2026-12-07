# 1B 매장 테이블·배치도 설정과 POS 좌석 연동 계약

2026-12-07 화면 연결 보정: 발행된 배치도의 좌표를 실제 POS 테이블 버튼으로 표시한다. 테이블 조회는 `canvas_width`, `canvas_height`, 활성 방문의 `visit_id`, `current_party_size`를 함께 반환한다. 빈 테이블을 누르면 인원을 입력해 기존 현장 방문 API로 이용을 시작하고, 이미 점유된 테이블은 인원과 방문을 보여준다. 예약·호출로 차단됐지만 아직 입장하지 않은 테이블은 보류 상태로 표시한다. [V26](../requirements/verification-scenarios.md) 참조. 아래의 `프론트 화면 연결 미구현`은 변경 전 기록이다.

작성일: 2026-12-07 (Asia/Seoul). 상태: **DB 구조 대조·백엔드 API 구현 및 테스트 DB 검증 완료, 프론트 화면 연결은 미구현.** 첫 병합은 1D 완료 후다. 유즈케이스 M02·M04·M06, 매장 설정 B20·예약 B02·POS B35와 [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [V23](../requirements/verification-scenarios.md)을 연결한다.

## 기존 DB 구조와 1B 결정

| 엔터티 | 저장 내용 | 현재 제약·연결 |
| --- | --- | --- |
| `seating_resources` | 매장별 테이블 이름, 최소·최대 인원, 활성 여부 | `(store_id,label)` 유일, 같은 매장 부모 FK, 인원 범위 CHECK |
| `floor_plan_versions` | 매장별 배치도 버전·초안/발행·캔버스·효력 시간 | `(store_id,version)` 유일 |
| `floor_plan_placements` | 버전별 테이블 위치·크기·각도·모양 | 같은 매장 배치도/테이블 FK, 버전 내 테이블 중복 불가 |
| `seat_allocations` | 예약·호출·실제 방문이 차단 중인 자리·시간 | 예약/웨이팅/방문 및 같은 매장 배치도·테이블 연결 |

1B의 필수 필드와 관계는 기존 `0004`·`0005`에 있으므로 **새 마이그레이션은 없다.** 매장별 쓰기는 기존 예약·웨이팅·POS와 같은 매장 advisory lock 및 한 트랜잭션을 사용한다. 매장 주인 또는 `stores.settings.manage=true`인 유효 직원만 수정할 수 있다. 조회는 주인 또는 `stores.settings.read=true`인 유효 직원만 가능하다. 직원 역할의 기본 권한표는 별도 결정 사항이며 이 API가 자동 부여하지 않는다.

## 설정 API

| 요청 | 목적·핵심 입력 | 주요 거부 |
| --- | --- | --- |
| `GET /stores/{store_id}/settings/tables` | 같은 매장의 테이블 목록. 비활성 테이블도 설정에는 표시 | 401/403 |
| `POST /stores/{store_id}/settings/tables` | 이름·최소/최대 인원으로 테이블 생성, `201` | 중복 이름 409, 잘못된 인원 422 |
| `PATCH /stores/{store_id}/settings/tables/{table_id}` | 이름·인원·활성 여부 중 필요한 값만 수정 | 미래/현재 차단 배정이 있는 테이블의 인원·활성 변경 409, 타 매장 404 |
| `GET /stores/{store_id}/settings/floor-plans` | 버전·상태·배치 좌표 목록 | 401/403 |
| `POST /stores/{store_id}/settings/floor-plans/drafts` | 캔버스 너비·높이로 초안 버전 생성, `201` | 기존 초안 409 |
| `PATCH /stores/{store_id}/settings/floor-plans/{plan_id}` | 초안 캔버스 크기 수정 | 발행 버전 409, 기존 배치가 밖으로 나가면 422 |
| `PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements` | 초안의 전체 테이블 배치를 한 번에 교체. 각 항목 `table_id,x,y,width,height,rotation,shape_code` | 타 매장/비활성 테이블, 중복 테이블, 캔버스 밖 좌표 거부 |
| `POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish` | 비어 있지 않은 초안을 발행, 이전 발행 버전의 효력 종료 | 활성 자리 배정·비활성 테이블·예약된 미래 버전·중복 발행 거부 |

발행된 버전의 배치는 수정하지 않는다. 기존 예약·방문은 자신이 참조하는 배치도 버전을 유지한다. 현재 또는 미래 차단 배정이 있으면 새 발행을 막아, 발행 시점에 POS·예약 화면의 테이블이 갑자기 바뀌지 않게 한다. 테이블의 부모/자식 결합·합석 정책은 미결정이므로 1B 생성 API는 독립적인 `resource_kind='table'`만 만든다. 테이블을 DB에서 삭제하지 않고 `is_active`로 관리한다.

## POS·예약의 같은 데이터 사용

기존 `GET /stores/{store_id}/visits/tables`는 모든 활성 테이블을 반환했지만, 현장 착석 API는 **발행된 배치도에 놓인 테이블만** 허용했다. 이 차이를 없애기 위해 POS 테이블 조회를 현재 유효한 발행 배치도와 `floor_plan_placements` 기준으로 변경했다. 응답에는 기존 `table_id,label,min_capacity,max_capacity`에 좌표·크기·각도·모양, 현재 예약·호출·방문으로 자리가 차단됐는지의 `is_blocked`, **실제 방문이 생성되어 착석 중인지**의 `is_occupied`가 더해진다. 예약이나 웨이팅 호출만으로 POS 방문을 만들거나 착석으로 표시하지 않는다. 배치도 발행 전에는 빈 목록이다. 예약 가용성도 같은 발행 버전과 `seating_resources`를 사용한다.

기석의 CRM 설정 화면은 초안 편집·저장·발행을, POS 화면은 이 조회 결과로 실제 매장 테이블 배치와 상태를 보여줘야 한다. 현재 POS 화면 일부에는 고정 배치 예시가 남아 있어 **프론트 연동은 미구현**이다. 1C 메뉴·가격, 1D 영업시간과 함께 매장 주인의 설정값이 POS에 반영되는 흐름을 1D 완료 후 검증한다.

## 검증 경계

`tests.test_store_onboarding`에 테이블 생성·중복 거부·초안 좌표·발행·POS 동일 테이블·착석 중 변경 거부·타 매장 거부를 추가했다. 2026-12-07 전용 `eatlog_test` DB에서 이 사례를 포함한 모듈 테스트 4건, `tests/integration_schema.py`의 새 0001~0012 스키마와 기존 0009→0012 이행, 예약·웨이팅·착석 회귀 38건이 모두 통과했다. API 라우트 등록·입력 검증·파이썬 컴파일도 확인했다. 배치도 모양의 실제 시각적 겹침 판정과 합석은 현재 계약에 포함하지 않았으며 화면 시연에서 겹침이 있으면 발행 정책을 별도로 정한다.
