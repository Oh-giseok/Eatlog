# 유즈케이스 추적표

**2026-12-08 매장 CRM 목록 통합:** B03 웨이팅은 `waitlist_entries`의 모든 조회 상태를 한 표에서 표시하고 기존 10초 조회와 검색·처리·POS 연결을 유지한다. C12·M11 불편 접수는 기존 매장 조회 API의 `open`·`resolved`를 같은 상태 열에 표시하고, 제목·접수번호 검색과 접수 상세를 유지한다. 별도 복제 DB에서 현장·앱 대기 접수와 자동 갱신, 호출·입장·POS, 고객 취소 결과, 서로 다른 두 접수 상태의 동시 표시와 상세 조회를 검증했다.

**2026-12-08 C01 고객 배너 배치:** `apps/web/src/customer-pages.tsx`에서 기존 메인 배너 3장·Swiper·버튼 동작을 유지하고 지역 선택·현재 위치 버튼, 제목·설명 문구만 배너 위로 옮겼다. 검색창은 배너 아래에 둔다. API·DB 엔터티 변경 없음. [V50](verification-scenarios.md).

**2026-12-08 C01 고객 메인 가상 카탈로그:** 사용자 지시로 홈의 고정 매장 분류를 지역에서 한식·중식·일식·양식·분식으로 바꾸고 각각 창작한 시드 15곳, 총 75곳을 표시한다. 카페 홈 탭은 제거하고, 기존 지역 선택은 C01 검색 화면으로 이동한다. 홈 가격대 탭도 같은 시드의 시연용 1인 가격대로 채운다. 프론트 읽기 전용 시드이며 `stores`·CRM·예약 엔터티와 연결하지 않고 새 마이그레이션은 없다. [카탈로그 계약](../architecture/customer-demo-catalog-2026-12-08.md)·[V49](verification-scenarios.md).

**2026-12-08 C02 카카오 장소 검색 연결:** 고객 홈 검색어→`apps/web/src/customer-booking-flow.tsx`의 매장 검색→`GET /customer/places/search`를 연결했다. 공개 EatLog `stores`·`menu_items` 검색 결과를 먼저 반환하고 카카오 `FD6` 음식점 결과를 실시간으로 붙인다. 술집은 유지, 카페는 이번 범위 밖이다. `source=eatlog`만 기존 C04 상세·예약으로, `source=kakao`는 카카오맵 링크로 분기한다. 카카오 데이터는 DB에 저장하지 않고 새 마이그레이션도 없다. 카카오 실호출·웹 프록시와 웹 빌드는 검증했다. **카카오 가상 상세·예약 및 고객 브라우저 조작은 미구현·미검증**이다. [검색 계약](../architecture/kakao-place-search-2026-12-08.md)·[V48](verification-scenarios.md).

**2026-12-07 4~6단계 백엔드 갱신:** C07·M05는 기존 웨이팅 신청→호출→만료·재호출→입장 API에 반복 가능한 `_test` DB 가상 대기 시드 `scripts/seed_waitlist_demo.py`를 추가했다. C08·M06·M08~M09는 실방문·결제 기반 `GET /stores/{store_id}/crm/summary`를 추가했다. C12·M11은 `complaints`·`complaint_messages`·`complaint_events`를 `0016`에 추가하고 고객 본인·매장 권한을 분리한 접수/조회/답변/종결 API를 구현했다. CX02는 `0017`의 `reviews`·`review_uploads`·`review_media`·`review_revisions`와 리뷰 이미지·작성·수정·삭제·조회 API를 구현했다. 고객 방문 기록, CRM 웨이팅·방문·불편 처리, 고객 리뷰 화면은 [1번 와이어프레임 대조](wireframe-reconciliation.md)의 화면 흐름에 대응한다. [4~6단계 백엔드 계약](../architecture/customer-feedback-backend-stage-4-6.md)과 [V41](verification-scenarios.md)을 참고한다. 프론트 연결·브라우저 검증은 아직 미완료다.

**2026-12-07 C05~C06·M02~M04 3단계 예약·좌석 설정 연동:** 고객 `reservation-slots`는 점주가 저장한 영업시간·날짜 예외·예약 간격/체류 정책·발행 배치도·테이블 정원/점유를 읽어 현지 영업 날짜별 가능한 시각과 테이블 수를 제공한다. CRM 전화 예약 테이블 조회는 현재 발행 배치도의 활성 테이블만 표시한다. 기존 `reservation-floor-plan`과 고객 예약 신청은 지난 시각을 거부하고, 신청·변경·CRM 전화 예약은 저장 시 정책·배치·좌석 충돌을 재검사한다. `operating_hours`·`operating_exceptions`·`operating_policies`·`floor_plan_versions`·`floor_plan_placements`·`seating_resources`·`seat_allocations`·`reservations`·`reservation_events`를 재사용하며 새 마이그레이션은 없다. [3단계 계약](../architecture/reservation-settings-stage-3-contract.md)·[V40](verification-scenarios.md). 고객 시간 선택 화면과 CRM 연속 브라우저 시현은 미구현이다.

**2026-12-07 웨이팅 디자인 대조 (B03·B04·B35, C07·M04~M06):** B03의 목록과 실시간 현황은 C07·M04~M06의 기존 매장 웨이팅 API를 사용한다. 현장 등록과 앱 접수는 같은 `waitlist_entries` 목록에 표시하며, 호출과 입장은 기존 `seat_allocations` 및 `visits`를 통해 B04·B35의 POS 방문으로 연결한다. 격리 DB에서 현장·앱 접수, 자동·수동 조회, 조회 실패 후 재시도, 호출, 입장과 POS 연결을 확인했다. 매장 QR 접수, 정보 변경 및 매장 측 취소는 미연결 상태다.

**2026-12-07 대시보드·예약/좌석 디자인 대조 (B01·B02, M02·M04~M06):** `EatLog_CRM_Dashboard_Reservations.pdf` 기준으로 기존 매장 예약·웨이팅·방문·POS 좌석 API의 조회 결과를 대시보드에 표시한다. 집계 미연결·조회 오류와 정상 0건을 구분한다. 전화 접수·입장→POS 흐름은 `reservations`, `seat_allocations`, `visits` 기존 계약을 유지한다. 좌석 탭은 발행된 배치도를 읽고 편집은 기존 매장 설정 1B로 연결한다. [V22·V26](verification-scenarios.md)

