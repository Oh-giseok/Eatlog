# 1A 매장 기본 정보·설정 진행 상태 API 계약

작성일: 2026-12-07 (Asia/Seoul). 상태: **DB·API·CRM 설정 저장/재조회·CRM/POS 매장명 표시 연결.** 고객 공개·공개 준비 판정은 1F/2단계 범위다. [공통 분배](../team/stage-one-assignment-2026-12-07.md), [기존 등록 계약](store-onboarding-crm-contract.md), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)를 따른다.

## 화면·데이터 경계

- 유즈케이스 M01, CRM 매장 등록 후 설정(B01/B20) 흐름. `stores`의 `name`, `address`, `timezone`, `is_published`와 `store_staff`의 유효 소속·역할을 사용한다. 신규 매장은 등록 후 `is_published=false`이며 1A 수정으로 공개되지 않는다.
- 1A에는 새 테이블·마이그레이션이 필요하지 않다. 설정 진행 상태는 기존 `seating_resources`, `floor_plan_versions`, `menu_items`, `operating_hours`, `operating_policies`에서 매 요청 시 계산한다. 값은 **데이터 존재 상태**이며 공개 가능 판정이나 설정 품질 검증을 뜻하지 않는다.
- 매장 주인이 CRM 설정에서 변경한 매장 기본 정보는 같은 `store_id`의 가상 POS 매장 표시에도 쓰여야 한다. 1B 테이블·배치도, 1C 메뉴·가격, 1D 영업시간도 CRM 저장값을 POS가 읽는 흐름으로 연결한다. 각각의 POS 화면/API 반영은 해당 카드에서 검증하고 1D까지 마친 뒤 첫 통합 병합을 진행한다. 1A에서는 POS UI 연결을 완료로 표시하지 않는다.

## 요청·응답

| 요청 | 입력 | 성공 | 권한 |
| --- | --- | --- | --- |
| `GET /stores/{store_id}/settings` | 로그인 쿠키, 경로의 매장 ID | `200` 매장 기본 정보·역할·진행 상태 | 유효한 소유자 또는 `stores.settings.read=true` 직원 |
| `PATCH /stores/{store_id}/settings` | 로그인 쿠키, `name`·`address`·`timezone` 중 하나 이상 | `200` 저장 후 동일 형식 재조회 | 유효한 소유자 또는 `stores.settings.manage=true` 직원 |

`PATCH`는 전달한 필드만 갱신하며 공백 문자열, `null`, 미등록 시간대, 임의 필드(`is_published`, `store_id`, `role_code` 등)를 `422 INVALID_REQUEST`로 거부한다. `name`은 최대 120자다. 매장 ID는 경로에서만 받으며 요청 본문으로 바꿀 수 없다. 응답은 다음 형태다.

```json
{
  "store_id": "<uuid>",
  "name": "가상 식당",
  "address": "서울시 예시로 1",
  "timezone": "Asia/Seoul",
  "is_published": false,
  "role_code": "owner",
  "setup_progress": {
    "basic_info": true,
    "active_tables": false,
    "published_floor_plan": false,
    "active_menu_items": false,
    "operating_hours": false,
    "effective_policy": false
  }
}
```

각 진행값은 해당 매장의 활성 테이블, 현재 유효한 발행 배치도, 활성 메뉴, 영업시간 행, 현재 유효한 정책 행의 존재 여부다. `basic_info=true`는 매장명·주소·시간대가 공백이 아니라는 뜻이다. 공개 조건에 메뉴가 필수인지 등은 아직 결정하지 않았으므로 이 응답에 `ready_to_publish`를 넣지 않았다.

실패 형식은 공통 `{ "error": { "code", "message" } }`다. 비로그인 `401 AUTH_REQUIRED`, 소속 없음·비활성·권한 없음 `403 STORE_ACCESS_DENIED`, 잘못된 요청 `422 INVALID_REQUEST`, DB 연결 불가 `503 DATABASE_UNAVAILABLE`을 사용한다. 미래 확정 예약이나 활성 웨이팅이 있으면 시간대 변경을 `409 STORE_TIMEZONE_LOCKED`로 거부해 기존 예약의 현지 시각 해석을 임의로 바꾸지 않는다. 권한은 매 요청의 서버 DB 조회로 재확인한다. UI에서 버튼을 숨기는 것만으로 권한을 보장하지 않는다.

## 검증·병합 경계

`tests.test_store_onboarding`의 1A 사례는 새 비공개 매장의 진행값, 저장·재조회, 불법 필드·시간대 거부, 타 계정/비허용 직원/비활성 직원 거부를 확인한다. 2026-12-07 전용 `eatlog_test` DB의 마이그레이션 `0001`~`0012`를 확인하고 이 사례를 포함한 모듈 테스트 4건이 통과했다. 입력 계약·라우트 등록도 확인했다. CRM/POS 실제 브라우저 연결은 별도 작업이다.

CRM 설정 화면은 같은 API로 조회→수정→재조회하며 조회한 매장명을 CRM 제목·POS 모달에도 전달한다. 매장명 변경 후 POS를 다시 열어도 세션 진입 당시의 이름이 남지 않도록 한다. 1A~1D의 통합 검증 후 병합한다. 문정의 상세 디자인은 전체 기능 연결 후 최종 반영한다.
