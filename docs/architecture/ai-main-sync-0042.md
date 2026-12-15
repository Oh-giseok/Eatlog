# 고객·매장 AI 기능 대조표 — 2026-12-14

기준은 76a3d44 → a3b4979 및 jisoo 미커밋 작업이다. 검증 중 확인한 추적 참조 e019b18의 예약 변경 화면, 추천 탭, 직원 관리 화면 변경은 미병합이다. 해당 차이에 새 Migration이나 업무 API는 없다.
앱 기능 단위는 FastAPI OpenAPI의 고객·매장 업무 HTTP 메서드와 경로 조합이다. 공통 인증, AI 인프라, health는 제외한다. 리뷰 이미지 전달은 고객 측에 한 번만 센다. 화면 수나 서비스 전체 유스케이스 수와 다르다.

연결은 대응하는 업무 경로가 코드상 존재하는 경우다. 모델이 실제 모든 표현에서 도구를 고른다는 뜻은 아니다.
부분은 제한된 집계·화면·폼만 제공하는 경우다. 제한은 결제·신원·관리 권한·파일·삭제 등 현재 직접 실행 대상으로 삼지 않은 경로다. 영구 금지 정책을 새로 정한 것은 아니다.
미연결은 별도 업무 어댑터나 입력 UI가 없는 경우다. 각 READ의 범위에는 원래 서비스의 기간·페이지·필드 제한이 적용된다.

기본 READ는 harness.definitions에서 화면 이동, 조건부 검색·의사결정·산출물 작업과 고객 별칭 search_stores, store_detail, my_complaints를 제외한다.
WRITE는 prepare_write_preview의 discriminator와 역할별 전용 폼을 합산한다. 이전 이력용 recall_waitlist는 제외한다.
직원 요청은 선택 매장, 소속 및 실행 시 권한을 재검사한다. 고객 기록은 본인으로 제한한다. 승인형 변경은 미리보기 → 명시적 승인 → 스냅샷 재검증 → 기존 업무 서비스 순으로 실행한다.

## 화면 및 데이터 차이

- M01/M16 직원 관리 → store_staff_summary와 revoke_staff_invitation. store_staff 및 store_staff_invitations를 사용한다. 인증 토큰, 계정, 직원 이름은 도구 결과에서 제외한다. 초대 발급과 수락은 전용 화면에 유지한다.
- M04·M06·M08·M16 POS 접수 목록 → store_pos_arrivals. pos_arrivals, reservations, waitlist_entries, visits의 기존 판정을 사용한다. 호출은 실제 방문과 구분한다.
- M16 CRM → 전화예약 그룹과 익명 방문. 명단은 CRM에만 표시하고 AI에는 최대 100개 표본의 합계를 전달한다.
- M16 POS → 요일·시간대별 sales_orders 및 sales_order_items 집계. 매장 현지 시각 기준으로 주문 수·수량·항목 금액·할인·단가 범위를 분리한다. 실결제·환불·고유 고객 수로 해석하지 않는다.
- 고객 알림 → my_notifications. notifications에서 본인의 최근 50건 중 예약 시작 이벤트를 필터링한다. 전체 미확인 수는 필터와 별개다.
- 매장 리뷰·문의 → 읽음 승인 카드. store_review_reads 및 store_complaint_reads는 로그인한 직원 단위로 기록한다.
- 기존 고객 예약 변경, 매장 직원 관리, CRM·POS 화면의 배치와 승인 정책은 유지한다. 별도 와이어프레임이나 신규 화면을 도입하지 않는다.

검증은 tests/test_ai_sync_operations.py, tests/test_ai_customer_decisions_db.py, tests/ai-store-results.test.mjs에서 수행한다. 모델 응답은 모의 데이터이며 DB 쓰기는 격리 테스트 전용이다.

## 실행 검증 범위

| 대상 | HTTP 작업 | 연결 | 부분 | 미연결 | 제한 | 기본 READ | 승인 및 폼 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 매장 | 127 | 68 | 15 | 18 | 26 | 67 | 39 |
| 고객 | 35 | 31 | 3 | 0 | 1 | 25 | 10 |

