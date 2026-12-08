# 와이어프레임 1·2 대조 및 개발 기준안

2026-12-04 후속 계획 대조: 1번의 매장 B20 테이블 설정·B02 예약·B03 웨이팅·B04 입장·B07 CRM·B35 POS와 고객 CM03 검색·CM08~CM15 예약/이용기록·불편 접수 화면을 [다음 단계 사양](../architecture/crm-customer-next-phase-spec-2026-12-04.md)의 작업 순서에 연결했다. 2번은 CRM 대시보드와 고객 모바일 배치 참고만 한다. 리뷰 CX02는 검토 후보로 남아 작성·공개 정책을 먼저 결정한다. 사양 작성 자체는 화면 구현이나 승인 완료가 아니다.

검토일: 2026-12-02. 사용자 결정: **1번은 화면 순서·사용자 행동·상태 분기의 기준, 2번은 화면 배경 디자인·정보 배치·시각적 위계의 참고안**으로 사용한다. 고객 메인은 플랫·미니멀 모바일 UI, 매장 CRM은 머티리얼 대시보드 UI라는 기존 방향을 함께 따른다. 화면의 예시 문구를 예약·개인정보·매장 운영 정책으로 확정하지 않는다.

## 자료와 판정

번호는 [Notion 와이어프레임 제안](https://app.notion.com/p/42ae13efd56880858c11e52ac34b8944)의 1·2번 표기를 따른다.

| 안 | 확인한 자료 | 범위와 장점 | 현재 구조와의 차이 |
| --- | --- | --- | --- |
| **1번 — 화면 흐름 기준** | 제안 페이지의 `EATLOG_Wireframe_Final.zip`, PNG 166장: 고객 PC 40·모바일 40, 매장 PC 47·태블릿 15·모바일 15, 지도 비교 9 | 고객의 탐색→좌석 예약→웨이팅→방문·혜택·AI와 매장의 좌석·예약→입장·방문→CRM·분석·AI가 화면 단위로 연결된다. 두 파이프라인의 경계와 담당 업무를 추적하기 쉽다. | 회색조 구조 시안이다. 예약 상태, 위치·지도, AI 실행 등은 별도 정책 검토가 필요하다. 다수 화면을 모두 초기 구현 범위로 볼 수 없다. |
| **2번 — 배경·배치 참고** | [Notion 와이어 프레임](https://app.notion.com/p/42ae13efd56880fb8f7be2dbb0f53644)의 이미지 19장: 고객·공통 PC 17, 매장 PC 대시보드 1, 고객 모바일 홈 1 | 고객 PC의 검색·매장 상세·좌석 선택·예약 입력·완료가 상세하다. 15·16번째 이미지는 고객/매장 모드 선택·전환을 보여주고, **‘매장용 와이어 프레임’ 아래 18번째 이미지는 매장 운영 대시보드**를 보여준다. 여기에는 매장 선택, 예약·웨이팅, 메뉴·테이블 관리, 매출 분석, 주문·결제 기록, 고객 CRM, 운영 설정으로 가는 진입점과 지표·차트가 있다. 고객 모바일 홈도 플랫한 탐색 구성을 보여준다. | 매장 대시보드의 **후속 상세 화면**은 첨부되지 않아 입장 처리→방문 기록→CRM 갱신과 좌석 설정·운영 처리의 입력·상태를 화면만으로 확인할 수 없다. 고객 모바일 예약 흐름도 홈 외 화면은 없다. |

**적용 규칙:** [유즈케이스 추적표](traceability.md)와 [작업 파이프라인](../team/development-pipeline.md)의 예약→입장→방문→CRM 흐름, 화면 진입·다음 단계·상태 분기는 1번을 따른다. 고객 홈·검색·예약 폼과 매장 대시보드의 배경, 여백, 카드·패널 배치, 정보의 시각적 위계는 2번을 참고한다. 2번에서 보이는 새로운 버튼·기능이나 상태 문구는 자동으로 기능 범위나 정책에 추가하지 않고 대조표에 기록한다.

## 기준안 1번과 기존 요구사항 대조

이미지 번호는 ZIP 내부 파일명의 접두사다. `C`=고객 PC, `CM`=고객 모바일, `B`=매장 PC, `BT`=매장 태블릿, `BP`=매장 모바일. 아래는 **화면 존재와 주요 입력·상태의 대조**이며, 클릭 가능한 프로토타입·API 동작 검증 결과가 아니다.

| 업무 흐름 | 1번 화면 근거 | 유즈케이스 / 유저플로우 | ERD 대조 대상 | 판정 |
| --- | --- | --- | --- | --- |
| 계정·매장 모드 | C01·C02·C24·C34, B38 | A01~A02, 공통 진입 | `accounts`, `auth_identities`, `auth_mock_people`, `account_person_keys`, `identity_verifications`, `store_staff`, `stores` | 1번의 진입 흐름에 공통 가입·로그인 시작 화면과 mock 확인/기존 계정 안내 상태를 추가. 실제 본인확인 API는 사용하지 않음. mock 코드 UI와 매장 접근 권한 세부는 프론트 연동에서 확인 |
| 고객 탐색·매장 상세 | CM03·CM04·CM07·CM39·CM40, C03·C04 | C01~C04, 고객 탐색 | `stores`, `menu_items`, `operating_hours`, `behavior_events` | 적합. 외부 식당 정보와 자체 가상 매장의 필드·예약 가능 여부 분리 필요 |
| 좌석 선택·예약·변경 | CM08~CM10·CM14·CM25·CM26·CM37·CM41·CM42, B02·B20·B26·B27·B33 | C05~C06, M02~M04, 고객 예약↔매장 처리 | `floor_plan_versions`, `seating_resources`, `seat_allocations`, `reservations`, `reservation_events` | 양쪽 화면 연결 가능. 예약 내역에서 API가 허용하는 `confirmed`·`grace_expired` 상태에만 취소 버튼을 보이고 확인 후 취소한다. 접수/확정·좌석 선점/배정 및 그 외 변경·취소 정책은 미결정 |
| 웨이팅·호출·입장 | CM11·CM12·CM32·CM35, B03·B25·B34·B47, BP03·BP25·BP34·BP47 | C07, M04~M05, 대기→호출→입장 | `waitlist_entries`, `waitlist_events`, `visits`, `visit_events` | 양쪽 화면 연결 가능. 예상 시간 산정·호출 만료 규칙 미결정 |
| 실제 방문·주문·고객 연결 | CM15·CM33, B04~B08·B24·B28·B35·B41 | C08, M06·M08~M09, 현장/예약 방문→기록 | `visits`, `visit_customers`, `store_customers`, `sales_orders`, `payments` | 흐름이 드러남. 익명 방문을 가짜 회원으로 만들지 않고, 예약/웨이팅 자체를 방문으로 집계하지 않도록 구현 필요 |
| 혜택·멤버십·홍보 | CM16·CM17·CM27·CM29·CM30, B10~B13·B23·B29·B30·B32·B39·B40 | C09~C11, M07·M10 | `store_memberships`, `promotions`, `issued_coupons`, `campaigns`, `customer_consents` | 화면은 있음. 수신 동의, 발송·사용 처리, 회원 연결 조건은 미결정 |
| 불편 처리·분석·AI | CM18·CM22·CM23·CM28·CM31·CM38, B09·B14~B17·B22·B36·B37·B43~B45 | C12~C13, M11~M16 | `complaints`, `report_runs`, `ai_sessions`, `ai_tool_actions`, `ai_action_confirmations` | 화면은 있음. AI 초안·사용자 확인·업무 실행, 공개 범위·다운로드 권한을 분리해야 함 |

## 확인된 차이와 처리

| 항목 | 관찰한 화면·근거 | 처리 |
| --- | --- | --- |
| 예약 결과 상태 | 1번 C10은 “예약을 접수했어요”와 `접수` 상태를 보이고, B02에는 `접수`·`확정`이 구분된다. 2번 이미지 05는 즉시 “예약 완료”로 표시한다. | **1번의 상태 구분을 대조 기준으로 사용.** 실제로 자동 확정할지 매장 승인 후 확정할지는 [미결정 목록](../decisions/open-questions.md)에서 정한다. 고객 화면은 API가 반환한 상태와 일치시킨다. |
| 취소·지각·호출 문구 | 2번 이미지 04에는 방문 10분 전 취소, 15분 지각 시 자동 취소가 적혀 있고 이미지 06에는 호출 후 10분 내 미방문 시 취소가 적혀 있다. | 모두 **예시 문구**로 기록한다. 시간 제한·자동 상태 전이는 정책 결정과 검증 시나리오 작성 뒤 적용한다. |
| 매장 운영의 깊이 | 2번 이미지 18은 **매장 운영 대시보드**로, 예약·웨이팅 현황과 매출 추이, 메뉴·테이블·주문·결제·CRM 진입점을 분명히 담고 있다. 1번은 B04 방문 등록, B07 CRM, B20 좌석 설정, B35 주문·결제 입력 등 후속 화면도 있다. | 2번의 대시보드 구조를 CRM 첫 화면의 참고안으로 인정한다. 후속 업무의 입력·상태와 데이터 생성 시점은 1번을 사용해 M01~M17과 대조한다. |

| 리뷰 기능 제안 | 2번 이미지 09의 이용 기록에 `리뷰 작성` 버튼이 있다. | 기존 추적표의 `CX02` 검토 후보이므로 버튼만 보고 채택하지 않는다. 범위를 정하면 유즈케이스·ERD에 반영한다. |
| UI 방향 | 1번 CM03은 좁은 화면, 하단 탭, 단순 카드; B01·B07은 왼쪽 탐색과 지표·목록 패널을 갖춘 대시보드다. 2번 이미지 19의 고객 모바일 홈은 플랫한 화면이고, 이미지 18의 매장용 화면은 지표 카드·추이 그래프·업무 바로가기가 있는 대시보드다. | 기존 [디자인 방향](../architecture/design-system.md)의 고객 플랫·미니멀 모바일 UI, 매장 머티리얼 대시보드 UI를 유지한다. 두 안 모두 회색조 구조 시안이므로 세부 색·컴포넌트는 별도 확정한다. |
| 범위·데이터 현실성 | 1번 ZIP에는 다수의 부가 화면과 지도 포함/미포함 비교 시안이 있으며, 예시 식당·날짜·수치는 고정된 목업 데이터다. | PNG 수를 구현 범위로 해석하지 않는다. 지도 도입, 실제 식당 API 노출, 가상 매장 예약 가능 여부는 별도 요구사항과 데이터 출처 규칙에 맞춰 결정한다. |

2026-12-08 B01·B14~B17/M06·M08·M13 후속 대조: 대시보드의 오늘 결제액과 7일 추이, 분석 리포트의 7·30일 방문·결제 집계는 매장별 실제 `visits`·`payments`를 `store_crm`에서 읽는다. 1번 화면의 운영 결과 흐름과 2번의 지표 카드 배치를 적용하며, 예약·웨이팅만으로 방문을 만들지 않는다. 순매출·환불·재방문·캠페인 지표는 미구현으로 유지한다. [계약](../architecture/crm-daily-report-2026-12-08.md)·[V45](verification-scenarios.md).

2026-12-08 B02·B03/M04~M05 후속 대조: CRM 예약 목록은 기존 `confirmed → grace_expired → no_show` 매장 API와 좌석 해제·이벤트를 연결한다. B03의 비활성 정보 변경·취소 버튼은 호출 전 인원/현장 호칭 수정과 대기·호출·만료 건의 사유 있는 직원 취소로 연결한다. 호출 중 취소는 `seat_allocations`의 차단 배정을 함께 해제한다. 앱 신원·순번은 변경하지 않고 방문/노쇼를 임의 생성하지 않는다. [예약 API](../architecture/store-reservation-arrival-api.md)·[웨이팅 API](../architecture/store-waitlist-call-api.md)·[V46·V47](verification-scenarios.md).

## 다음 확정 작업

1. 네 명이 A01~A02의 가입·로그인·고객/매장 모드와 소속 확인 화면(C01·C02·C34, B38)을 먼저 대조한다. 계정·소속 최소 API/DB 계약과 권한 거부를 정하고 첫 실행 흐름을 연결한다.
2. 오기석은 로그인 후 고객 홈과 매장 대시보드/관리 화면의 화면 ID·입력·오류·빈 상태를 정리한다. 배경·여백·카드/패널 배치·정보 위계는 2번의 고객 화면과 매장 대시보드를 참고한다.
3. 사용자 담당자는 로그인·현재 사용자·매장 소속/권한 API와 최소 물리 모델을 구현한다. 홍지수는 로그인한 매장 사용자에 필요한 매장·메뉴·좌석·운영 설정(M01~M03)의 화면 필드 ↔ API ↔ 데이터 계약을 맞춘다. 권문정은 고객 화면에서 필요한 매장 조회 필드를 확인한다.
4. 서비스 가입·로그인 이후부터 AI·DB 담당과 오기석은 고객/매장 챗봇(C13/M16)의 진입·대화·인증된 세션을 설계·구현한다. 업무 실행은 해당 API가 준비된 뒤 연결한다.
5. 그다음 권문정은 고객 CM08~CM10/CM26의 예약·자리 선택 상태를, 홍지수는 매장 B02/B20/B33의 예약 처리·좌석 상태와 B03~B08/B24/B35의 입장·방문·CRM·가상 POS 데이터 생성 시점을 대조한다. 고객 CM12/CM15의 방문 조회는 양쪽의 같은 방문 ID를 사용한다.
6. 남은 차이는 [결정 목록](../decisions/open-questions.md)에 근거와 함께 정리하고, 해당 단계의 기능 범위·API 계약·최소 물리 스키마를 확정한다. 이 문서는 전체 MVP 확정을 대신하지 않는다.


## 2026-12-04 A02·M01 매장 진입 대조

2026-12-04 예약·웨이팅→POS 연결 대조: 1번 CM08~CM10의 고객 매장·일시·좌석 선택과 B02/B03의 매장 예약·웨이팅 목록, B04 입장 확인, B35 실제 방문 주문 흐름을 기준으로 구현했다. 2번의 대시보드 배치는 매장 화면의 카드·패널 구조에만 참고했다. 기존 화면의 예약 UUID 직접 입력은 목록 항목별 입장 버튼으로 교체했다. B02의 전화 예약은 이름·연락처·일시·테이블 입력으로 유지하며 앱 계정으로 자동 귀속하지 않는다. 예약/호출 단계에는 POS 방문을 만들지 않고 B04의 입장 확인 뒤 생성된 `visits.id`로 POS를 연다. 대조 대상은 C05~C07·M04~M06·M08, `customer-booking-flow`·`crm-booking-pages`·`CrmPosPages`, `reservations`·`waitlist_entries`·`seat_allocations`·`visits`, [V22](verification-scenarios.md)다. 실제 두 브라우저 계정 시현과 테이블/영업 정책 편집 UI는 미완료다.

2026-12-04 방문·CRM·가상 POS 인계 대조: 1번 CM15 고객 이용 이력과 B04 실제 방문 등록·B07 CRM·B35 주문/결제 입력 흐름을 C08·M04·M06~M09·M17의 기준으로 사용한다. 2번의 CRM 대시보드는 배치 참고안이다. 예약 입장 후 고객 이력·CRM 방문/고객/메모·서버 메뉴 가격 주문·분할 결제의 개인 귀속·결제 전 주문 수정/취소 API와 변경 이력은 구현·검증했다. 고객/매장 화면 연결은 [공통 계약](../architecture/crm-pos-handoff-contract-2026-12-04.md)과 [V21](verification-scenarios.md)의 후속이다.

2026-12-07 범위 결정: B35는 CRM 가상 POS의 방문·주문·결제 화면으로 유지한다. 실제 외부 POS 연동 화면·가져오기는 구현하지 않는다. CX03 알레르기/제외 재료와 개인 설정은 폐기하며 해당 항목을 와이어프레임에서 구현 대상으로 승격하지 않는다. 원본 화면과 ERD 자료는 비교용으로 보존한다.

구현 갱신: 매장 등록 API와 `stores`·`store_staff(owner)` 원자적 저장, 소속 재조회·접근 검사 후 CRM 진입을 연결했다. 신규 매장은 고객 화면에서 비공개이며 기존 공개 매장은 유지한다. CRM 대시보드의 실제 지표·목록은 후속 범위다.

1번의 가입 후 매장 모드→매장 등록/선택→운영 화면 흐름과 2번의 CRM 대시보드 배치를 현재 구현과 다시 대조했다. 현재 화면에는 매장 등록 입력과 CRM 대시보드가 있으나 등록 API가 없고, `stores`·`store_staff`를 생성하지 않는다. 새 소셜 가입자는 유효한 소속이 없어 CRM에 들어갈 수 없다. 기존 시드 매장 소속 계정만 접근 검사 후 진입 가능하다. 차이의 처리 순서와 화면·API·엔터티·검증 기준은 [A02·M01 등록→진입 사양](../architecture/store-onboarding-crm-contract.md)에 기록한다. 실제 대시보드 지표·목록 API 연결은 등록·진입 검증 뒤로 둔다.

## 고객 로그인·메인 UI 시안 — 2026-12-03

이번 작업에서 사용자가 대화로 공유한 고객 와이어프레임을 참고한다. 고객 메인은 480px 기준의 플랫·미니멀 모바일 레이아웃으로 구성하며 로고·로그인 아래 2단 네비게이션(홈, 검색, 예약·웨이팅, 이용기록, 이벤트·쿠폰)을 고정한다. 그 아래에는 위치 선택 후 Swiper 메인 배너를 배치하고, 하단 메뉴도 화면 아래에 고정한다. 로그인 화면에서는 이메일·비밀번호와 Google·Naver·Kakao 진입을 구분한다. 회원가입 화면에는 PASS·토스인증·공공인증서를 신규 계정의 본인확인 선택지로 둔다. 메인 슬라이드는 public/images의 교체용 SVG 시안 3개를 사용한다. 소셜 로그인과 본인확인은 서로 다른 흐름이며 실제 인증·본인확인 API 호출은 담당 백엔드 계약을 받은 뒤 연결한다.

화면 시안의 정적 매장·수치·혜택은 예시이며 실제 데이터로 취급하지 않는다. A01 서버 인증 API는 일부 구현되어 있으나 이 화면과 연동되지 않았다. C01 탐색 API·실제 매장 데이터도 연결되지 않았으므로 A01·C01의 전체 기능 완료나 검증 완료로 표시하지 않는다.

## 2026-12-08 AI screen reconciliation (C13, M16)

Latest supplied customer/merchant status screens: dedicated customer chat with centered title/back button and hidden bottom navigation; CRM floating chat with navy header and close button while dashboard and POS remain. Pending is a textual status, failed requests require manual retry, and completed turns are restored from server messages. Result cards without structured API data and WRITE completion cards remain 미구현. Suggested UI actions and confirmations are not execution. Earlier working wireframes are not treated as final approval.

2026-12-08 update: The earlier implementation-pending note is superseded for supported structured merchant READ cards and nine non-executable WRITE preview cards. Actual WRITE, approval persistence, and browser visual review remain pending.
2026-12-08 C02 카카오 검색 추가 대조: 1번 고객 검색→매장 상세 흐름은 유지하고 2번의 모바일 검색 카드 배치를 참고한다. 고객 홈·검색 화면을 `GET /customer/places/search`에 연결하고 `source=eatlog`는 기존 상세·예약으로, `source=kakao`는 장소 링크로 분기했다. 카카오 장소의 가상 상세·예약 및 이미지 카드는 아직 미구현이고 CRM 매장으로 취급하지 않는다. [계약](../architecture/kakao-place-search-2026-12-08.md)·[V48](verification-scenarios.md).

2026-12-08 C01 고객 메인 후속 결정: 2번 모바일 홈의 음식 분류·슬라이드 배치를 활용하되 지역을 고정 분류로 표시하지 않는다. 한식·중식·일식·양식·분식 75곳의 독립 가상 시드를 홈에 표시하고 카페 탭을 제거한다. 지역 선택은 1번의 검색 화면 흐름으로 유지한다. 이 목록은 C04 실제 매장 상세·예약과 연결하지 않는다. [카탈로그 계약](../architecture/customer-demo-catalog-2026-12-08.md)·[V49](verification-scenarios.md).

2026-12-08 C01 고객 배너 배치 보정: 사용자가 승인한 시안에 따라 지역·현재 위치 버튼과 고객 탐색 제목·설명을 기존 Swiper 배너 위로 이동한다. 기존 SVG 배너·검색창·카테고리·하단 내비게이션의 구조와 지역 검색 흐름은 유지한다. [V50](verification-scenarios.md).