**2026-12-07 매장 설정 디자인 대조 (M01~M03, B20):** `EatLog_CRM_Store_Settings.pdf` 마지막 페이지 기준으로 1A~1E 조회·수정, 1F 초기 준비 및 고객 공개 화면을 정리했다. 매장 기본 정보와 운영 데이터는 기존 매장 설정 API·엔터티를 사용한다. 1B 삭제 확인은 초안에서 배치를 제외하며 등록 테이블과 기존 예약을 보존한다. 매장 대표 사진·분류·연락처·소개는 설정 API에서 지원하지 않아 입력을 추가하지 않았다. 기존 [V25·V34·V35·V38·V39](verification-scenarios.md) 흐름에 맞춰 설정 조회·저장·발행·권한 경계를 유지한다.

**2026-12-07 M01·C02·C04/B20·CM03 2단계 공개·검색:** 점주 `POST /stores/{store_id}/settings/publication`은 1F 준비 검사와 매장 잠금 후 `stores.is_published`를 전환하고 `store_publication_events`에 한 번 기록한다. 미준비·타 매장·직원은 거부하며 재요청은 중복 이력을 만들지 않는다. CRM 매장 설정 상단은 점주 전용 공개 버튼·상태를, 1F 탭은 준비 항목을 표시한다. 기존 고객 검색·상세 API는 공개 활성 매장만 조회하므로 공개 후 매장명·활성 메뉴명 검색과 상세에서 같은 `store_id`가 노출된다. 고객 홈 검색어 Enter는 실제 검색 화면에 전달한다. 고객 홈의 고정 예시 매장·추천·혜택은 제거했다. [2단계 계약](../architecture/store-publication-stage-2-contract.md)·[V38·V39](verification-scenarios.md).

**2026-12-08 C02 고객 검색 제출·상태 표시:** 고객 홈 검색은 Enter·검색 버튼·헤더 검색 아이콘으로 검색 화면에 검색어를 전달한다. 검색 화면은 기존 `GET /customer/stores?q=` 응답(`stores.id`·`name`·`address`)을 표시하고 각 결과를 같은 ID의 상세 화면으로 연결한다. 검색 중·초기·빈 결과·오류 및 재시도 상태를 구분한다. API 계약상 공개 활성 매장과 매장명/판매 중 메뉴명 일치만 검색하며 위치순·추천 검색은 포함하지 않는다. [공개·검색 계약](../architecture/store-publication-stage-2-contract.md), [V39](verification-scenarios.md).

**2026-12-08 C01 고객 위치·매장 탐색:** 홈 섹션 “오늘 뭐 먹지?”는 후속 사용자 결정에 따라 음식 종류별 가상 시드를 표시한다. 지역명·허용한 현재 위치는 검색 화면의 `GET /customer/discovery/stores`에 보내 공개 EatLog 매장을 조회한다. 이 API의 `category` 필터는 매장·활성 메뉴의 `food_categories.name` 연결을 재검사하며 기본 분류·배정 데이터가 없으면 결과가 비어 있을 수 있다. 예약·웨이팅 내역 화면은 `GET /customer/me/reservations`와 `/customer/me/waitlist`를 함께 조회한다. [V44](verification-scenarios.md)·[V49](verification-scenarios.md).
**2026-12-08 고객 메인 가격대별 UI:** 네 가격대 탭과 Swiper는 시연용 가격대가 부여된 읽기 전용 가상 매장 목록을 표시한다. 인기 순위·실제 메뉴 가격은 주장하지 않는다. [V49](verification-scenarios.md).
**2026-12-08 고객 메인 매장 목록 데이터 원칙 변경:** 이전에는 지역별 실제 공개 매장만 홈에 표시했으나, 사용자 후속 결정으로 홈은 5개 음식 종류의 독립 가상 시드를 표시한다. 지역별 실제 공개 매장 목록은 검색 화면의 `GET /customer/discovery/stores`로 계속 조회한다. 시드는 CRM·예약 데이터로 취급하지 않는다.
**2026-12-08 고객 메인 헤더:** 오른쪽에 이용 기록(기존 `history`)과 알림함 진입 아이콘을 제공한다. 알림함 라우트는 있으나 고객 알림 조회 API는 아직 없어 준비 중 상태를 표시한다.
**2026-12-08 고객 메인 배너·카테고리 탐색:** 헤더 바로 아래 EatLog 로컬 SVG 배너 3장을 Swiper로 표시한다. 배너 래퍼는 고객 화면 폭 안에서 클리핑하고 중앙 배너 양옆에 이전·다음 배너 일부를 노출한다. “오늘 뭐 먹지?” 카테고리 탭과 매장 순위 페이지도 Swiper로 가로 드래그·터치 이동한다. 탭 선택 때 매장 목록 필터가 바뀐다.

**2026-12-07 A01·A02 인증 상태 조회 타임아웃:** 웹의 인증 API 요청이 12초 내 응답하지 않으면 로딩을 종료하고 API 실행 상태·프록시 포트를 확인하라는 메시지를 표시한다. OAuth/DB 스키마와 마이그레이션은 변경하지 않았다. [V37](verification-scenarios.md)는 미실행이다.

**2026-12-07 1E 운영 정책 UI 연결:** M03의 예약/웨이팅 사용 여부, 예약 간격·체류시간, 예약 입장·웨이팅 호출 유예, 즉시/미래 적용 선택을 CRM 설정에서 입력한다. `GET/POST /stores/{store_id}/settings/policies`로 현재·예정 버전 조회, 발행 전 검토, 저장 후 재조회와 같은 내용 재시도 키를 연결했다. 미래 시각은 매장 시간대로 해석하며 기존 예약의 `policy_id`는 유지된다. 웹 빌드 통과, 점주 브라우저 저장 시현은 남았다. [V36](verification-scenarios.md).

**2026-12-07 M01/B20 1F 공개 준비 검사:** `GET /stores/{store_id}/settings/publication-readiness`가 `stores`·`seating_resources`·`floor_plan_versions`/`floor_plan_placements`·`menu_items`·`operating_hours`·`operating_policies`의 실제 상태를 읽는다. 기본 정보와 각 필수 항목 1개 이상, 현재 발효 배치도·정책을 검사해 미충족 단계와 수량을 반환한다. 매장 소속·읽기 권한을 API에서 재검사하고, 이미 준비된 공개 매장의 마지막 메뉴·테이블·영업 구간 제거는 트랜잭션에서 409로 거부한다. `is_published`는 변경하지 않으므로 고객 C02/C04 검색·상세 404 경계와 2단계 점주 공개는 아직 별개다. [1F 계약](../architecture/store-publication-readiness-1f-contract.md)·[V35](verification-scenarios.md).

