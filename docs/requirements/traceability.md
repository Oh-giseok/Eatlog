# 유즈케이스 추적표

[Notion 유즈케이스](https://app.notion.com/p/42ae13efd56881b3a8f0e5180ea23319)의 ID·이름을 보존하고 [논리 ERD 기능–엔터티 대응표](https://app.notion.com/p/42ae13efd56881c88157d4a728e86bcf)를 연결했습니다. 화면 칸은 [고객 화면](https://app.notion.com/p/42ae13efd568802b8615db080887f46e)과 [매장 화면](https://app.notion.com/p/42ae13efd56880c1bf07e10bb4a2c523)에 대한 **영역 수준 안내**입니다. API 모듈은 로컬 제안이며 실제 라우트가 아닙니다. 검증 시나리오는 [시나리오 목록](verification-scenarios.md)을 참조합니다.

A01~A02의 응답·데이터·권한 계약은 [공통 인증 계약](../architecture/auth-contract.md)에 기록했다. [인증 구현 현황](../architecture/auth-implementation.md)에 가상 인물 시드·물리 스키마·API와 검증 범위를 기록했다. 이 학원 프로젝트의 본인확인은 mock만 사용한다. C01~C08·M01~M09의 추가 물리 테이블과 실제 미연결 부분은 [고객·매장 DB 계약](../architecture/customer-store-db-contract.md)을 참고한다.

| ID | 유즈케이스 | 화면 영역 | API 모듈 제안 | 논리 ERD 주요 엔터티 | 구현 상태 |
| --- | --- | --- | --- | --- | --- |
| A01 | 회원가입·로그인 | 공통 계정·모드 | accounts | accounts, auth_identities, account_profiles, identity_verifications, auth_mock_people, account_person_keys, auth_sessions | 부분 구현: 서버 시드 가상 인물의 mock 확인·로컬 가입/로그인/세션·소셜 OAuth 경로. 로컬 PostgreSQL에서 중복·동시 가입 검증 통과; 외부 OAuth 왕복·프론트 연동 미완료 |
| A02 | 고객·매장 모드 전환 | 공통 계정·모드 | accounts | accounts, store_staff, stores | 부분 구현: 현재 계정·유효 매장 목록/접근 검사 API. 로컬 PostgreSQL 권한 검증 통과; 프론트 화면·실 운영 권한 통합 미완료 |
| A03 | 계정·알림 설정 | 공통 계정·모드 | accounts | account_profiles, notification_settings, notifications | 미구현 |
| C01 | 주변 음식점 탐색 | 고객 화면·마이페이지 | discovery | stores, operating_hours, operating_exceptions | 부분 구현: 물리 DB·모의 콜백 라우터. 앱 등록·실제 조회 미구현 |
| C02 | 음식점·메뉴 검색 | 고객 화면·마이페이지 | discovery | stores, food_categories, store_food_categories, menu_items, behavior_events | 부분 구현: 매장·메뉴 DB와 모의 콜백 라우터. 검색 SQL·앱 등록 미구현 |
| C03 | 맞춤 추천 확인 | 고객 화면·마이페이지 | discovery | behavior_events, food_preferences, visit_time_preferences, recommendation_runs, recommendation_items, visits, sales_order_items, item_customer_attributions, promotions | 미구현 |
| C04 | 음식점 상세 확인 | 고객 화면·마이페이지 | discovery | stores, store_images, menu_items, operating_hours, operating_exceptions, operating_policies | 부분 구현: 물리 DB·모의 콜백 라우터. 실조회 미구현 |
| C05 | 배치도에서 자리 선택·예약 | 고객 화면·마이페이지 | booking | reservations, seating_resources, floor_plan_versions, floor_plan_placements, seat_allocations, seating_blocks, service_requests | 부분 구현: 물리 DB·모의 콜백 라우터. 예약 트랜잭션 미구현 |
| C06 | 예약 내역 관리 | 고객 화면·마이페이지 | booking | reservations, reservation_events, notifications | 부분 구현: 예약·이벤트 DB와 모의 콜백 라우터. 알림·실조회 미구현 |
| C07 | 웨이팅 이용 | 고객 화면·마이페이지 | booking | waitlist_entries, waitlist_events, notifications, notification_deliveries | 부분 구현: 대기 DB와 모의 콜백 라우터. 알림·상태 전이 미구현 |
| C08 | 방문·이용 음식 이력 확인 | 고객 화면·마이페이지 | customer_crm | visits, visit_customers, sales_orders, sales_order_items, item_customer_attributions | 부분 구현: 물리 DB·모의 콜백 라우터. 본인 조회 SQL 미구현 |
| C09 | 이벤트·쿠폰 이용 | 고객 화면·마이페이지 | customer_crm | promotions, coupon_templates, issued_coupons, coupon_redemptions | 미구현 |
| C10 | 매장 멤버십 가입·연결 | 고객 화면·마이페이지 | customer_crm | store_customers, store_memberships, membership_events, membership_policies, identity_verifications, customer_account_links | 미구현 |
| C11 | 관심사·홍보 수신 설정 | 고객 화면·마이페이지 | customer_crm | food_preferences, visit_time_preferences, customer_consents, notification_settings | 미구현 |
| C12 | 불편 접수·처리 결과 확인 | 고객 화면·마이페이지 | support | complaints, complaint_messages, complaint_events, complaint_actions, complaint_attachments | 미구현 |
| C13 | 고객 AI 이용 | 고객 화면·마이페이지 | ai | ai_sessions, ai_messages, ai_runs, ai_tool_actions, ai_action_confirmations | 미구현 |
| M01 | 매장 정보·메뉴 관리 | 매장 화면·대시보드 | catalog | stores, store_images, menu_items, operating_hours, operating_exceptions | 부분 구현: 물리 DB만. 매장 API 미구현 |
| M02 | 테이블·좌석 배치도 구성 | 매장 화면·대시보드 | catalog | seating_resources, floor_plan_versions, floor_plan_placements | 부분 구현: 물리 DB만. 매장 API 미구현 |
| M03 | 예약·웨이팅 운영 기준 설정 | 매장 화면·대시보드 | catalog | operating_policies, seating_blocks | 부분 구현: 물리 DB만. 정책·매장 API 미구현 |
| M04 | 예약·좌석·방문 상태 관리 | 매장 화면·대시보드 | booking | reservations, reservation_events, seat_allocations, visits, visit_events | 부분 구현: 물리 DB만. 상태 전이·매장 API 미구현 |
| M05 | 웨이팅 운영 | 매장 화면·대시보드 | booking | waitlist_entries, waitlist_events, seat_allocations, visits, notifications, notification_deliveries | 부분 구현: 대기·방문 DB만. 알림·매장 API 미구현 |
| M06 | 방문·주문·결제 내역 기록 | 매장 화면·대시보드 | operations | visits, sales_orders, sales_order_items, payments, payment_adjustments | 부분 구현: 물리 DB만. 가상 POS API 미구현 |
| M07 | 매장 멤버십 운영 | 매장 화면·대시보드 | operations | membership_policies, store_memberships, membership_events, store_customers, points_ledger | 미구현 |
| M08 | 익명 방문 건 관리 | 매장 화면·대시보드 | operations | visits, sales_orders, sales_order_items, payments | 부분 구현: 익명 방문 물리 DB만. 매장 API 미구현 |
| M09 | 고객 이력·요청 사항 관리 | 매장 화면·대시보드 | operations | store_customers, visit_customers, visits, item_customer_attributions, service_requests, customer_notes | 부분 구현: 물리 DB만. 조회 권한·매장 API 미구현 |
| M10 | 이벤트·맞춤 홍보·쿠폰 운영 | 매장 화면·대시보드 | customer_crm | campaign_visit_attributions, customer_segments, segment_customers, promotions, promotion_menu_items, coupon_templates, issued_coupons, coupon_redemptions, campaigns, campaign_recipients, customer_consents, notifications, notification_deliveries | 미구현 |
| M11 | 불편 처리·결과 관리 | 매장 화면·대시보드 | customer_crm | complaints, complaint_events, complaint_messages, complaint_actions, complaint_attachments, store_staff | 미구현 |
| M12 | 다음 고객관리 행동 확인 | 매장 화면·대시보드 | customer_crm | customer_segments, segment_customers, customer_actions, visits, visit_customers | 미구현 |
| M13 | 운영·고객관리 결과 분석 | 매장 화면·대시보드 | analytics | report_metric_results, campaign_visit_attributions, visits, visit_customers, sales_orders, payments, payment_adjustments, campaign_recipients, coupon_redemptions, metric_definitions, report_runs | 미구현 |
| M14 | 노쇼 현황 분석 | 매장 화면·대시보드 | analytics | report_metric_results, reservations, reservation_events, operating_policies, metric_definitions, report_runs | 미구현 |
| M15 | 분석 결과 내보내기 | 매장 화면·대시보드 | analytics | report_metric_results, export_jobs, report_runs, media_assets, store_staff, audit_events | 미구현 |
| M16 | 매장 AI 이용 | 매장 화면·대시보드 | ai | ai_sessions, ai_messages, ai_runs, ai_tool_actions, ai_action_confirmations, customer_actions, campaigns, complaint_messages, export_jobs | 미구현 |
| M17 | POS 기록 연계·입력 | 매장 화면·대시보드 | pos | pos_integrations, import_batches, import_records, pos_record_links, sales_orders, payments, payment_adjustments | 부분 구현: 가상 POS 주문·결제 DB만. 실제 POS 수집은 범위 밖, 매장 입력 API 미구현 |
| CX01 | 관심 매장·즐겨찾기 | 검토 후보 | 검토 대기 | x_favorites | 채택 미정 |
| CX02 | 리뷰 | 검토 후보 | 검토 대기 | x_reviews, x_review_revisions | 채택 미정 |
| CX03 | 알레르기·제외 재료 설정 | 검토 후보 | 검토 대기 | x_dietary_items, x_user_dietary_preferences | 채택 미정 |

총 33개 기획 유즈케이스와 3개 검토 후보입니다. `미구현`에는 화면 틀·폴더 생성이 포함되지 않습니다. 기능 착수 시 화면 경로, API 경로, 물리 테이블, 테스트 링크를 행 단위로 추가합니다.

A01·A02 → C08·M06·M09의 화면·API·데이터·검증 연결은 [방문·CRM 조회 권한 검토안](../architecture/visit-crm-access-contract.md)에 정리했습니다.
