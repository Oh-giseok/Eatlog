# 가상 매장 시드의 고객 노출 사양 — 2026-12-09

## 목적과 현재 기준

고객 화면에 여러 가상 매장을 표시하기 전에, 시드 매장이 일반 EatLog 매장과 동일한 공개·검색 규칙을 통과하도록 한다. 범위는 C01 고객 메인·검색 → C04 매장 상세다. 예약(C05), 웨이팅(C07), CRM(M01~M06)은 별도 시연 수준으로 구분한다. 화면 디자인은 고객 모바일 플랫 UI를 따른다.

현재 [`scripts/seed_suwon_demo_stores.py`](../../scripts/seed_suwon_demo_stores.py)는 수원 가상 매장 10곳을 DB에 넣는다. 메뉴·영업시간·테이블·발행 배치도·운영 정책을 채워 1F 공개 준비 검사를 통과하며, `status='active'`, `is_published=true`로 고객 검색에 노출한다. 점주 `store_staff`는 만들지 않고 예약·웨이팅은 끈다. 고객 홈의 별도 75곳(`customer-demo-restaurants.ts`)은 프론트 읽기 전용 자료이며 DB 매장, 상세, 예약과 연결되지 않는다. 이 두 자료를 자동으로 같은 매장으로 간주하지 않는다.

## 1. 공개 전 필수 조건

| 구분 | 시드 데이터의 필수값·제약 | 기존 검증 |
| --- | --- | --- |
| 기본 정보 | `stores.name`, `address`, 유효한 `timezone`, `status='active'` | 1F `basic_info` |
| 테이블 | 활성 `seating_resources` 테이블 1개 이상, 유효한 인원 범위 | 1F `active_tables` |
| 배치도 | 현재 유효한 `floor_plan_versions` 발행본 정확히 1개, 그 안에 활성 테이블 배치 1개 이상 | 1F `published_floor_plan` |
| 메뉴 | 이름과 양수 가격이 있는 활성 `menu_items` 1개 이상 | 1F `active_menu_items` |
| 영업시간 | `operating_hours`의 영업 구간 1개 이상 | 1F `operating_hours` |
| 운영 정책 | 현재 유효한 `operating_policies` 1개. `confirmation_mode='instant'`, `booking_unit='table'`; 예약을 켜면 간격·이용시간·도착 유예, 웨이팅을 켜면 호출 유예가 있어야 함 | 1F `effective_policy` |
| 공개 상태 | 모든 조건을 확인한 뒤 `stores.is_published=true` | `GET /stores/{id}/settings/publication-readiness` 또는 같은 검사 함수 |

`is_published`만 강제로 켜서 미완성 매장을 노출하지 않는다. 기존 시드 스크립트의 직접 INSERT 경로를 쓸 때도 같은 트랜잭션에서 1F 준비 검사 결과가 `ready=true`인지 검증하고, 실패하면 전체를 롤백한다. 일반 매장 등록 흐름은 점주가 `POST /stores/{id}/settings/publication`을 호출할 때 공개한다.

## 2. 고객 검색·상세에 필요한 노출값

- `GET /customer/discovery/stores?region=수원`은 주소에 `수원`이 포함된 공개 매장을 반환한다. 현재 위치 검색까지 시연하려면 위도·경도를 입력해야 한다. 좌표가 없는 매장은 좌표 검색에 나오지 않는다.
- 음식 분류 탭은 `food_categories`와 `store_food_categories` 또는 활성 메뉴의 분류 연결을 사용한다. 분류가 없으면 해당 카테고리 결과에 나타나지 않는다.
- `GET /customer/discovery/stores`의 현재 기본 응답은 `id`, `name`, `address`다. 카드의 사진·동네·분류·별점·리뷰 수는 현재 응답만으로 표시할 수 없다. 이 필드를 시연하려면 출처가 있는 DB 값과 API 응답을 따로 확장한다. 사진·별점·리뷰 수를 임의로 존재하는 것처럼 계산하거나 표시하지 않는다.
- `GET /customer/stores/{store_id}` 상세는 공개 매장의 기본 정보·활성 메뉴·영업시간을 읽는다. 메뉴 이미지가 필요하면 기존 `media_assets`의 준비된 자산을 연결하고 URL만 반환한다.

## 3. 시연 수준의 구분

| 수준 | 필수 조건 | 고객 화면에서 가능한 일 |
| --- | --- | --- |
| A. 검색·상세 노출 | 1~2절 충족, 예약·웨이팅 정책은 꺼져 있어도 됨 | 매장 발견, 상세·메뉴·영업시간 조회 |
| B. 고객 예약·웨이팅 | A + 해당 기능 활성화, 팀에서 확정한 시간·좌석·유예 정책 | 고객 신청, 매장 목록 반영, 입장 시 방문 생성 |
| C. 매장 CRM·POS 시연 | B 또는 현장 방문 + 실제 소유자/직원의 `store_staff` 소속·권한 | 점주가 해당 매장 설정·예약·웨이팅·POS를 관리 |

현행 수원 10곳 시드는 **A 수준**이다. B/C로 확장하려면 정책값과 관리 계정·권한을 명시적으로 결정해야 한다. 임의 소셜 계정이나 가짜 고객을 생성해 매장 소속을 채우지 않는다. 예약·웨이팅 건은 입장 전까지 방문으로 집계하지 않는다.

## 4. 시드 생성·검증 계약

1. 가상 상호·가상 주소·대략적인 위치만 사용한다. 실제 개인정보와 실재 식당 자료를 섞지 않는다.
2. 매장·메뉴·테이블·배치도·정책·분류 연결에 결정적인 식별자를 쓰고 같은 시드를 여러 번 실행해도 중복 행을 만들지 않는다. 기존 사용자 매장이나 설정을 덮어쓰지 않는다.
3. 저장 전 또는 같은 트랜잭션에서 매장마다 1F 준비 검사를 실행한다. 하나라도 실패하면 시드를 공개하지 않고 실패 항목을 보고한다.
4. 저장 후 `region`, `category`, 좌표 검색을 각각 확인하고 결과의 매장 ID가 `GET /customer/stores/{id}` 상세에도 있는지 검사한다. 비공개 매장과 다른 지역·분류는 결과에 없어야 한다.
5. B/C 수준을 채택하면 고객 예약→매장 예약 목록→입장→같은 `visits.id`의 POS·CRM을 검증한다. 매장별 권한과 중복 좌석 요청도 기존 서버 검사로 확인한다.

검증 대상: C01/C04, 고객 메인·검색·상세, `discovery`·`store_publication_readiness`, `stores`·`food_categories`·`store_food_categories`·`menu_items`·`operating_hours`·`operating_policies`·`seating_resources`·`floor_plan_versions`·`floor_plan_placements`, [V58](../requirements/verification-scenarios.md). B/C 채택 시 C05/C07/M01~M06과 예약·웨이팅·방문 검증을 추가한다. 이번 문서는 구현 완료를 뜻하지 않는다.