**2026-12-07 M01·M04·M05/C05·C07 1E 백엔드:** CRM 설정 B20의 `GET/POST /stores/{store_id}/settings/policies`에서 예약·웨이팅 운영 정책을 새 버전으로 발행한다. `operating_policies`와 `0014`의 중복 구간·재시도 제약, 기존 `reservations.policy_id`·`waitlist_entries.policy_id`를 사용한다. 새 신청은 현재 효력 버전을 선택하고 기존 건은 기존 버전 값을 유지한다. 직원 권한·타 매장 접근을 API에서 검사한다. 1E 편집 화면은 초안만 있고 API 미연결이며 1F 준비 검사와 2단계 점주 공개 API는 별도 구현이다. [1E 계약](../architecture/store-policies-1e-contract.md)·[V34](verification-scenarios.md).

**2026-12-07 A01·A02 로그인 개발 환경 동기화:** `apps/web/vite.config.ts`는 실행 셸 위치와 관계없이 `apps/web/.env`의 `EATLOG_API_PROXY_TARGET`을 읽어 `/api/auth/*`를 각자 API 포트로 전달한다. `social.py`의 콜백은 루트 `.env`의 `EATLOG_API_PUBLIC_URL`과 제공자 콘솔 등록 URI가 일치해야 한다. `auth_oauth_flows`·`auth_identities`·`auth_sessions` 구조는 그대로이며 마이그레이션은 추가되지 않았다. [환경 인계](../team/login-environment-handoff-2026-12-07.md)와 [V33](verification-scenarios.md) 참조.

**2026-12-07 1A~1D 동기화 보완:** M01/B20의 매장명 저장·재조회 결과를 CRM 제목과 POS 모달 제목에 전달한다. M03·M04/B35의 `GET /stores/{store_id}/pos/hours`는 CRM 설정의 동일 영업·브레이크/날짜 예외에 매장 시간대·현지 날짜·현재 영업 상태를 더해 POS 상단 요약과 전체 일정 팝오버에 표시한다. C04의 공개 매장 상세는 `GET /customer/stores/{store_id}`의 활성 메뉴·작은 이미지·주간 영업시간·날짜 예외를 사용한다. `stores`·`operating_hours`·`operating_exceptions`·`menu_items`·`media_assets`를 새 테이블 없이 연결하며 비공개 매장 404와 매장 권한을 유지한다. [1A](../architecture/store-settings-1a-contract.md)·[1C](../architecture/store-menu-1c-contract.md)·[1D](../architecture/store-hours-1d-contract.md) 계약 참조.

**2026-12-07 M04·M06·M17 POS 화면 동선:** CRM 사이드 메뉴의 `방문·주문` 진입을 제거하고, 매장 AI 버튼 위의 `POS` 버튼과 예약·좌석 화면의 방문 연결 동작으로 가상 POS 모달을 연다. 모달에는 발행된 테이블 배치도와 실제 메뉴를 좌우로, 메뉴 바로 아래에 분할 결제를, 방문 상태 목록은 맨 아래에서 테이블 배치도 카드와 같은 폭으로 표시한다. 별도의 가상 예시 화면은 제거했다. 사용 순서는 `?` 버튼을 눌렀을 때만 펼쳐진다. 기존 `store_visit_writes`·`store_crm` API와 `visits`·`sales_orders`·`payments`를 그대로 사용한다. 1440px 브라우저에서 모달 열기, 안내 펼치기, 카드 배치, 사이드 메뉴 POS 제거를 확인했다.

**2026-12-07 M04·M06·M17 결제 완료→테이블 해제:** `store_visit_writes.record_payment`는 방문의 모든 취소되지 않은 주문이 전액 결제된 마지막 요청에서 결제·방문 완료·좌석 차단 해제·이벤트를 같은 트랜잭션으로 저장한다. POS는 `visit_completed` 응답 후 테이블 배치도와 방문 목록을 즉시 재조회한다. 다중 주문의 첫 전액 결제·부분 결제는 좌석을 유지하며 동일 키 재시도는 중복 종료를 만들지 않는다. [V29](verification-scenarios.md)에서 API·DB·브라우저를 검증했다.

**2026-12-07 M01·M04·M06·M17 및 C05 최신 연결:** 매장 설정의 활성 `menu_items`를 `GET /stores/{store_id}/pos/menu`로 POS에 방문 선택 전부터 이름·가격·이미지 카드로 표시한다. 테이블 방문 후 메뉴 ID·수량 주문은 `store_visit_writes`가 서버 가격으로 계산한다. POS 현장 방문은 영업시간 미설정 매장에서도 `visits`·`seat_allocations`를 저장해 CRM 방문 목록에 표시하며, 확인된 `store_customers`만 선택 연결하고 익명은 그대로 둔다. 고객 예약 API는 매장 예약 목록에 자동 유입되고 실제 입장 전 방문을 만들지 않으며, 입장 후 같은 방문 ID로 POS를 연다. 브라우저·API 검증은 [V27·V28](verification-scenarios.md). 현재 개발 매장의 고객 공개·예약 정책은 별도 단계다.

**2026-12-07 M02·M04·M17 POS 테이블 표시·인원 기록:** `CrmPosPages`는 발행한 `floor_plan_placements`의 좌표와 `seating_resources`의 정원을 실제 POS 배치도에 표시한다. 빈 테이블 클릭→인원 입력→`store_visit_writes`의 현장 방문 생성으로 `visits`와 차단 `seat_allocations`를 함께 저장한다. 이용 중인 테이블은 같은 API가 반환한 `visit_id`·실제 `party_size`를 표시하며, 예약·호출 보류는 이용 중으로 표시하지 않는다. [V26](verification-scenarios.md)에서 브라우저와 DB 결과를 검증했다. 이전 `POS 화면 미구현` 기록은 이 변경 전 상태다.

**2026-12-07 M01·M02·M03·M06 최신 연결 상태:** 기존 `CrmStoreSettings` 1A~1D의 저장 버튼을 매장 설정 API에 연결하고 저장 후 서버 값을 재조회한다. 1B는 자유 좌표 배치도 초안·발행 후 같은 매장의 POS 테이블 조회로 확인한다. 1C 메뉴는 저장 후 POS 활성 메뉴 조회와 POS 주문 메뉴 선택에 반영된다. 1D는 주간 영업시간 및 날짜 예외를 화면에서 저장한다. 전용 테스트 DB의 실제 브라우저 흐름과 [V25](verification-scenarios.md)로 검증했다. 아래의 `화면 미연결` 표기는 연결 전 단계 기록이며 고객 공개 화면, POS 배치도 시각화, POS 영업시간 표시까지 완료됐다는 뜻은 아니다.

**2026-12-07 기석 프론트 인수 대조:** 원격 `main`의 `490e5e1`에서 `CrmStoreSettings` 1A~1D 화면 초안을 작업 폴더에 반영했다. 개발 미리보기 `?preview=crm-settings`는 인증·API 없이 입력 상태만 보여준다. 1A 저장/진행 조회, 1B 테이블·배치도 저장/발행, 1C 메뉴·이미지·판매/영구 삭제와 POS 메뉴 조회, 1D 영업시간 저장/재조회는 **모두 화면 API 미연결**이다. 백엔드 계약과 화면 필드 차이는 [V24](verification-scenarios.md)에 기록한다. 화면 틀은 기능 완료로 간주하지 않는다.