- 고객 호출 알림은 본인 알림 필터로 확인한다. 호출 상태 예약 취소는 앱 취소와 동일한 허용 상태를 사용한다. 예약 변경은 확정 상태에만 허용한다. 호출 중 배정 좌석은 예약 점유로 유지한다.
- 직원 초대 철회는 소유자만 미리보고 승인한다. 대상·시각·권한이 달라지면 실행하지 않는다. 미수락 초대 목록은 최근 100개 초대 내역에서 추출하므로 만료 시각을 확인해야 한다.
- 리뷰·문의 읽음은 현재 로그인 직원의 기록에만 반영한다. 호출·취소·권한 검증과 신규 승인 작업은 격리 DB 테스트로 검증한다.
- 명단, 토큰, 금융 처리와 사진은 기존 화면을 우선한다. POS 접수와 기존 웨이팅 호출·입장은 서로 다른 업무이므로 기존 호출로 대체하지 않는다.

## 업무 API 대조

| 대상 | HTTP 경로 | 기능 | 상태 | 도구 또는 제한 사유 |
|---|---|---|---|---|
| 고객 | GET /customer/stores | Search Stores | 연결 | search_public_stores |
| 고객 | GET /customer/discovery/stores | Discover Stores | 연결 | discover_public_stores |
| 고객 | GET /customer/stores/{store_id} | Get Store Detail | 연결 | get_public_store_detail |
| 고객 | GET /customer/stores/{store_id}/waitlist-eligibility | Get Waitlist Eligibility | 연결 | public_waitlist_policy |
| 고객 | GET /customer/places/search | Search Places | 연결 | search_external_places |
| 고객 | GET /customer/me/reservations | List Own Reservations | 연결 | my_reservations |
| 고객 | POST /customer/me/reservations | Create Reservation | 연결 | create_reservation |
| 고객 | GET /customer/stores/{store_id}/booking-policy | Get Booking Policy | 연결 | public_booking_policy |
| 고객 | GET /customer/stores/{store_id}/reservation-floor-plan | Get Reservation Floor Plan | 연결 | reservation_floor_plan |
| 고객 | GET /customer/stores/{store_id}/reservation-slots | List Reservation Slots | 연결 | reservation_available_times |
| 고객 | GET /customer/me/reservations/{reservation_id} | Get Own Reservation | 연결 | my_reservation |
| 고객 | PATCH /customer/me/reservations/{reservation_id} | Change Reservation | 연결 | change_reservation |
| 고객 | GET /customer/me/waitlist/{entry_id} | Get Own Waitlist Status | 연결 | my_waitlist_entry |
| 고객 | GET /customer/me/waitlist | List Own Waitlist | 연결 | my_waitlist |
| 고객 | POST /customer/me/waitlist | Join Waitlist | 연결 | submit_waitlist |
| 고객 | POST /customer/me/reservations/{reservation_id}/cancel | Cancel Reservation | 연결 | cancel_reservation |
| 고객 | POST /customer/me/waitlist/{entry_id}/cancel | Cancel Waitlist | 연결 | cancel_waitlist |
| 고객 | GET /customer/me/visits | List Own Visits | 연결 | my_visits,my_visit |
| 고객 | POST /customer/me/complaints | Create Complaint | 연결 | submit_inquiry |
| 고객 | GET /customer/me/complaints | List My Complaints | 연결 | my_complaint_list |
| 고객 | GET /customer/me/complaints/{complaint_id} | Get My Complaint | 연결 | my_complaint_detail |
| 매장 | GET /stores/{store_id}/complaints | List Store Complaints | 연결 | store_complaints |
| 매장 | GET /stores/{store_id}/complaints/{complaint_id} | Get Store Complaint | 연결 | store_complaint |
| 매장 | POST /stores/{store_id}/complaints/{complaint_id}/messages | Add Store Message | 연결 | add_store_message |
| 매장 | POST /stores/{store_id}/complaints/{complaint_id}/resolve | Resolve Complaint | 연결 | resolve_complaint |
| 고객 | POST /customer/me/visits/{visit_id}/review | Create Review | 연결 | create_review |
| 고객 | GET /customer/me/reviews | My Reviews | 연결 | my_reviews |
| 고객 | PUT /customer/me/reviews/{review_id} | Edit Review | 연결 | edit_review |
| 고객 | DELETE /customer/me/reviews/{review_id} | Delete Review | 연결 | delete_review |
| 고객 | GET /customer/stores/{store_id}/reviews | Public Reviews | 연결 | public_store_reviews |
| 매장 | GET /stores/{store_id}/reviews | Store Reviews | 연결 | store_reviews |
| 매장 | POST /stores/{store_id}/reviews/{review_id}/reply | Create Reply | 연결 | create_reply |
| 매장 | PUT /stores/{store_id}/reviews/{review_id}/reply | Edit Reply | 연결 | edit_reply |
| 매장 | DELETE /stores/{store_id}/reviews/{review_id}/reply | Delete Reply | 연결 | delete_reply |
| 고객 | POST /customer/me/visits/{visit_id}/review-images | Upload Review Image | 부분 | create_review |
| 고객 | GET /review-images/{asset_id}/{variant} | Read Review Image | 제한 | 이미지_접근 |
| 매장 | GET /stores/{store_id}/reservations/tables | List Store Booking Tables | 연결 | store_reservation_tables |
| 매장 | GET /stores/{store_id}/reservations | List Store Reservations | 연결 | store_reservations |
| 매장 | POST /stores/{store_id}/reservations | Create Phone Reservation | 연결 | create_phone_reservation |
| 매장 | GET /stores/{store_id}/reservations/{reservation_id}/journey | Reservation Journey | 연결 | store_reservation_journey |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/grace-expire | Expire Reservation Grace | 연결 | expire_reservation_grace |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/admit | Admit Reservation | 연결 | admit_reservation |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/cancel | Cancel Store Reservation | 연결 | staff_cancel_reservation |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/no-show | Confirm Reservation No Show | 제한 | 직원_미방문_사유_확인 |
| 매장 | POST /stores/{store_id}/waitlist | Create Walk In Waitlist | 연결 | create_walk_in_waitlist |
| 매장 | GET /stores/{store_id}/waitlist | List Store Waitlist | 연결 | store_waitlist |
| 매장 | PATCH /stores/{store_id}/waitlist/{entry_id} | Edit Waitlist Entry | 연결 | edit_waitlist_entry |
| 매장 | GET /stores/{store_id}/waitlist/{entry_id} | Get Waitlist Entry | 연결 | store_waitlist_entry |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/cancel | Cancel Waitlist Entry | 연결 | staff_cancel_waitlist |
| 매장 | GET /stores/{store_id}/waitlist/recovery | List Recovery | 부분 | store_recall_candidates |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/call | Call Waitlist Entry | 연결 | call_waitlist |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/call-expire | Expire Waitlist Call | 연결 | expire_waitlist_call |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/admit | Admit Waitlist Entry | 연결 | admit_waitlist |
| 매장 | GET /stores/{store_id}/visits/tables | List Pos Tables | 부분 | store_current_seats |
| 매장 | POST /stores/{store_id}/visits/walk-in | Seat Walk In | 연결 | seat_walk_in |
| 매장 | POST /stores/{store_id}/visits/arrivals | Register Walk In Arrival | 미연결 | 현장접수 |
| 매장 | GET /stores/{store_id}/visits/arrivals | List Pos Arrivals | 연결 | store_pos_arrivals |
| 매장 | POST /stores/{store_id}/visits/arrivals/{arrival_id}/call | Call Pos Arrival | 미연결 | POS접수호출 |
| 매장 | POST /stores/{store_id}/visits/arrivals/{arrival_id}/call-expire | Expire Pos Arrival | 미연결 | POS접수만료 |
| 매장 | POST /stores/{store_id}/visits/arrivals/{arrival_id}/admit | Admit Pos Arrival | 미연결 | POS접수입장 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/cancel | Cancel Visit | 제한 | 방문취소 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/depart | Depart Visit | 연결 | depart_visit |
| 매장 | GET /stores/{store_id}/visits/{visit_id} | Get Visit Detail | 연결 | store_visit_orders |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/members | Attach Visit Member | 제한 | 회원본인확인 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders | Create Order | 연결 | create_order |
| 매장 | PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id} | Update Order | 연결 | update_order |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items | Append Order Items | 연결 | append_order_items |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel | Cancel Order | 연결 | cancel_order |
| 매장 | PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items/{order_item_id} | Change Unpaid Order Item | 부분 | update_order |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments | Record Payment | 제한 | 결제 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/checkout | Checkout Visit | 제한 | 정산 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds | Refund Payment | 제한 | 결제환불 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items/{order_item_id}/refunds | Refund Order Item | 제한 | 항목환불 |
| 매장 | GET /stores/{store_id}/memberships/settings | Get Membership Settings | 연결 | store_membership_earn_rate |
| 매장 | PATCH /stores/{store_id}/memberships/settings | Update Membership Settings | 연결 | update_membership_earn_rate |
| 매장 | GET /stores/{store_id}/memberships/coupons | List Store Coupons | 부분 | store_coupon_totals |
| 매장 | DELETE /stores/{store_id}/memberships/coupons/{coupon_id} | Delete Store Coupon | 제한 | 발급쿠폰회수 |
| 매장 | GET /stores/{store_id}/memberships | List Members | 부분 | store_selected_customer_membership |
| 매장 | POST /stores/{store_id}/memberships | Register Member | 제한 | 회원등록 |
| 매장 | GET /stores/{store_id}/memberships/{member_id} | Get Member | 부분 | store_selected_customer_membership |
| 매장 | PATCH /stores/{store_id}/memberships/{member_id} | Correct Member | 제한 | 회원수정 |
| 매장 | POST /stores/{store_id}/memberships/lookup | Find Member | 제한 | 회원식별 |
| 매장 | GET /stores/{store_id}/campaigns | List Campaigns | 연결 | store_campaigns |
| 매장 | POST /stores/{store_id}/campaigns | Create Campaign | 미연결 | 캠페인생성 |
| 매장 | POST /stores/{store_id}/campaigns/{campaign_id}/issue | Issue Campaign | 연결 | issue_campaign_coupons |
| 매장 | PATCH /stores/{store_id}/campaigns/{campaign_id}/app-visibility | Change App Visibility | 연결 | set_campaign_app_visibility |
| 매장 | DELETE /stores/{store_id}/campaigns/{campaign_id} | Delete Campaign | 제한 | 캠페인삭제 |
| 고객 | GET /customer/me/memberships | My Memberships | 연결 | my_memberships |
| 고객 | GET /customer/me/coupons | My Coupons | 연결 | my_coupons |
| 고객 | GET /customer/me/campaigns | My Store Campaigns | 연결 | my_store_campaigns |
| 고객 | GET /customer/me/notifications | List Notifications | 연결 | my_notifications |
| 고객 | PATCH /customer/me/notifications/{notification_id}/read | Mark Notification Read | 연결 | read_notification |
| 매장 | GET /stores/{store_id}/reservations/{reservation_id} | Get Reservation | 연결 | store_reservation |
| 매장 | POST /stores | Register Store | 제한 | 신규매장등록 |
| 매장 | GET /stores/{store_id}/staff | List Staff | 부분 | store_staff_summary |
| 매장 | POST /stores/{store_id}/staff/invitations | Create Invitation | 제한 | 초대토큰발급 |
| 매장 | POST /staff/invitations/preview | Preview Invitation | 제한 | 초대토큰확인 |
| 매장 | POST /staff/invitations/accept | Accept Invitation | 제한 | 본인초대수락 |
| 매장 | DELETE /stores/{store_id}/staff/invitations/{invitation_id} | Revoke Invitation | 연결 | revoke_staff_invitation |
| 매장 | PATCH /stores/{store_id}/staff/{staff_id} | Change Staff Access | 제한 | 직원권한위임 |
| 매장 | DELETE /stores/{store_id}/staff/{staff_id} | Deactivate Staff | 제한 | 직원비활성화 |
| 매장 | GET /stores/{store_id}/settings | Get Settings | 연결 | get_own_store_operations |
| 매장 | PATCH /stores/{store_id}/settings | Update Settings | 연결 | update_settings |
| 매장 | GET /stores/{store_id}/settings/hours | Get Hours | 연결 | get_own_store_operations |
| 매장 | PUT /stores/{store_id}/settings/hours | Replace Weekly Hours | 연결 | replace_weekly_hours |
| 매장 | PUT /stores/{store_id}/settings/hours/exceptions/{service_date} | Put Exception | 연결 | put_exception |
| 매장 | DELETE /stores/{store_id}/settings/hours/exceptions/{service_date} | Delete Exception | 연결 | delete_exception |
| 매장 | GET /stores/{store_id}/pos/hours | Get Pos Hours | 연결 | store_pos_hours |
| 매장 | GET /stores/{store_id}/settings/tables | List Tables | 연결 | store_layout_overview |
| 매장 | POST /stores/{store_id}/settings/tables | Create Table | 연결 | create_table |
| 매장 | PATCH /stores/{store_id}/settings/tables/{table_id} | Update Table | 연결 | update_table |
| 매장 | GET /stores/{store_id}/settings/floor-plans | List Plans | 연결 | store_floor_plan_versions |
| 매장 | POST /stores/{store_id}/settings/floor-plans/drafts | Create Draft | 미연결 | 배치도초안 |
| 매장 | PATCH /stores/{store_id}/settings/floor-plans/{plan_id} | Resize Draft | 미연결 | 배치도수정 |
| 매장 | PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements | Replace Placements | 미연결 | 좌석위치 |
| 매장 | POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish | Publish Plan | 제한 | 배치도공개 |
| 매장 | GET /stores/{store_id}/settings/menu | List Menu Settings | 연결 | store_menu_settings |
| 매장 | POST /stores/{store_id}/settings/menu | Create Menu Item | 연결 | create_menu_item |
| 매장 | PATCH /stores/{store_id}/settings/menu/{menu_item_id} | Update Menu Item | 연결 | update_menu_item |
| 매장 | DELETE /stores/{store_id}/settings/menu/{menu_item_id} | Delete Menu Item | 연결 | delete_menu_item |
| 매장 | GET /stores/{store_id}/pos/menu | List Pos Menu | 연결 | store_pos_menu |
| 매장 | GET /stores/{store_id}/settings/policies | Get Policies | 연결 | store_policy_versions |
| 매장 | POST /stores/{store_id}/settings/policies | Publish Policy | 연결 | publish_policy |
| 매장 | GET /stores/{store_id}/settings/publication-readiness | Get Publication Readiness | 연결 | store_publication_readiness |
| 매장 | POST /stores/{store_id}/settings/publication | Publish Store | 제한 | 매장공개 |
| 매장 | POST /stores/{store_id}/settings/menu-images | Upload Menu Image | 제한 | 메뉴이미지 |
| 매장 | POST /stores/{store_id}/settings/store-images | Upload Store Image | 제한 | 매장이미지 |
| 매장 | PUT /stores/{store_id}/settings/representative-image | Set Representative Image | 미연결 | 대표이미지설정 |
| 매장 | DELETE /stores/{store_id}/settings/representative-image | Delete Representative Image | 미연결 | 대표이미지해제 |
| 매장 | GET /stores/{store_id}/settings/store-images/{asset_id}/{variant} | Get Settings Store Image | 제한 | 사진원본 |
| 고객 | GET /customer/store-images/{asset_id}/{variant} | Get Public Store Image | 부분 | get_public_store_detail |
| 매장 | GET /stores/{store_id}/settings/menu-images/{asset_id}/{variant} | Get Settings Image | 제한 | 메뉴사진 |
| 매장 | GET /stores/{store_id}/pos/menu-images/{asset_id}/{variant} | Get Pos Image | 제한 | POS메뉴사진 |
| 고객 | GET /customer/menu-images/{asset_id}/{variant} | Get Public Image | 부분 | get_public_store_detail |
| 매장 | GET /stores/{store_id}/crm/summary | Get Store Summary | 부분 | store_sales_summary |
| 매장 | GET /stores/{store_id}/crm/daily-report | Get Daily Report | 연결 | store_daily_report |
| 매장 | GET /stores/{store_id}/crm/no-show-report | Get No Show Report | 연결 | store_no_show_report |
| 매장 | GET /stores/{store_id}/crm/visits | List Visits | 연결 | store_visits |
| 매장 | GET /stores/{store_id}/crm/visits/{visit_id} | Get Visit | 연결 | store_visit |
| 매장 | GET /stores/{store_id}/crm/customers | List Customers | 연결 | store_customers |
| 매장 | GET /stores/{store_id}/crm/anonymous-visits | List Anonymous Visits | 부분 | store_anonymous_visits |
| 매장 | GET /stores/{store_id}/crm/phone-reservation-customers | List Phone Reservation Customers | 부분 | store_phone_groups |
| 매장 | GET /stores/{store_id}/crm/customers/{customer_id} | Get Customer | 연결 | store_customer |
| 매장 | GET /stores/{store_id}/crm/customers/{customer_id}/notes | List Notes | 부분 | store_note_candidates |
| 매장 | POST /stores/{store_id}/crm/customers/{customer_id}/notes | Create Note | 연결 | create_note |
| 매장 | PATCH /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id} | Update Note | 연결 | update_note |
| 매장 | DELETE /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id} | Delete Note | 제한 | 메모삭제 |
| 매장 | GET /stores/{store_id}/feedback/unread | Unread Feedback | 연결 | store_unread_reviews,store_unread_complaints |
| 매장 | PATCH /stores/{store_id}/feedback/reviews/{review_id}/read | Read Review | 연결 | mark_review_read |
| 매장 | PATCH /stores/{store_id}/feedback/complaints/{complaint_id}/read | Read Complaint | 연결 | mark_complaint_read |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/folders | List Folders | 미연결 | 폴더조회 |
| 매장 | POST /stores/{store_id}/crm/ai-conversations/folders | Create Folder | 미연결 | 폴더생성 |
| 매장 | PATCH /stores/{store_id}/crm/ai-conversations/folders/{category_id} | Rename Folder | 미연결 | 폴더수정 |
| 매장 | DELETE /stores/{store_id}/crm/ai-conversations/folders/{category_id} | Delete Folder | 미연결 | 폴더삭제 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/records | List Records | 부분 | 대화기록화면 |
| 매장 | PATCH /stores/{store_id}/crm/ai-conversations/records/{session_id}/title | Rename Record | 미연결 | 제목수정 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/categories | List Categories | 미연결 | 카테고리조회 |
| 매장 | PUT /stores/{store_id}/crm/ai-conversations/{session_id}/category | Put Category | 미연결 | 분류지정 |
| 매장 | DELETE /stores/{store_id}/crm/ai-conversations/{session_id}/category | Remove Category | 미연결 | 분류해제 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/records/{record_id}/artifacts | List Artifacts | 부분 | 보고서조회 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/artifacts | Find Artifacts | 부분 | 보고서조회 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/records/{record_id}/artifacts/{report_id}/{fmt} | Get Artifact | 부분 | 산출물화면 |

