# 유즈케이스 추적표

**2026-12-04 CRM·POS 인계(구현 전 계약):** 1번 와이어프레임 CM15·B04·B07·B35 흐름의 C08·M04·M06~M09·M17을 [공통 계약](../architecture/crm-pos-handoff-contract-2026-12-04.md)에 연결한다. 예약 입장 `store_reservation_writes`·고객 이력 `customer_crm`·매장 방문/주문/결제 `store_visit_writes`와 `store_customers`·`visits`·`visit_customers`·`menu_items`·`sales_orders`·`payments`·`store_staff`를 [V21](verification-scenarios.md)에 함께 대조한다. 고객 귀속 결제의 물리 DB와 역할별 권한은 후속 설계이며 위 유즈케이스의 완료를 뜻하지 않는다.

**2026-12-04 A01~A02 변경:** Google·Naver·Kakao 가입·로그인만 목표로 하고 mock 동일인 확인은 유지한다. 세 제공자 시작·콜백·가입·연결 API와 공통 시작·첫 가입·기존 계정 연결 화면은 연결했으며 전환은 **부분 구현**이다. Kakao 신규 가입 1건을 개발 DB에서 확인했고 Google·Naver 실제 왕복과 기존 로컬 계정 3개의 연결은 남았다. [단계별 사양서](../architecture/social-only-auth-transition.md)에 따라 A01 화면, `auth`·`social` API, `accounts`·`auth_identities`·`account_person_keys`·`auth_sessions`·`store_staff`, [V01](verification-scenarios.md)을 함께 검증한다.