**2026-12-07 M02 화면 보정:** 1B 설정의 고정 12칸 임시 격자를 자유 좌표 캔버스로 교체했다. 드래그·직접 좌표/크기 입력은 브라우저 임시 상태에서 동작하며, 저장·발행과 POS 반영은 미구현이다. [V24](verification-scenarios.md)에서 시연 결과를 구분한다.

**2026-12-07 M01·M06·C04/1C 백엔드 부분 구현:** `store_menu`의 매장 메뉴/가격/판매 상태 API와 POS 활성 메뉴 조회, `store_media`의 이미지 업로드·접근 경계를 기존 `menu_items`·`media_assets`·`sales_order_items`에 연결했다. 공개 매장 상세의 활성 메뉴에는 작은 이미지 URL을 제공한다. [1C 계약](../architecture/store-menu-1c-contract.md)과 [V23](verification-scenarios.md)에서 DB·파일 저장·검증을 추적한다. 테스트 DB 검증 통과, CRM/POS/고객 화면 연결은 **미구현**이다.

**2026-12-07 M02/1B 백엔드 부분 구현:** 매장 설정 B20의 테이블·배치도 저장/발행을 `store_layout` API와 기존 `seating_resources`·`floor_plan_versions`·`floor_plan_placements`·`seat_allocations`에 연결했다. 가상 POS의 테이블 목록은 현재 발행된 배치도만 읽도록 보정했다. [1B 계약](../architecture/store-layout-1b-contract.md)과 [V23](verification-scenarios.md)에 경계와 검증을 기록했다. 새 마이그레이션은 없다. **테스트 DB 검증 통과, CRM/POS 화면 연결 미구현**이다.

**2026-12-07 M01/1A 백엔드 부분 구현:** CRM 설정(B01/B20)의 매장 기본 정보·진행 상태를 `store_settings`의 `GET/PATCH /stores/{store_id}/settings`에 연결했다. 기존 `stores`·`store_staff`·설정 엔터티를 재사용하고 새 마이그레이션은 없다. [1A 계약](../architecture/store-settings-1a-contract.md)과 [V23](verification-scenarios.md)에 요청/응답·권한·검증 경계를 기록했다. **테스트 DB 검증 통과, 프론트/POS 화면 연결 미구현**이며 첫 병합은 1D 완료 후다.

**2026-12-04 다음 단계 사양(작성 당시 기준):** [매장 설정→공개·검색→예약·웨이팅→이용기록→불편 접수·리뷰 사양서](../architecture/crm-customer-next-phase-spec-2026-12-04.md)는 M01~M05·M06·M08~M09·M11, C02~C08·C12, CX02를 1번 화면 흐름과 2번 배치 참고안에 대조한다. `stores`·`menu_items`·`operating_hours`·`operating_policies`·`seating_resources`·`floor_plan_versions`·`reservations`·`waitlist_entries`·`visits`·`complaints`와 리뷰 후보 엔터티, [V23](verification-scenarios.md)을 연결한다. 2026-12-07 현재 설정 1A~1C 백엔드만 부분 구현했고 해당 화면, 공개·불편 접수·리뷰 API/화면은 **미구현**이다. 현재 예약/웨이팅/방문 API의 연결 상태는 아래 기록과 구분한다.
**2026-12-07 고객 하단 내비게이션 통일:** C01·C02·C05~C07의 홈(`customer-pages.tsx`), 검색/예약/웨이팅(`customer-booking-flow.tsx`), 기타 고객 화면(`work-pages.tsx`)이 `customer-bottom-nav.tsx` 공통 푸터와 현재 페이지별 선택 상태를 사용한다. 화면 라우팅만 변경하며 API 모듈·데이터 엔터티는 변경하지 않았다. [V31](verification-scenarios.md)은 미실행이다.

**2026-12-07 고객 로고 통일:** 고객 메인(C01), 검색·매장 상세·예약·웨이팅(C02·C05~C07), 기타 고객 화면이 `customer-brand.tsx`의 같은 EatLog 로고 컴포넌트와 서체·크기 스타일을 사용한다. 화면 표시만 변경하며 API·데이터 엔터티는 변경하지 않았다. [V32](verification-scenarios.md)은 미실행이다.

**2026-12-07 1A~1D 프론트엔드 화면 초안:** `apps/web/src/crm-store-settings.tsx`를 `CrmWorkspace`의 `매장 설정`에 연결해 기본 정보/진행 상태(M01), 테이블·배치도(M02), 메뉴·가격(M01), 영업시간·예외(M01)를 빈 상태의 입력 화면으로 구성했다. 개발 서버의 `?preview=crm-settings`는 인증/API 요청 없이 이 화면을 확인한다. 임의 사업장/메뉴/시간 샘플은 두지 않으며, 입력과 추가 행은 브라우저 상태에만 있고 API 저장은 없다. POS의 수동 메뉴 UUID 입력은 비활성 메뉴 선택 UI로 바꿨다. `stores`, `seating_resources`, `floor_plan_versions`, `floor_plan_placements`, `menu_items`, `operating_hours`, `operating_exceptions`의 기존 엔터티를 대상으로 하나, 이 작업에는 조회·저장 API 연결이 없다. 동규의 계약/API 준비 후 저장→재조회·권한·오류 연결을 진행한다. [검증 시나리오](verification-scenarios.md)의 V24는 미연결 화면 확인 시나리오이며 미실행이다.

**2026-12-04 다음 단계 사양(구현 전):** [매장 설정→공개·검색→예약·웨이팅→이용기록→불편 접수·리뷰 사양서](../architecture/crm-customer-next-phase-spec-2026-12-04.md)는 M01~M05·M06·M08~M09·M11, C02~C08·C12, CX02를 1번 화면 흐름과 2번 배치 참고안에 대조한다. `stores`·`menu_items`·`operating_hours`·`operating_policies`·`seating_resources`·`floor_plan_versions`·`reservations`·`waitlist_entries`·`visits`·`complaints`와 리뷰 후보 엔터티, [V23](verification-scenarios.md)을 연결한다. 신규 설정/공개/불편 접수/리뷰 API·화면은 **미구현**이며 현재 예약/웨이팅/방문 API의 연결 상태는 아래 기록과 구분한다.