## 고객 READ 25개

| 도구 | 실행 모듈 · 함수 | 권한 태그 |
|---|---|---|
| my_memberships | benefit_reads.memberships | authenticated_customer_chat |
| my_coupons | benefit_reads.coupons | authenticated_customer_chat |
| my_store_campaigns | benefit_reads.customer_campaigns | authenticated_customer_chat |
| search_public_stores | customer.store_reads.search_public_stores | authenticated_customer_chat |
| search_public_menus_by_price | customer.store_reads.search_public_menus_by_price | authenticated_customer_chat |
| discover_public_stores | customer.store_reads.discover_public_stores | authenticated_customer_chat |
| get_public_store_detail | customer.store_reads.get_public_store_detail | authenticated_customer_chat |
| my_reservations | customer.reservation_reads.my_reservations | authenticated_customer_chat |
| my_reservation | customer.reservation_reads.my_reservation | authenticated_customer_chat |
| my_waitlist | customer.waitlist_reads.my_waitlist | authenticated_customer_chat |
| my_waitlist_entry | customer.waitlist_reads.my_waitlist_entry | authenticated_customer_chat |
| reservation_floor_plan | customer.reservation_reads.reservation_floor_plan | authenticated_customer_chat |
| my_review_receipts | customer.visit_reads.my_review_receipts | authenticated_customer_chat |
| my_reviewable_visits | customer.visit_reads.reviewable_visits | authenticated_customer_chat |
| my_visits | customer.visit_reads.my_visits | authenticated_customer_chat |
| my_visit | customer.visit_reads.my_visit | authenticated_customer_chat |
| reservation_available_times | customer.extra_reads.available_times | authenticated_customer_chat |
| public_booking_policy | customer.extra_reads.public_booking_policy | authenticated_customer_chat |
| public_waitlist_policy | customer.extra_reads.customer_waitlist_terms | authenticated_customer_chat |
| my_notifications | customer.extra_reads.own_notifications | authenticated_customer_chat |
| my_reviews | customer.extra_reads.own_reviews | authenticated_customer_chat |
| public_store_reviews | customer.extra_reads.public_store_reviews | authenticated_customer_chat |
| my_complaint_list | customer.extra_reads.own_complaints | authenticated_customer_chat |
| my_complaint_detail | customer.extra_reads.own_complaint | authenticated_customer_chat |
| search_external_places | customer.extra_reads.external_places | authenticated_customer_chat |