[Notion 유즈케이스](https://app.notion.com/p/42ae13efd56881b3a8f0e5180ea23319)의 ID·이름을 보존하고 [논리 ERD 기능–엔터티 대응표](https://app.notion.com/p/42ae13efd56881c88157d4a728e86bcf)를 연결했습니다. 화면 칸은 [고객 화면](https://app.notion.com/p/42ae13efd568802b8615db080887f46e)과 [매장 화면](https://app.notion.com/p/42ae13efd56880c1bf07e10bb4a2c523)에 대한 **영역 수준 안내**입니다. API 모듈 칸은 도메인 분류이며 실제 라우트·DB 연결 여부는 구현 상태와 계약 문서를 확인합니다. 검증 시나리오는 [시나리오 목록](verification-scenarios.md)을 참조합니다.

A01~A02의 응답·데이터·권한 계약은 [공통 인증 계약](../architecture/auth-contract.md)에 기록했다. [인증 구현 현황](../architecture/auth-implementation.md)에 가상 인물 시드·물리 스키마·API와 검증 범위를 기록했다. 이 학원 프로젝트의 본인확인은 mock만 사용한다. C05~C07·M04~M05의 호출 좌석·상태·화면·DB·검증은 [자리·시간·상태 계약](../architecture/seat-time-state-contract.md)에 연결한다.

| ID | 유즈케이스 | 화면 영역 | API 모듈 제안 | 논리 ERD 주요 엔터티 | 구현 상태 |
| --- | --- | --- | --- | --- | --- |
| A01 | 회원가입·로그인 | 공통 계정·모드 · 로그인/가입 UI 시안 | auth, social | accounts, auth_identities, account_profiles, identity_verifications, auth_mock_people, account_person_keys, auth_sessions | 부분 구현: 웹 시작 화면의 카카오·네이버·구글 버튼을 같은 너비의 세로형 브랜드 버튼과 한글 문구로 구성하고 각 `/auth/{provider}/start`에 연결. 소셜 첫 가입·명시적 연결·세션 API와 개발용 로컬 이전 경로를 제공. [V01](verification-scenarios.md)의 가짜 제공자 통합 테스트와 Kakao 신규 가입 1건을 확인. Google·Naver 실제 왕복과 Kakao 재로그인은 미검증 |
| A02 | 고객·매장 모드 전환 | 공통 계정·모드 → 매장 등록·선택 → CRM | auth, store_onboarding | accounts, stores, store_staff, store_registration_requests | 부분 구현: 신규 계정 매장 등록과 owner 소속 원자적 저장, `/auth/me` 재조회·접근 검사 후 CRM 진입 및 비공개 경계 검증. 직원 합류·공개 전환은 미구현. [사양](../architecture/store-onboarding-crm-contract.md), V20 |
| A03 | 계정·알림 설정 | 공통 계정·모드 | accounts | account_profiles, notification_settings, notifications | 미구현 |
| C01 | 주변 음식점 탐색 | 고객 메인 UI 시안 · 마이페이지 | discovery | stores, operating_hours, operating_exceptions | 미구현 |
| C02 | 음식점·메뉴 검색 | 고객 화면·마이페이지 | discovery | stores, food_categories, store_food_categories, menu_items, behavior_events | 미구현 |
| C03 | 맞춤 추천 확인 | 고객 화면·마이페이지 | discovery | behavior_events, food_preferences, visit_time_preferences, recommendation_runs, recommendation_items, visits, sales_order_items, item_customer_attributions, promotions | 미구현 |
| C04 | 음식점 상세 확인 | 고객 화면·마이페이지 | discovery | stores, store_images, menu_items, operating_hours, operating_exceptions, operating_policies | 미구현 |
| C05 | 배치도에서 자리 선택·예약 | 고객 화면·마이페이지 | booking | reservations, seating_resources, floor_plan_versions, floor_plan_placements, seat_allocations, seating_blocks, service_requests | 부분 구현: 고객 PostgreSQL 예약 쓰기·중복 배정 검사. 매장 입장·노쇼 연결 미구현 |
| C06 | 예약 내역 관리 | 고객 화면·마이페이지 | booking | reservations, reservation_events, notifications | 부분 구현: 고객 예약 조회·변경·취소. 알림·지각 재응대 미구현 |
| C07 | 웨이팅 이용 | 고객 화면·마이페이지 | booking, store_waitlist_calls | waitlist_entries, waitlist_events, visits, notifications, notification_deliveries, seat_allocations | 부분 구현: 고객 신청·조회·취소·명시적 재웨이팅과 매장 호출·만료·재호출·실제 입장 API. 알림·화면 연동 미구현. [호출·입장 API](../architecture/store-waitlist-call-api.md), [재웨이팅 계약](../architecture/rewait-walkin-pos-api.md) |
| C08 | 방문·이용 음식 이력 확인 | 고객 화면·마이페이지 | customer_crm | visits, visit_customers, sales_orders, sales_order_items, item_customer_attributions | 미구현 |
| C09 | 이벤트·쿠폰 이용 | 고객 화면·마이페이지 | customer_crm | promotions, coupon_templates, issued_coupons, coupon_redemptions | 미구현 |
| C10 | 매장 멤버십 가입·연결 | 고객 화면·마이페이지 | customer_crm | store_customers, store_memberships, membership_events, membership_policies, identity_verifications, customer_account_links | 미구현 |
| C11 | 관심사·홍보 수신 설정 | 고객 화면·마이페이지 | customer_crm | food_preferences, visit_time_preferences, customer_consents, notification_settings | 미구현 |
| C12 | 불편 접수·처리 결과 확인 | 고객 화면·마이페이지 | support | complaints, complaint_messages, complaint_events, complaint_actions, complaint_attachments | 미구현 |
| C13 | 고객 AI 이용 | 고객 화면·마이페이지 | ai | ai_sessions, ai_messages, ai_runs, ai_tool_actions, ai_action_confirmations | 미구현 |
| M01 | 매장 정보·메뉴 관리 | 매장 등록 화면·CRM 대시보드 | store_onboarding, catalog 제안 | stores, store_staff, store_registration_requests, store_images, menu_items, operating_hours, operating_exceptions | 부분 구현: 매장 등록 저장과 CRM 진입 완료. 메뉴·영업시간 관리 및 대시보드 실제 지표·목록은 미구현. [사양](../architecture/store-onboarding-crm-contract.md) |
| M02 | 테이블·좌석 배치도 구성 | 매장 화면·대시보드 | catalog | seating_resources, floor_plan_versions, floor_plan_placements | 미구현 |
| M03 | 예약·웨이팅 운영 기준 설정 | 매장 화면·대시보드 | catalog | operating_policies, seating_blocks | 미구현 |
| M04 | 예약·좌석·방문 상태 관리 | 매장 화면·대시보드 | booking, store_reservation_writes, store_waitlist_calls, store_visit_writes | reservations, reservation_events, seat_allocations, visits, visit_events | 부분 구현: 예약 유예·입장·수동 노쇼, 웨이팅 입장과 현장 착석·퇴장 API. 화면 연동 미구현. [예약 API](../architecture/store-reservation-arrival-api.md), [웨이팅 API](../architecture/store-waitlist-call-api.md), [현장 방문 계약](../architecture/rewait-walkin-pos-api.md) |
| M05 | 웨이팅 운영 | 매장 화면·대시보드 | booking, store_waitlist_calls | waitlist_entries, waitlist_events, seat_allocations, visits, notifications, notification_deliveries | 부분 구현: 호출·만료·앱 고객 재응대 조회·같은 건 재호출·실제 입장 API 및 DB 검증. 알림·화면 연동 미구현. [호출·입장 API 계약](../architecture/store-waitlist-call-api.md) |
| M06 | 방문·주문·결제 내역 기록 | 매장 화면·대시보드 | store_visit_writes | visits, sales_orders, sales_order_items, payments, payment_adjustments | 부분 구현: 현장 방문과 같은 ID의 가상 POS 주문·결제 저장·조회. 환불·화면 연동 미구현. [현장 방문·POS 계약](../architecture/rewait-walkin-pos-api.md) |
| M07 | 매장 멤버십 운영 | 매장 화면·대시보드 | operations | membership_policies, store_memberships, membership_events, store_customers, points_ledger | 미구현 |
| M08 | 익명 방문 건 관리 | 매장 화면·대시보드 | store_visit_writes | visits, sales_orders, sales_order_items, payments | 부분 구현: 익명 현장 착석·퇴장·가상 POS, 계정/매장 고객 자동 생성 없음. [현장 방문·POS 계약](../architecture/rewait-walkin-pos-api.md) |
| M09 | 고객 이력·요청 사항 관리 | 매장 화면·대시보드 | operations | store_customers, visit_customers, visits, item_customer_attributions, service_requests, customer_notes | 미구현 |
| M10 | 이벤트·맞춤 홍보·쿠폰 운영 | 매장 화면·대시보드 | customer_crm | campaign_visit_attributions, customer_segments, segment_customers, promotions, promotion_menu_items, coupon_templates, issued_coupons, coupon_redemptions, campaigns, campaign_recipients, customer_consents, notifications, notification_deliveries | 미구현 |
| M11 | 불편 처리·결과 관리 | 매장 화면·대시보드 | customer_crm | complaints, complaint_events, complaint_messages, complaint_actions, complaint_attachments, store_staff | 미구현 |
| M12 | 다음 고객관리 행동 확인 | 매장 화면·대시보드 | customer_crm | customer_segments, segment_customers, customer_actions, visits, visit_customers | 미구현 |
| M13 | 운영·고객관리 결과 분석 | 매장 화면·대시보드 | analytics | report_metric_results, campaign_visit_attributions, visits, visit_customers, sales_orders, payments, payment_adjustments, campaign_recipients, coupon_redemptions, metric_definitions, report_runs | 미구현 |
| M14 | 노쇼 현황 분석 | 매장 화면·대시보드 | analytics | report_metric_results, reservations, reservation_events, operating_policies, metric_definitions, report_runs | 미구현 |
| M15 | 분석 결과 내보내기 | 매장 화면·대시보드 | analytics | report_metric_results, export_jobs, report_runs, media_assets, store_staff, audit_events | 미구현 |
| M16 | 매장 AI 이용 | 매장 화면·대시보드 | ai | ai_sessions, ai_messages, ai_runs, ai_tool_actions, ai_action_confirmations, customer_actions, campaigns, complaint_messages, export_jobs | 미구현 |
| M17 | POS 기록 연계·입력 | 매장 화면·대시보드 | pos, store_visit_writes | pos_integrations, import_batches, import_records, pos_record_links, sales_orders, payments, payment_adjustments | 부분 구현: 가상 POS 주문·결제를 방문 ID와 저장하고 중복 키 검사. 외부 POS 연계·환불 미구현. [POS 계약](../architecture/rewait-walkin-pos-api.md) |
| CX01 | 관심 매장·즐겨찾기 | 검토 후보 | 검토 대기 | x_favorites | 채택 미정 |
| CX02 | 리뷰 | 검토 후보 | 검토 대기 | x_reviews, x_review_revisions | 채택 미정 |
| CX03 | 알레르기·제외 재료 설정 | 검토 후보 | 검토 대기 | x_dietary_items, x_user_dietary_preferences | 채택 미정 |

총 33개 기획 유즈케이스와 3개 검토 후보입니다. `미구현`에는 화면 틀·폴더 생성이 포함되지 않습니다. 기능 착수 시 화면 경로, API 경로, 물리 테이블, 테스트 링크를 행 단위로 추가합니다.


2026-12-03 고객 UI 시안: A01 로그인·가입 화면과 C01 고객 메인 화면을 apps/web/src/customer-pages.tsx에 구성한다. A01은 서버 인증 API가 일부 구현되어 있으나 프론트 화면·API 연동은 미완료이므로 기존 부분 구현 상태를 유지한다. C01은 예시 화면만 있으며 탐색 API와 실제 매장 데이터가 연결되지 않아 미구현으로 유지한다.

2026-12-03 A01~A02 연동: `apps/web/src/auth-client.ts`·`main.tsx`에서 인증 세션·매장 소속을 확인하고, `customer-pages.tsx` 가입·로그인 요청 및 `work-pages.tsx` 모드 진입·로그아웃을 연결했다. `npm.cmd run build`, 로컬 Vite 프록시 경유 인증 API, `tests/integration_auth.py` 5건을 검증했다. Chrome headless에서 비로그인 CRM 직접 진입 차단, 고객 로그인·새로고침·로그아웃, 매장 로그인·CRM 진입, mock 코드 입력 시 기가입 안내를 확인했다. C05~C07·M04~M05 화면의 예약·웨이팅 데이터는 여전히 시안이며 완료 화면이 DB 저장을 뜻하지 않는다.