**2026-12-04 예약·웨이팅→CRM→POS 화면 연결:** 고객 검색·좌석 선택·예약·웨이팅 신청·본인 예약 목록(C02·C05~C07, CM03·CM08~CM14)을 `customer-booking-flow.tsx`에서 기존 `discovery`·`booking` API에 연결했다. 매장 B02·B03·B04·B35(M04·M05·M06·M08)는 `crm-booking-pages.tsx`에서 앱 예약/웨이팅 자동 목록, 전화 예약 이름·연락처 접수, 현장 익명 웨이팅 접수, 호출·입장 버튼을 `store_reservation_writes`·`store_waitlist_calls`에 연결했다. 예약·호출 자체는 `reservations`·`waitlist_entries`·`seat_allocations`에만 남고, 실제 입장 시 `visits`가 생성되어 `CrmPosPages`의 실방문 목록에 표시된다. POS는 익명 현장 착석을 `store_visit_writes`로 직접 등록할 수도 있다. 전화/익명 접수는 `booked_by_account_id`·`store_customer_id`를 임의 생성하지 않는다. [V22](verification-scenarios.md)에서 API·DB 경계를 검증했다. 브라우저의 실제 고객/직원 계정 왕복 시현과 배치도/메뉴 설정 UI는 추가 확인이 필요하다.

**2026-12-04 M06/B35 POS 진입 보정:** `work-pages.tsx`의 CRM 방문·주문 메뉴를 `가상 POS · 방문/주문`으로 표시하고 대시보드 바로가기와 모바일 가로 메뉴를 추가했다. 같은 `CrmPosPages`와 `visits`·`sales_orders`·`payments` 흐름을 사용하며 웹 빌드로 확인했다. 모바일 브라우저 직접 시현은 남아 있다.

**2026-12-04 A01~A02 로그인 상태 표시 수정:** 1번 공통 진입·고객 홈 C01·C02·C24·C34와 매장 전환 B38에서 `social.callback`→`auth_sessions` HttpOnly 쿠키→`auth/me`→`main.tsx` 세션 라우팅→`customer-pages.tsx` 홈 상단 계정/매장 전환 버튼을 연결했다. 로그인 상태에서 `page=login`·`page=signup`으로 재진입하지 않고 고객 홈으로 돌린다. `store_staff` 소속이 없으면 매장 등록 화면으로, 있으면 접근 검사 뒤 CRM으로 분기한다. [V01](verification-scenarios.md)의 제공자 공통 콜백·세션·매장 접근 통합 테스트와 웹 빌드를 확인했다. 실제 Google·Naver·Kakao 제공자 왕복은 계정별 현장 시현이 남아 있다.

**2026-12-04 CRM·가상 POS 6~7단계 갱신:** 1번 와이어프레임 CM15·B04·B07·B35의 C08·M04·M06~M09·M17을 `store_reservation_writes`·`customer_crm`·`store_crm`·`store_visit_writes`와 `visits`·`visit_customers`·`sales_orders`·`sales_order_items`·`sales_order_events`·`payments`·`payment_customer_attributions`에 연결했다. `0012`는 결제 전 주문 수정·취소 이력을 보존한다. [V21](verification-scenarios.md)에서 예약부터 퇴장까지 같은 방문 ID, 익명·권한·동시 좌석 요청·재시도·첫 결제 후 변경 거부를 API/DB로 검증했다. 화면·환불·직원 기본 역할표는 미구현이다. [팀원 인계서](../team/crm-pos-backend-handoff-2026-12-04.md)에 요청·응답과 실행법을 기록했다.

**2026-12-04 주문·결제 4~5단계:** 1번 B35·CM15·B07 흐름의 M06·M17·C08·M09에서 `store_visit_writes` 주문은 `menu_items`의 같은 매장 활성 가격으로 계산하고 `sales_order_items`에 메뉴·가격 스냅샷을 저장한다. 결제는 `payments`와 `payment_customer_attributions`를 한 트랜잭션에 저장하고, `store_crm`의 방문 전체/개인/미귀속 금액과 `customer_crm`의 본인 금액을 분리한다. `source_key` 재시도·초과·타 방문 고객 거부를 [V21](verification-scenarios.md)에서 검증했다. 주문 수정·취소는 6단계에서 구현했고 환불·화면 연결은 미구현이다.

**2026-12-04 방문·CRM 2~3단계 기록:** 1번 CM15·B04·B07 흐름의 C08·M04·M06·M09에서 예약 입장 `store_reservation_writes`→`store_customers`·`visits`·`visit_customers` 동시 저장, 고객 본인 `customer_crm` 조회, 매장 `store_crm` 방문·고객·메모 조회/쓰기를 연결했다. `0011`은 방문 당시 확인 계정을 보존하며 직원 확인자와 고객 소유자를 분리한다. [V21](verification-scenarios.md)의 방문 ID 일치·권한·노쇼 제외 일부를 API/DB에서 검증했다. 이후 개인 결제 귀속·메뉴 ID 주문은 위 4~5단계에서 연결했다. CRM 화면·환불은 미구현이다.

**2026-12-04 DB 1단계 기록:** C08·M04·M06~M09·M17의 `0010_visit_payment_attribution.sql`에 방문당 대표 고객 유일 제약과 결제별 같은 주문·방문·매장 고객 귀속 FK를 추가했다. 이후 예약 입장·고객 이력·CRM API는 2~3단계, 결제 귀속 API는 4~5단계에서 연결했다. 화면 연결은 **미구현**이다.

**2026-12-04 CRM·POS 공통 계약:** 1번 와이어프레임 CM15·B04·B07·B35 흐름의 C08·M04·M06~M09·M17을 [공통 계약](../architecture/crm-pos-handoff-contract-2026-12-04.md)에 연결한다. 예약 입장 `store_reservation_writes`·고객 이력 `customer_crm`·매장 CRM `store_crm`·주문/결제 `store_visit_writes`와 `store_customers`·`visits`·`visit_customers`·`menu_items`·`sales_orders`·`sales_order_events`·`payments`·`payment_customer_attributions`·`store_staff`를 [V21](verification-scenarios.md)에 함께 대조한다. 직원별 기본 역할표·환불·화면은 후속 범위다.

**2026-12-04 A01~A02 변경:** Google·Naver·Kakao 가입·로그인만 목표로 하고 mock 동일인 확인은 유지한다. 세 제공자 시작·콜백·가입·연결 API와 공통 시작·첫 가입·기존 계정 연결 화면은 연결했으며 전환은 **부분 구현**이다. Kakao 신규 가입 1건을 개발 DB에서 확인했고 Google·Naver 실제 왕복과 기존 로컬 계정 3개의 연결은 남았다. [단계별 사양서](../architecture/social-only-auth-transition.md)에 따라 A01 화면, `auth`·`social` API, `accounts`·`auth_identities`·`account_person_keys`·`auth_sessions`·`store_staff`, [V01](verification-scenarios.md)을 함께 검증한다.