## 고객 WRITE 10개

| 작업 | 승인 경로 |
|---|---|
| cancel_reservation | customer_decisions · customer |
| cancel_waitlist | customer_decisions · customer |
| change_reservation | customer_decisions · customer |
| create_reservation | customer_decisions · customer |
| create_review | staff_customer_forms |
| delete_review | customer_decisions · customer |
| edit_review | customer_decisions · customer |
| read_notification | customer_decisions · customer |
| submit_inquiry | customer_decisions · customer |
| submit_waitlist | customer_decisions · customer |

## 매장 READ 67개

| 도구 | 실행 모듈 · 함수 | 권한 태그 |
|---|---|---|
| store_pos_arrivals | merchant.operations_reads.arrivals | visits.read |
| store_staff_summary | merchant.operations_reads.staff_summary | staff.owner |
| store_phone_groups | merchant.operations_reads.phone_groups | crm.customers.read |
| store_anonymous_visits | merchant.operations_reads.anonymous_visits | crm.customers.read |
| store_pos_segments | merchant.operations_reads.pos_segments | reports.read |
| store_reservation_tables | merchant.catalog_reads.reservation_tables | reservations.manage |
| store_visit_orders | merchant.catalog_reads.visit_orders | visits.read |
| store_policy_versions | merchant.catalog_reads.policy_versions | stores.settings.read |
| store_floor_plan_versions | merchant.catalog_reads.floor_plan_versions | stores.settings.read |
| store_phone_booking_form | staff_customer_forms.phone_form_read | reservations.manage |
| store_publication_readiness | merchant.catalog_reads.publication_readiness | stores.settings.read |
| store_pos_hours | merchant.catalog_reads.pos_operating_hours | pos.manage |
| store_reservation_journey | merchant.catalog_reads.reservation_journey | reservations.manage |
| store_booking_comparison | merchant.report_reads.operations_comparison | reservations.manage, visits.read, reports.read |
| store_booking_status_list | merchant.report_reads.booking_status_list | reservations.manage |
| store_booking_name_candidates | merchant.extra_reads.booking_name_candidates | reservations.manage |
| store_field_customer_candidates | merchant.extra_reads.field_customer_candidates | reservations.manage |
| store_today_reservation_people | merchant.reservation_reads.today_reservation_people | reservations.manage |
| store_operations_report | merchant.report_reads.operations_report | reservations.manage, visits.read, reports.read |
| store_unsettled_orders | merchant.report_reads.unsettled_orders | pos.manage |
| store_pos_report | merchant.report_reads.pos_report | reports.read |
| store_recorded_payments | merchant.report_reads.recorded_payments | reports.read |
| store_refunds | merchant.report_reads.refund_records | reports.read, pos.manage |
| store_no_show_report | merchant.report_reads.no_show_report | reports.read |
| store_review_report | merchant.extra_reads.review_report | reviews.read |
| store_current_waiting | merchant.report_reads.current_waiting | reservations.manage |
| store_note_candidates | merchant.crm_reads.note_candidates | crm.notes.read |
| store_recall_candidates | merchant.waitlist_reads.recall_candidates | reservations.manage |
| store_active_waitlist | merchant.waitlist_reads.active_waitlist | reservations.manage |
| store_current_visitor_people | merchant.report_reads.current_visitor_people | visits.read, crm.customers.read, reservations.manage |
| store_current_visits | merchant.report_reads.current_visits | visits.read |
| store_repeat_visits | merchant.report_reads.repeat_visits | crm.customers.read |
| store_daily_report | merchant.extra_reads.daily_report | reports.read |
| store_order_detail | merchant.extra_reads.order_detail | pos.manage |
| store_customer_name_candidates | merchant.extra_reads.customer_name_candidates | crm.customers.read |
| store_customer_visit_analysis | merchant.customer_analysis.visit_analysis | crm.customers.read |
| store_customer_booking_analysis | merchant.customer_analysis.booking_analysis | crm.customers.read, reservations.manage |
| store_customer_payment_menu_analysis | merchant.customer_analysis.payment_menu_analysis | crm.customers.read, pos.manage |
| store_selected_customer_membership | merchant.membership_reads.selected_customer_membership | crm.customers.read |
| store_reviews | merchant.extra_reads.store_reviews | reviews.read |
| store_complaints | merchant.extra_reads.store_complaints | complaints.read |
| store_complaint | merchant.extra_reads.store_complaint | complaints.read |
| store_unread_reviews | benefit_reads.unread_reviews | reviews.read |
| store_unread_complaints | benefit_reads.unread_complaints | complaints.read |
| store_coupon_totals | benefit_reads.coupon_totals | crm.customers.read |
| store_membership_earn_rate | benefit_reads.earn_rate | stores.settings.manage |
| store_campaigns | benefit_reads.merchant_campaigns | crm.customers.read |
| store_menu_settings | merchant.catalog_reads.store_menu_settings | stores.settings.read |
| store_pos_menu | merchant.catalog_reads.store_pos_menu | pos.manage |
| store_current_policy | merchant.catalog_reads.store_current_policy | stores.settings.read |
| store_layout_overview | merchant.catalog_reads.store_layout_overview | stores.settings.read |
| store_current_seats | merchant.seat_reads.store_current_seats | seating.manage |
| store_today_operations | merchant.comparison_reads.store_today_operations | reservations.manage, visits.read |
| store_visit_comparison | merchant.comparison_reads.store_visit_comparison | reports.read |
| store_sales_summary | tools.store_sales_summary | reports.read |
| store_customer_overview | tools.store_customer_overview | crm.customers.read |
| store_complaint_summary | tools.store_complaint_summary | complaints.read |
| get_own_store_operations | merchant.store_reads.get_own_store_operations | stores.settings.read |
| store_reservations | merchant.reservation_reads.store_reservations | reservations.manage |
| store_waitlist | merchant.waitlist_reads.store_waitlist | reservations.manage |
| store_reservation | merchant.reservation_reads.store_reservation | reservations.manage |
| store_waitlist_entry | merchant.waitlist_reads.store_waitlist_entry | reservations.manage |
| store_visits | merchant.crm_reads.store_visits | visits.read |
| store_visit | merchant.crm_reads.store_visit | visits.read, crm.customers.read |
| store_customers | merchant.crm_reads.store_customers | crm.customers.read |
| store_customer | merchant.crm_reads.store_customer | crm.customers.read |
| store_customer_attributed_payments | merchant.crm_reads.store_customer_attributed_payments | crm.customers.read, pos.manage |