[Notion 유즈케이스](https://app.notion.com/p/42ae13efd56881b3a8f0e5180ea23319)의 ID·이름을 보존하고 [논리 ERD 기능–엔터티 대응표](https://app.notion.com/p/42ae13efd56881c88157d4a728e86bcf)를 연결했습니다. 화면 칸은 [고객 화면](https://app.notion.com/p/42ae13efd568802b8615db080887f46e)과 [매장 화면](https://app.notion.com/p/42ae13efd56880c1bf07e10bb4a2c523)에 대한 **영역 수준 안내**입니다. API 모듈 칸은 도메인 분류이며 실제 라우트·DB 연결 여부는 구현 상태와 계약 문서를 확인합니다. 검증 시나리오는 [시나리오 목록](verification-scenarios.md)을 참조합니다.

A01~A02의 응답·데이터·권한 계약은 [공통 인증 계약](../architecture/auth-contract.md)에 기록했다. [인증 구현 현황](../architecture/auth-implementation.md)에 가상 인물 시드·물리 스키마·API와 검증 범위를 기록했다. 이 학원 프로젝트의 본인확인은 mock만 사용한다. C05~C07·M04~M05의 호출 좌석·상태·화면·DB·검증은 [자리·시간·상태 계약](../architecture/seat-time-state-contract.md)에 연결한다.

| ID | 유즈케이스 | 화면 영역 | API 모듈 제안 | 논리 ERD 주요 엔터티 | 구현 상태 |
| --- | --- | --- | --- | --- | --- |
| A01 | 회원가입·로그인 | 공통 계정·모드 · 로그인/가입 UI 시안 | auth, social | accounts, auth_identities, account_profiles, identity_verifications, auth_mock_people, account_person_keys, auth_sessions | 부분 구현: 웹 시작 화면의 카카오·네이버·구글 버튼을 같은 너비의 세로형 브랜드 버튼과 한글 문구로 구성하고 각 `/auth/{provider}/start`에 연결. 소셜 첫 가입·명시적 연결·세션 API와 개발용 로컬 이전 경로를 제공. [V01](verification-scenarios.md)의 가짜 제공자 통합 테스트와 Kakao 신규 가입 1건을 확인. Google·Naver 실제 왕복과 Kakao 재로그인은 미검증 |
| A02 | 고객·매장 모드 전환 | 공통 계정·모드 → 매장 등록·선택 → CRM | auth, store_onboarding | accounts, stores, store_staff, store_registration_requests | 부분 구현: 신규 계정 매장 등록과 owner 소속 원자적 저장, `/auth/me` 재조회·접근 검사 후 CRM 진입 및 비공개 경계 검증. 직원 합류·공개 전환은 미구현. [사양](../architecture/store-onboarding-crm-contract.md), V20 |
| A03 | 계정·알림 설정 | 공통 계정·모드 | accounts | account_profiles, notification_settings, notifications | 미구현 |
| C01 | 주변 음식점 탐색 | 고객 메인·검색 화면 | discovery | stores, food_categories, store_food_categories, menu_items | 부분 구현: 지역/현재 위치의 공개 매장 조회와 음식 분류 탭 필터. 매장별 분류 데이터 입력 및 예약/웨이팅 가능 필터·인기도·사진은 미구현. [V44](verification-scenarios.md) |
| C02 | 음식점·메뉴 검색 | 고객 홈·검색·매장 상세 | discovery | stores, menu_items | 부분 구현: 공개 활성 매장을 매장명/판매 중 메뉴명으로 검색하고 검색어 전달·검색/빈/오류 상태·상세 이동 연결. 음식 카테고리·위치 기반 검색·행동 이벤트 미구현. [V39](verification-scenarios.md) |
| C03 | 맞춤 추천 확인 | 고객 화면·마이페이지 | discovery | behavior_events, food_preferences, visit_time_preferences, recommendation_runs, recommendation_items, visits, sales_order_items, item_customer_attributions, promotions | 미구현 |
| C04 | 음식점 상세 확인 | 고객 화면·마이페이지 | discovery, store_hours | stores, store_images, menu_items, operating_hours, operating_exceptions, operating_policies | 부분 구현: 공개 매장 상세 API가 1D 영업시간·예외를 읽는다. 고객 화면 연결은 미구현. [1D 계약](../architecture/store-hours-1d-contract.md) |
| C05 | 배치도에서 자리 선택·예약 | 고객 화면·마이페이지 CM08~CM10, 매장 B20 | booking, store_reservation_writes | operating_hours, operating_exceptions, operating_policies, reservations, seating_resources, floor_plan_versions, floor_plan_placements, seat_allocations, seating_blocks | 부분 구현: 설정 기반 시간·테이블 조회, 고객/전화 예약 쓰기·중복 배정 검사, 매장 입장·노쇼 API. 고객 시간 선택 UI·양쪽 브라우저 연속 검증은 후속. [V40](verification-scenarios.md) |
| C06 | 예약 내역 관리 | 고객 화면·마이페이지 | booking | reservations, reservation_events, notifications | 부분 구현: 고객 예약 조회·변경·취소. 알림·지각 재응대 미구현 |
| C07 | 웨이팅 이용 | 고객 화면·마이페이지 | booking, store_waitlist_calls | waitlist_entries, waitlist_events, visits, notifications, notification_deliveries, seat_allocations | 부분 구현: 고객 신청·조회·취소·명시적 재웨이팅 API와 고객 예약·웨이팅 내역 화면의 상태/대기 순서 조회. 알림·화면의 신청/취소·호출 응대는 미구현. [호출·입장 API](../architecture/store-waitlist-call-api.md), [재웨이팅 계약](../architecture/rewait-walkin-pos-api.md), [V44](verification-scenarios.md) |
| C08 | 방문·이용 음식 이력 확인 | 고객 화면·마이페이지 CM15 | customer_crm, store_reservation_writes | visits, visit_customers, store_customers, item_customer_attributions, payment_customer_attributions | 부분 구현: 예약 입장→확인 앱 계정→`GET /customer/me/visits`→본인 이용기록 화면. 개인 메뉴와 결제는 명시 귀속만 표시하고 빈 결과·조회 오류를 구분한다. 환불 미구현, [V21·V39](verification-scenarios.md) API/DB 일부 검증·웹 빌드 확인 |
| C09 | 이벤트·쿠폰 이용 | 고객 하단 메뉴 마이 → 마이페이지 → 이벤트·쿠폰 | customer_crm | promotions, coupon_templates, issued_coupons, coupon_redemptions | 진입 화면만 제공. 조회·사용 API는 미구현. 하단 마이에서 이벤트·쿠폰 화면에 진입하고 다시 하단 메뉴로 이동하는지 확인 |
| C10 | 매장 멤버십 가입·연결 | 고객 화면·마이페이지 | customer_crm | store_customers, store_memberships, membership_events, membership_policies, identity_verifications, customer_account_links | 미구현 |
| C11 | 관심사·홍보 수신 설정 | 고객 화면·마이페이지 | customer_crm | food_preferences, visit_time_preferences, customer_consents, notification_settings | 미구현 |
| C12 | 불편 접수·처리 결과 확인 | 고객 화면·마이페이지 | complaints | complaints, complaint_messages, complaint_events | 백엔드 구현: 본인 방문/예약 접수·조회, 공개 답변·처리 상태 조회. 화면 및 첨부파일 미구현. [V41](verification-scenarios.md) |
| C13 | 고객 AI 이용 | 고객 AI 진입·대화(1번 와이어프레임 대조표의 고객 AI 흐름) | ai, auth, discovery, booking, customer_crm, complaints | ai_sessions, ai_messages, ai_turns(0019), ai_execution_runs, ai_tool_events(0020); ai_action_confirmations(논리 후보) | 부분 구현: 대화 저장·복원·삭제·재시도, 공개 매장 검색·상세·예약 가능 좌석과 본인 예약·웨이팅·방문·불편 접수 읽기 도구, 30일 실행 메타데이터. 고객 화면·실제 외부 모델 왕복은 미검증. [AI 3~4단계 계약](../architecture/ai-read-tools-and-audit-stage-3-4.md)·[V43](verification-scenarios.md)·[V44](verification-scenarios.md) |
| M01 | 매장 정보·메뉴 관리 | 매장 등록 화면·CRM 설정·대시보드 | store_onboarding, store_settings, store_menu, store_media, store_hours | stores, store_staff, store_registration_requests, media_assets, menu_items, sales_order_items.menu_item_id_snapshot, operating_hours, operating_exceptions | 부분 구현: 매장 등록·CRM 진입, 1A 기본 정보, 1C 메뉴·가격·이미지·판매 중지/재개·영구 삭제, 1D 영업시간·휴무/특별 영업 API. CRM 설정·POS/고객 화면 연결은 미구현. [1A 계약](../architecture/store-settings-1a-contract.md), [1C 계약](../architecture/store-menu-1c-contract.md), [1D 계약](../architecture/store-hours-1d-contract.md) |
| M02 | 테이블·좌석 배치도 구성 | 매장 설정 B20·POS B35 | store_layout, store_visit_writes | seating_resources, floor_plan_versions, floor_plan_placements, seat_allocations | 부분 구현: 1B 테이블/배치도 설정·발행 API와 발행 배치도 기준 POS 테이블 조회. 테스트 DB 검증 통과, CRM 설정·POS 배치 화면 미구현. [1B 계약](../architecture/store-layout-1b-contract.md) |
| M03 | 예약·웨이팅 운영 기준 설정 | 매장 화면·대시보드 | store_hours, store_policies, booking | operating_hours, operating_exceptions, operating_policies, seating_blocks | 부분 구현: 1D 영업시간·예외와 1E 정책 조회·발행은 API 연결. 1E 점주 브라우저 저장·재조회 시현은 남음. [1D 계약](../architecture/store-hours-1d-contract.md), [1E 계약](../architecture/store-policies-1e-contract.md), [V34·V36](verification-scenarios.md) |
| M04 | 예약·좌석·방문 상태 관리 | 매장 B02 예약·좌석·대시보드 | booking, store_reservation_writes, store_waitlist_calls, store_visit_writes | reservations, reservation_events, seat_allocations, visits, visit_events | 부분 구현: 예약 유예 만료·입장·사유 있는 수동 노쇼를 CRM 목록에 연결하고 처리 후 목록·좌석 재조회. 웨이팅 입장과 현장 착석·퇴장 API 유지. 자동 만료·전체 브라우저 시현은 미구현. [예약 API](../architecture/store-reservation-arrival-api.md), [웨이팅 API](../architecture/store-waitlist-call-api.md), [V46](verification-scenarios.md) |
| M05 | 웨이팅 운영 | 매장 B03 웨이팅·대시보드 | booking, store_waitlist_calls | waitlist_entries, waitlist_events, seat_allocations, visits; 알림은 후속 | 부분 구현: 호출·만료·앱 고객 재호출·입장 화면에 대기 중 정보 수정과 사유 있는 직원 취소를 연결. 호출 중 취소 시 좌석 배정 해제. QR·알림·전체 브라우저 시현은 미구현. [호출·입장 API 계약](../architecture/store-waitlist-call-api.md)·[V47](verification-scenarios.md) |
| M06 | 방문·주문·결제 내역 기록 | 매장 B35·CRM B07 | store_visit_writes, store_crm | visits, menu_items, sales_orders, sales_order_items, sales_order_events, payments, payment_customer_attributions | 부분 구현: 실제 방문의 메뉴 ID·서버 가격 주문, 결제 전 수정·취소 이력, 분할 결제·확인 고객 귀속/미귀속, CRM 전체·개인 금액 조회. 환불·화면 미구현. [V21](verification-scenarios.md) |
| M07 | 매장 멤버십 운영 | 매장 화면·대시보드 | operations | membership_policies, store_memberships, membership_events, store_customers, points_ledger | 미구현 |
| M08 | 익명 방문 건 관리 | 매장 화면·대시보드 | store_visit_writes | visits, sales_orders, sales_order_items, payments | 부분 구현: 익명 현장 착석·퇴장·가상 POS, 계정/매장 고객 자동 생성 없음. [현장 방문·POS 계약](../architecture/rewait-walkin-pos-api.md) |
| M09 | 고객 이력·요청 사항 관리 | 매장 B07 CRM | store_crm | store_customers, visit_customers, visits, customer_notes | 부분 구현: 매장별 방문·고객 조회와 메모 조회·작성·수정 API. `owner`/명시 권한 검사. 요청 사항·화면·역할별 기본표 미구현, [V21](verification-scenarios.md) 일부 검증 |
| M10 | 이벤트·맞춤 홍보·쿠폰 운영 | 매장 화면·대시보드 | customer_crm | campaign_visit_attributions, customer_segments, segment_customers, promotions, promotion_menu_items, coupon_templates, issued_coupons, coupon_redemptions, campaigns, campaign_recipients, customer_consents, notifications, notification_deliveries | 미구현 |
| M11 | 불편 처리·결과 관리 | 매장 화면·대시보드 | complaints | complaints, complaint_messages, complaint_events, store_staff | 백엔드 구현: 매장 소속·권한별 조회, 공개 답변과 내부 메모 분리, 종결. 화면 미연결. [V41](verification-scenarios.md) |
| M12 | 다음 고객관리 행동 확인 | 매장 화면·대시보드 | customer_crm | customer_segments, segment_customers, customer_actions, visits, visit_customers | 미구현 |
| M13 | 운영·고객관리 결과 분석 | 매장 B01 대시보드·B14~B17 분석 리포트 | store_crm | visits, sales_orders, payments, stores, store_staff; 확장 후보: report_metric_results, metric_definitions, report_runs | 부분 구현: `GET /crm/summary`의 기간 합계와 `GET /crm/daily-report`의 매장 현지 7·30일 방문/결제 추이를 화면에 연결. `reports.read` 재검사, 환불·노쇼율·재방문·캠페인 성과 및 내보내기는 미구현. [일별 조회 계약](../architecture/crm-daily-report-2026-12-08.md)·[V45](verification-scenarios.md) |
| M14 | 노쇼 현황 분석 | 매장 화면·대시보드 | analytics | report_metric_results, reservations, reservation_events, operating_policies, metric_definitions, report_runs | 미구현 |
| M15 | 분석 결과 내보내기 | 매장 화면·대시보드 | analytics | report_metric_results, export_jobs, report_runs, media_assets, store_staff, audit_events | 미구현 |
| M16 | 매장 AI 이용 | 매장 AI 진입·대화(1번 와이어프레임 대조표의 매장 AI 흐름) | ai, auth, store_crm, complaints | ai_sessions, ai_messages, ai_turns(0019), ai_execution_runs, ai_tool_events(0020), store_staff; ai_action_confirmations(논리 후보) | 부분 구현: 매장 고정 대화, 권한별 매장·예약·웨이팅·CRM 읽기 도구와 실행 메타데이터. 조회마다 매장 소속·역할을 재검사한다. 화면·실제 외부 모델 왕복은 미검증. [AI 3~4단계 계약](../architecture/ai-read-tools-and-audit-stage-3-4.md)·[V43](verification-scenarios.md)·[V44](verification-scenarios.md) |
| M17 | 가상 POS 기록·입력 | 매장 B35 | store_visit_writes | visits, menu_items, sales_orders, sales_order_items, sales_order_events, payments, payment_customer_attributions | 부분 구현: 가상 POS 주문·수정·취소·결제를 방문 ID에 저장, 서버 가격·분할 결제 귀속·중복 키·첫 결제 후 변경 거부. 외부 POS 연동은 폐기; 환불·후속 화면 검증은 별도. [POS 계약](../architecture/crm-pos-handoff-contract-2026-12-04.md)·[V08](verification-scenarios.md) |
| CX01 | 관심 매장·즐겨찾기 | 검토 후보 | 검토 대기 | x_favorites | 채택 미정 |
| CX02 | 리뷰 | 고객 방문 기록·매장 CRM | reviews, review_media | reviews, review_uploads, review_media, review_revisions, media_assets | 백엔드 구현: 확인된 방문당 1개, 별점·글·영수증·현장 사진 필수, 삭제 후 재작성 거부, 본인 수정/삭제·매장 조회·공개 리뷰 조회. 공개 답변·화면 미구현. [V41](verification-scenarios.md) |
| CX03 | 알레르기·제외 재료 설정 | 원본 검토 후보 | 구현 대상 제외 | x_dietary_items, x_user_dietary_preferences(원본 논리 ERD에만 존재) | **2026-12-07 폐기 확정:** 항목 사전과 개인 제외 재료 설정 모두 구현하지 않음 |

원본에는 33개 기획 유즈케이스와 3개 검토 후보가 있습니다. 현재 CX03은 폐기, CX02는 채택·백엔드 구현, CX01은 검토 대기입니다. `미구현`에는 화면 틀·폴더 생성이 포함되지 않습니다. 기능 착수 시 화면 경로, API 경로, 물리 테이블, 테스트 링크를 행 단위로 추가합니다.


2026-12-03 고객 UI 시안: A01 로그인·가입 화면과 C01 고객 메인 화면을 apps/web/src/customer-pages.tsx에 구성한다. A01은 서버 인증 API가 일부 구현되어 있으나 프론트 화면·API 연동은 미완료이므로 기존 부분 구현 상태를 유지한다. C01은 예시 화면만 있으며 탐색 API와 실제 매장 데이터가 연결되지 않아 미구현으로 유지한다.

2026-12-03 A01~A02 연동: `apps/web/src/auth-client.ts`·`main.tsx`에서 인증 세션·매장 소속을 확인하고, `customer-pages.tsx` 가입·로그인 요청 및 `work-pages.tsx` 모드 진입·로그아웃을 연결했다. `npm.cmd run build`, 로컬 Vite 프록시 경유 인증 API, `tests/integration_auth.py` 5건을 검증했다. Chrome headless에서 비로그인 CRM 직접 진입 차단, 고객 로그인·새로고침·로그아웃, 매장 로그인·CRM 진입, mock 코드 입력 시 기가입 안내를 확인했다. C05~C07·M04~M05 화면의 예약·웨이팅 데이터는 여전히 시안이며 완료 화면이 DB 저장을 뜻하지 않는다.

## 2026-12-08 AI chatbot frontend (C13, M16)

| Use case / screen | Flow | API modules | Entities | Verification |
| --- | --- | --- | --- | --- |
| C13 / customer home to dedicated chat | Authenticated customer -> server session -> READ answer -> restored messages | `domains/ai/sessions.py`, `agent.py`, `harness.py`, `tools.py`, `apps/web/src/ai-chat*` | `ai_sessions`, `ai_turns`, `ai_messages`, customer READ entities | V44; live browser pending |
| M16 / CRM floating chat | Selected store -> server membership check -> scoped session -> READ answer | Same modules plus store access checks | Conversation entities, authorized merchant READ entities | V44; live browser pending |

Structured merchant READ cards and nine WRITE preview cards are implemented; WRITE execution and approval persistence remain disabled. Customer-specific booking/waitlist structured cards still require separate verification. Tailwind setup: 미구현 (npm DNS unavailable); existing MUI rendering retained.

[2026-12-08 AI 화면별 검수](../architecture/ai-frontend-screen-audit-2026-12-08.md): 고객·매장 각 35페이지의 화면 ID별 구현·보류·미검증 상태.
# AI 챗봇 2026-12-08 UX 변경

고객·매장 화면 ID, 실제 API·데이터 엔터티, 검증·미검증 결과는 [AI 챗봇 UX 검수](../architecture/ai-chat-ux-review-2026-12-08.md)에 연결한다. 고객 공개 매장 검색은 `search_public_stores`, 세션은 `ai_sessions`와 `ai_messages`, 진행 이벤트는 세션 스트림 API가 담당한다. 예약 직접 진행은 기존 고객 예약 화면으로 연결하고 AI WRITE 하네스는 비활성으로 유지한다.