## 매장 WRITE 39개

| 작업 | 승인 경로 |
|---|---|
| add_store_message | merchant_records · complaints.manage |
| admit_reservation | customer_decisions · merchant |
| admit_waitlist | customer_decisions · merchant |
| append_order_items | merchant_records · pos.manage |
| call_waitlist | customer_decisions · merchant |
| cancel_order | merchant_records · pos.manage |
| create_menu_item | merchant_settings |
| create_note | merchant_records · crm.notes.write |
| create_order | merchant_records · pos.manage |
| create_phone_reservation | staff_customer_forms |
| create_reply | merchant_records · reviews.manage |
| create_table | merchant_settings |
| create_walk_in_waitlist | merchant_records · reservations.manage |
| delete_exception | merchant_settings |
| delete_menu_item | merchant_settings |
| delete_reply | merchant_records · reviews.manage |
| depart_visit | merchant_records · seating.manage |
| edit_reply | merchant_records · reviews.manage |
| edit_waitlist_entry | merchant_records · reservations.manage |
| expire_reservation_grace | merchant_records · reservations.manage |
| expire_waitlist_call | merchant_records · reservations.manage |
| issue_campaign_coupons | merchant_settings |
| mark_complaint_read | merchant_records · complaints.read |
| mark_review_read | merchant_records · reviews.read |
| publish_policy | merchant_settings |
| put_exception | merchant_settings |
| replace_weekly_hours | merchant_settings |
| resolve_complaint | merchant_records · complaints.manage |
| revoke_staff_invitation | merchant_records · staff.owner |
| seat_walk_in | merchant_records · seating.manage |
| set_campaign_app_visibility | merchant_settings |
| staff_cancel_reservation | customer_decisions · merchant |
| staff_cancel_waitlist | customer_decisions · merchant |
| update_membership_earn_rate | merchant_settings |
| update_menu_item | merchant_settings |
| update_note | merchant_records · crm.notes.write |
| update_order | merchant_records · pos.manage |
| update_settings | merchant_settings |
| update_table | merchant_settings |
