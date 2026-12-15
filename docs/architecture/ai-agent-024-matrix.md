# STAGE 02-4 업무 API 대조표

0042 업무 범위의 OpenAPI 메서드 단위다. 인증·AI 자체 API·헬스 체크는 제외했다. 연결은 업무 처리 경로 기준이며 개별 실모델 성공을 뜻하지 않는다. 입력은 경로·쿼리 이름과 본문 모델이다. 계정과 매장 범위는 서버가 확인한다. 권한은 대표 검사이며 업무 서비스의 상태·소유권 조건도 적용한다. 서비스 열은 FastAPI 진입 함수 위치다. 경제는 분석 코드에서 도구명 참조 여부, 보고는 구조화 지표 출처 등록 여부다. 검증은 재현 절차로서 조회는 동일 조건 API와 비교하고 승인은 격리 DB에서 거절·재승인·권한 회수·중복 실행을 검사한다. 화면은 이동 후 원래 업무 절차를 확인한다.

|구분|메서드 및 경로|업무|처리|상태|AI 도구 또는 제한|서비스|접근 조건|입력|승인과 UI|경제 / 보고|검증|
|---|---|---|---|---|---|---|---|---|---|---|---|
| 고객 | GET /customer/stores | Search Stores | READ | 연결 | search_public_stores | discovery/store_reads.py · search_stores | authenticated_customer_chat | q | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/discovery/stores | Discover Stores | READ | 연결 | discover_public_stores | discovery/store_discovery.py · discover_stores | authenticated_customer_chat | region, latitude, longitude, category, price_band | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/stores/{store_id} | Get Store Detail | READ | 연결 | get_public_store_detail | discovery/store_detail.py · get_store_detail | authenticated_customer_chat | store_id | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/stores/{store_id}/waitlist-eligibility | Get Waitlist Eligibility | READ | 연결 | public_waitlist_policy | booking/waitlist_eligibility.py · get_waitlist_eligibility | authenticated_customer_chat | store_id, party_size | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/places/search | Search Places | READ | 연결 | search_external_places | discovery/kakao_places.py · search_places | authenticated_customer_chat | q, page, size | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/reservations | List Own Reservations | READ | 연결 | my_reservations | booking/customer_reservations.py · list_own_reservations | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | POST /customer/me/reservations | Create Reservation | WRITE | 연결 | create_reservation | booking/customer_reservations.py · create_reservation | 공개 또는 본인 | ReservationRequest | 승인 카드 | – / – | 승인 전후 |
| 고객 | GET /customer/stores/{store_id}/booking-policy | Get Booking Policy | READ | 연결 | public_booking_policy | booking/customer_reservations.py · get_booking_policy | authenticated_customer_chat | store_id | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/stores/{store_id}/reservation-floor-plan | Get Reservation Floor Plan | READ | 연결 | reservation_floor_plan | booking/customer_reservations.py · get_reservation_floor_plan | authenticated_customer_chat | store_id, scheduled_start, party_size | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/stores/{store_id}/reservation-slots | List Reservation Slots | READ | 연결 | reservation_available_times | booking/reservation_slots.py · list_reservation_slots | authenticated_customer_chat | store_id, service_date, party_size | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/reservations/{reservation_id} | Get Own Reservation | READ | 연결 | my_reservation | booking/reservation_reads.py · get_own_reservation | authenticated_customer_chat | reservation_id | 조회 응답 | – / – | 조회 대조 |
| 고객 | PATCH /customer/me/reservations/{reservation_id} | Change Reservation | WRITE | 연결 | change_reservation | booking/customer_reservations.py · change_reservation | 공개 또는 본인 | reservation_id, TableSelection | 승인 카드 | – / – | 승인 전후 |
| 고객 | GET /customer/me/waitlist/{entry_id} | Get Own Waitlist Status | READ | 연결 | my_waitlist_entry | booking/customer_waitlist.py · get_own_waitlist_status | authenticated_customer_chat | entry_id | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/waitlist | List Own Waitlist | READ | 연결 | my_waitlist | booking/waitlist_reads.py · list_own_waitlist | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | POST /customer/me/waitlist | Join Waitlist | WRITE | 연결 | submit_waitlist | booking/customer_waitlist.py · join_waitlist | 공개 또는 본인 | WaitlistRequest | 승인 카드 | – / – | 승인 전후 |
| 고객 | POST /customer/me/reservations/{reservation_id}/cancel | Cancel Reservation | WRITE | 연결 | cancel_reservation | booking/customer_reservations.py · cancel_reservation | 공개 또는 본인 | reservation_id | 승인 카드 | – / – | 승인 전후 |
| 고객 | POST /customer/me/waitlist/{entry_id}/cancel | Cancel Waitlist | WRITE | 연결 | cancel_waitlist | booking/customer_waitlist.py · cancel_waitlist | 공개 또는 본인 | entry_id | 승인 카드 | – / – | 승인 전후 |
| 고객 | GET /customer/me/visits | List Own Visits | READ | 연결 | my_visits,my_visit | customer_crm/visit_history.py · list_own_visits | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | POST /customer/me/complaints | Create Complaint | WRITE | 연결 | submit_inquiry | complaints.py · create_complaint | 공개 또는 본인 | ComplaintRequest | 승인 카드 | – / – | 승인 전후 |
| 고객 | GET /customer/me/complaints | List My Complaints | READ | 연결 | my_complaint_list | complaints.py · list_my_complaints | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/complaints/{complaint_id} | Get My Complaint | READ | 연결 | my_complaint_detail | complaints.py · get_my_complaint | authenticated_customer_chat | complaint_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/complaints | List Store Complaints | READ | 연결 | store_complaints | complaints.py · list_store_complaints | complaints.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/complaints/{complaint_id} | Get Store Complaint | READ | 연결 | store_complaint | complaints.py · get_store_complaint | complaints.read | store_id, complaint_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/complaints/{complaint_id}/messages | Add Store Message | WRITE | 연결 | add_store_message | complaints.py · add_store_message | complaints.manage | store_id, complaint_id, MessageRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/complaints/{complaint_id}/resolve | Resolve Complaint | WRITE | 연결 | resolve_complaint | complaints.py · resolve_complaint | complaints.manage | store_id, complaint_id | 승인 카드 | – / – | 승인 전후 |
| 고객 | POST /customer/me/visits/{visit_id}/review | Create Review | WRITE | 연결 | create_review | reviews.py · create_review | 공개 또는 본인 | visit_id, ReviewWrite | 전용 폼 | – / – | 입력 후 확인 |
| 고객 | GET /customer/me/reviews | My Reviews | READ | 연결 | my_reviews | reviews.py · my_reviews | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | PUT /customer/me/reviews/{review_id} | Edit Review | WRITE | 연결 | edit_review | reviews.py · edit_review | 공개 또는 본인 | review_id, ReviewWrite | 승인 카드 | – / – | 승인 전후 |
| 고객 | DELETE /customer/me/reviews/{review_id} | Delete Review | WRITE | 연결 | delete_review | reviews.py · delete_review | 공개 또는 본인 | review_id, request_key | 승인 카드 | – / – | 승인 전후 |
| 고객 | GET /customer/stores/{store_id}/reviews | Public Reviews | READ | 연결 | public_store_reviews | reviews.py · public_reviews | authenticated_customer_chat | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/reviews | Store Reviews | READ | 연결 | store_reviews | reviews.py · store_reviews | reviews.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/reviews/{review_id}/reply | Create Reply | WRITE | 연결 | create_reply | review_replies.py · create_reply | reviews.manage | store_id, review_id, ReplyWrite | 승인 카드 | – / – | 승인 전후 |
| 매장 | PUT /stores/{store_id}/reviews/{review_id}/reply | Edit Reply | WRITE | 연결 | edit_reply | review_replies.py · edit_reply | reviews.manage | store_id, review_id, ReplyWrite | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/reviews/{review_id}/reply | Delete Reply | WRITE | 연결 | delete_reply | review_replies.py · delete_reply | reviews.manage | store_id, review_id, ReplyDelete | 승인 카드 | – / – | 승인 전후 |
| 고객 | POST /customer/me/visits/{visit_id}/review-images | Upload Review Image | WRITE | 부분 | create_review | review_media.py · upload_review_image | 공개 또는 본인 | visit_id | 전용 폼 | – / – | 입력 후 확인 |
| 고객 | GET /review-images/{asset_id}/{variant} | Read Review Image | READ | 제한 | 이미지_접근 | review_media.py · read_review_image | reviews.read | asset_id, variant | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/reservations/tables | List Store Booking Tables | READ | 연결 | store_reservation_tables | store_reservation_writes.py · list_store_booking_tables | reservations.manage | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/reservations | List Store Reservations | READ | 연결 | store_reservations | store_reservation_writes.py · list_store_reservations | reservations.manage | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/reservations | Create Phone Reservation | WRITE | 연결 | create_phone_reservation | store_reservation_writes.py · create_phone_reservation | 매장 역할 | store_id, PhoneReservationRequest | 전용 폼 | – / – | 입력 후 확인 |
| 매장 | GET /stores/{store_id}/reservations/{reservation_id}/journey | Reservation Journey | READ | 연결 | store_reservation_journey | store_reservation_writes.py · reservation_journey | reservations.manage | store_id, reservation_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/grace-expire | Expire Reservation Grace | WRITE | 연결 | expire_reservation_grace | store_reservation_writes.py · expire_reservation_grace | reservations.manage | store_id, reservation_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/admit | Admit Reservation | WRITE | 연결 | admit_reservation | store_reservation_writes.py · admit_reservation | 매장 역할 | store_id, reservation_id, AdmissionRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/cancel | Cancel Store Reservation | WRITE | 연결 | staff_cancel_reservation | store_reservation_writes.py · cancel_store_reservation | 매장 역할 | store_id, reservation_id, CancelReservationRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/reservations/{reservation_id}/no-show | Confirm Reservation No Show | WRITE | 제한 | 직원_미방문_사유_확인 | store_reservation_writes.py · confirm_reservation_no_show | 매장 역할 | store_id, reservation_id, NoShowRequest | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/waitlist | Create Walk In Waitlist | WRITE | 연결 | create_walk_in_waitlist | store_waitlist_calls.py · create_walk_in_waitlist | reservations.manage | store_id, WalkInWaitlistRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/waitlist | List Store Waitlist | READ | 연결 | store_waitlist | store_waitlist_calls.py · list_store_waitlist | reservations.manage | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PATCH /stores/{store_id}/waitlist/{entry_id} | Edit Waitlist Entry | WRITE | 연결 | edit_waitlist_entry | store_waitlist_calls.py · edit_waitlist_entry | reservations.manage | store_id, entry_id, WaitlistEditRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/waitlist/{entry_id} | Get Waitlist Entry | READ | 연결 | store_waitlist_entry | store_operations.py · get_waitlist_entry | reservations.manage | store_id, entry_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/cancel | Cancel Waitlist Entry | WRITE | 연결 | staff_cancel_waitlist | store_waitlist_calls.py · cancel_waitlist_entry | 매장 역할 | store_id, entry_id, StaffCancelRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/waitlist/recovery | List Recovery | READ | 부분 | store_recall_candidates | store_waitlist_calls.py · list_recovery | reservations.manage | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/call | Call Waitlist Entry | WRITE | 연결 | call_waitlist | store_waitlist_calls.py · call_waitlist_entry | 매장 역할 | store_id, entry_id, CallRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/call-expire | Expire Waitlist Call | WRITE | 연결 | expire_waitlist_call | store_waitlist_calls.py · expire_waitlist_call | reservations.manage | store_id, entry_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/waitlist/{entry_id}/admit | Admit Waitlist Entry | WRITE | 연결 | admit_waitlist | store_waitlist_calls.py · admit_waitlist_entry | 매장 역할 | store_id, entry_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/visits/tables | List Pos Tables | READ | 연결 | store_pos_tables | store_visit_writes.py · list_pos_tables | seating.manage | store_id | 조회 응답 | 참조 / 참조 | 조회 대조 |
| 매장 | POST /stores/{store_id}/visits/walk-in | Seat Walk In | WRITE | 연결 | seat_walk_in | store_visit_writes.py · seat_walk_in | seating.manage | store_id, WalkInRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/arrivals | Register Walk In Arrival | WRITE | 부분 | register_pos_arrival | store_visit_writes.py · register_walk_in_arrival | seating.manage | store_id, PosArrivalRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/visits/arrivals | List Pos Arrivals | READ | 연결 | store_pos_arrivals | store_visit_writes.py · list_pos_arrivals | visits.read | store_id, scope, business_date, limit, offset | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/visits/arrivals/{arrival_id}/call | Call Pos Arrival | WRITE | 부분 | call_pos_arrival | store_visit_writes.py · call_pos_arrival | seating.manage | store_id, arrival_id, PosArrivalCallRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/arrivals/{arrival_id}/call-expire | Expire Pos Arrival | WRITE | 부분 | expire_pos_arrival | store_visit_writes.py · expire_pos_arrival | seating.manage | store_id, arrival_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/arrivals/{arrival_id}/admit | Admit Pos Arrival | WRITE | 부분 | admit_pos_arrival | store_visit_writes.py · admit_pos_arrival | seating.manage | store_id, arrival_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/cancel | Cancel Visit | WRITE | 제한 | 방문취소 | store_visit_writes.py · cancel_visit | seating.manage | store_id, visit_id, VisitCancelRequest | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/depart | Depart Visit | WRITE | 연결 | depart_visit | store_visit_writes.py · depart_visit | seating.manage | store_id, visit_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/visits/{visit_id} | Get Visit Detail | READ | 연결 | store_visit_orders | store_visit_writes.py · get_visit_detail | visits.read | store_id, visit_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/members | Attach Visit Member | WRITE | 제한 | 회원본인확인 | store_visit_writes.py · attach_visit_member | pos.manage | store_id, visit_id, VisitMemberRequest | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders | Create Order | WRITE | 연결 | create_order | store_visit_writes.py · create_order | pos.manage | store_id, visit_id, OrderRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id} | Update Order | WRITE | 연결 | update_order | store_visit_writes.py · update_order | pos.manage | store_id, visit_id, order_id, OrderChangeRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items | Append Order Items | WRITE | 연결 | append_order_items | store_visit_writes.py · append_order_items | pos.manage | store_id, visit_id, order_id, OrderChangeRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel | Cancel Order | WRITE | 연결 | cancel_order | store_visit_writes.py · cancel_order | pos.manage | store_id, visit_id, order_id, OrderCancelRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items/{order_item_id} | Change Unpaid Order Item | WRITE | 연결 | change_unpaid_line | store_visit_writes.py · change_unpaid_order_item | pos.manage | store_id, visit_id, order_id, order_item_id, OrderLineChangeRequest | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments | Record Payment | WRITE | 제한 | 결제 | store_visit_writes.py · record_payment | pos.manage | store_id, visit_id, order_id, PaymentRequest | 전용 절차 | 참조 / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/checkout | Checkout Visit | WRITE | 제한 | 정산 | store_visit_writes.py · checkout_visit | pos.manage | store_id, visit_id, CheckoutRequest | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds | Refund Payment | WRITE | 제한 | 결제환불 | pos_refunds.py · refund_payment | pos.manage | store_id, visit_id, order_id, payment_id, RefundRequest | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items/{order_item_id}/refunds | Refund Order Item | WRITE | 제한 | 항목환불 | pos_refunds.py · refund_order_item | pos.manage | store_id, visit_id, order_id, order_item_id, ItemRefundRequest | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/memberships/settings | Get Membership Settings | READ | 연결 | store_membership_earn_rate | store_memberships.py · get_membership_settings | stores.settings.manage | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PATCH /stores/{store_id}/memberships/settings | Update Membership Settings | WRITE | 연결 | update_membership_earn_rate | store_memberships.py · update_membership_settings | stores.settings.manage | store_id, MembershipSettings | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/memberships/coupons | List Store Coupons | READ | 부분 | store_coupon_history | store_memberships.py · list_store_coupons | crm.customers.read | store_id | 조회 응답 | – / 참조 | 조회 대조 |
| 매장 | DELETE /stores/{store_id}/memberships/coupons/{coupon_id} | Delete Store Coupon | WRITE | 제한 | 발급쿠폰회수 | store_memberships.py · delete_store_coupon | crm.campaigns.write | store_id, coupon_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/memberships | List Members | READ | 부분 | store_selected_customer_membership | store_memberships.py · list_members | crm.customers.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/memberships | Register Member | WRITE | 제한 | 회원등록 | store_memberships.py · register_member | crm.memberships.write | store_id, MemberRegistration | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/memberships/{member_id} | Get Member | READ | 부분 | store_selected_customer_membership | store_memberships.py · get_member | crm.customers.read | store_id, member_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PATCH /stores/{store_id}/memberships/{member_id} | Correct Member | WRITE | 제한 | 회원수정 | store_memberships.py · correct_member | crm.memberships.write | store_id, member_id, MemberCorrection | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/memberships/lookup | Find Member | WRITE | 제한 | 회원식별 | store_memberships.py · find_member | crm.customers.read | store_id, MemberLookup | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/campaigns | List Campaigns | READ | 연결 | store_campaigns | store_campaigns.py · list_campaigns | crm.customers.read | store_id | 조회 응답 | – / 참조 | 조회 대조 |
| 매장 | POST /stores/{store_id}/campaigns | Create Campaign | WRITE | 연결 | create_campaign | store_campaigns.py · create_campaign | crm.campaigns.write | store_id, CampaignDraft | 승인 카드 | – / – | 승인 전후 |
| 매장 | POST /stores/{store_id}/campaigns/{campaign_id}/issue | Issue Campaign | WRITE | 연결 | issue_campaign_coupons | store_campaigns.py · issue_campaign | crm.campaigns.write | store_id, campaign_id, CampaignIssue | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/campaigns/{campaign_id}/app-visibility | Change App Visibility | WRITE | 연결 | set_campaign_app_visibility | store_campaigns.py · change_app_visibility | crm.campaigns.write | store_id, campaign_id, CampaignAppVisibility | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/campaigns/{campaign_id} | Delete Campaign | WRITE | 제한 | 캠페인삭제 | store_campaigns.py · delete_campaign | crm.campaigns.write | store_id, campaign_id | 전용 절차 | – / – | 직접 호출 차단 |
| 고객 | GET /customer/me/memberships | My Memberships | READ | 연결 | my_memberships | customer_membership_benefits.py · my_memberships | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/coupons | My Coupons | READ | 연결 | my_coupons | customer_membership_benefits.py · my_coupons | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/campaigns | My Store Campaigns | READ | 연결 | my_store_campaigns | customer_membership_benefits.py · my_store_campaigns | authenticated_customer_chat | – | 조회 응답 | – / – | 조회 대조 |
| 고객 | GET /customer/me/notifications | List Notifications | READ | 연결 | my_notifications | notifications.py · list_notifications | authenticated_customer_chat | limit | 조회 응답 | – / – | 조회 대조 |
| 고객 | PATCH /customer/me/notifications/{notification_id}/read | Mark Notification Read | WRITE | 연결 | read_notification | notifications.py · mark_notification_read | 공개 또는 본인 | notification_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/reservations/{reservation_id} | Get Reservation | READ | 연결 | store_reservation | store_operations.py · get_reservation | reservations.manage | store_id, reservation_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores | Register Store | WRITE | 제한 | 신규매장등록 | store_onboarding.py · register_store | 매장 역할 | StoreRegistration | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/staff | List Staff | READ | 부분 | store_staff_summary | store_staff.py · list_staff | staff.owner | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/staff/invitations | Create Invitation | WRITE | 제한 | 초대토큰발급 | store_staff.py · create_invitation | 매장 역할 | store_id, StaffAccess | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /staff/invitations/preview | Preview Invitation | WRITE | 제한 | 초대토큰확인 | store_staff.py · preview_invitation | 매장 역할 | InvitationToken | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /staff/invitations/accept | Accept Invitation | WRITE | 제한 | 본인초대수락 | store_staff.py · accept_invitation | 매장 역할 | InvitationToken | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | DELETE /stores/{store_id}/staff/invitations/{invitation_id} | Revoke Invitation | WRITE | 연결 | revoke_staff_invitation | store_staff.py · revoke_invitation | staff.owner | store_id, invitation_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/staff/{staff_id} | Change Staff Access | WRITE | 제한 | 직원권한위임 | store_staff.py · change_staff_access | 매장 역할 | store_id, staff_id, StaffAccess | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | DELETE /stores/{store_id}/staff/{staff_id} | Deactivate Staff | WRITE | 제한 | 직원비활성화 | store_staff.py · deactivate_staff | 매장 역할 | store_id, staff_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/settings | Get Settings | READ | 연결 | get_own_store_operations | store_settings.py · get_settings | stores.settings.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PATCH /stores/{store_id}/settings | Update Settings | WRITE | 연결 | update_settings | store_settings.py · update_settings | stores.settings.manage | store_id, BasicStoreUpdate | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/settings/hours | Get Hours | READ | 연결 | get_own_store_operations | store_hours.py · get_hours | stores.settings.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PUT /stores/{store_id}/settings/hours | Replace Weekly Hours | WRITE | 연결 | replace_weekly_hours | store_hours.py · replace_weekly_hours | stores.settings.manage | store_id, WeeklySchedule | 승인 카드 | – / – | 승인 전후 |
| 매장 | PUT /stores/{store_id}/settings/hours/exceptions/{service_date} | Put Exception | WRITE | 연결 | put_exception | store_hours.py · put_exception | stores.settings.manage | store_id, service_date, DateException | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/settings/hours/exceptions/{service_date} | Delete Exception | WRITE | 연결 | delete_exception | store_hours.py · delete_exception | stores.settings.manage | store_id, service_date | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/pos/hours | Get Pos Hours | READ | 연결 | store_pos_hours | store_hours.py · get_pos_hours | pos.manage | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/settings/tables | List Tables | READ | 연결 | store_layout_overview | store_layout.py · list_tables | stores.settings.read | store_id | 조회 응답 | – / 참조 | 조회 대조 |
| 매장 | POST /stores/{store_id}/settings/tables | Create Table | WRITE | 연결 | create_table | store_layout.py · create_table | stores.settings.manage | store_id, TableCreate | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/settings/tables/{table_id} | Update Table | WRITE | 연결 | update_table | store_layout.py · update_table | stores.settings.manage | store_id, table_id, TableUpdate | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/settings/floor-plans | List Plans | READ | 연결 | store_floor_plan_versions | store_layout.py · list_plans | stores.settings.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/settings/floor-plans/drafts | Create Draft | WRITE | 부분 | crm_settings 화면 | store_layout.py · create_draft | stores.settings.manage | store_id, PlanDraft | 화면 처리 | – / – | 설정 이동 |
| 매장 | PATCH /stores/{store_id}/settings/floor-plans/{plan_id} | Resize Draft | WRITE | 부분 | crm_settings 화면 | store_layout.py · resize_draft | stores.settings.manage | store_id, plan_id, PlanDraft | 화면 처리 | – / – | 설정 이동 |
| 매장 | PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements | Replace Placements | WRITE | 부분 | crm_settings 화면 | store_layout.py · replace_placements | stores.settings.manage | store_id, plan_id, PlacementSet | 화면 처리 | – / – | 설정 이동 |
| 매장 | POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish | Publish Plan | WRITE | 제한 | 배치도공개 | store_layout.py · publish_plan | stores.settings.manage | store_id, plan_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/settings/menu | List Menu Settings | READ | 연결 | store_menu_settings | store_menu.py · list_menu_settings | stores.settings.read | store_id | 조회 응답 | 참조 / 참조 | 조회 대조 |
| 매장 | POST /stores/{store_id}/settings/menu | Create Menu Item | WRITE | 연결 | create_menu_item | store_menu.py · create_menu_item | stores.settings.manage | store_id, MenuCreate | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/settings/menu/{menu_item_id} | Update Menu Item | WRITE | 연결 | update_menu_item | store_menu.py · update_menu_item | stores.settings.manage | store_id, menu_item_id, MenuUpdate | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/settings/menu/{menu_item_id} | Delete Menu Item | WRITE | 연결 | delete_menu_item | store_menu.py · delete_menu_item | stores.settings.manage | store_id, menu_item_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/pos/menu | List Pos Menu | READ | 연결 | store_pos_menu | store_menu.py · list_pos_menu | pos.manage | store_id | 조회 응답 | 참조 / 참조 | 조회 대조 |
| 매장 | GET /stores/{store_id}/settings/policies | Get Policies | READ | 연결 | store_policy_versions | store_policies.py · get_policies | stores.settings.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/settings/policies | Publish Policy | WRITE | 연결 | publish_policy | store_policies.py · publish_policy | stores.settings.manage | store_id, PublishPolicy | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/settings/publication-readiness | Get Publication Readiness | READ | 연결 | store_publication_readiness | store_publication_readiness.py · get_publication_readiness | stores.settings.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/settings/publication | Publish Store | WRITE | 제한 | 매장공개 | store_publication_readiness.py · publish_store | stores.settings.manage | store_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/settings/menu-images | Upload Menu Image | WRITE | 제한 | 메뉴이미지 | store_media.py · upload_menu_image | 매장 역할 | store_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | POST /stores/{store_id}/settings/store-images | Upload Store Image | WRITE | 제한 | 매장이미지 | store_media.py · upload_store_image | 매장 역할 | store_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | PUT /stores/{store_id}/settings/representative-image | Set Representative Image | WRITE | 부분 | crm_settings 화면 | store_media.py · set_representative_image | stores.settings.manage | store_id, RepresentativeImageUpdate | 화면 처리 | – / – | 설정 이동 |
| 매장 | DELETE /stores/{store_id}/settings/representative-image | Delete Representative Image | WRITE | 부분 | crm_settings 화면 | store_media.py · delete_representative_image | stores.settings.manage | store_id | 화면 처리 | – / – | 설정 이동 |
| 매장 | GET /stores/{store_id}/settings/store-images/{asset_id}/{variant} | Get Settings Store Image | READ | 제한 | 사진원본 | store_media.py · get_settings_store_image | stores.settings.read | store_id, asset_id, variant | 전용 절차 | – / – | 직접 호출 차단 |
| 고객 | GET /customer/store-images/{asset_id}/{variant} | Get Public Store Image | READ | 부분 | get_public_store_detail | store_media.py · get_public_store_image | authenticated_customer_chat | asset_id, variant | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/settings/menu-images/{asset_id}/{variant} | Get Settings Image | READ | 제한 | 메뉴사진 | store_media.py · get_settings_image | stores.settings.read | store_id, asset_id, variant | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/pos/menu-images/{asset_id}/{variant} | Get Pos Image | READ | 제한 | POS메뉴사진 | store_media.py · get_pos_image | pos.manage | store_id, asset_id, variant | 전용 절차 | – / – | 직접 호출 차단 |
| 고객 | GET /customer/menu-images/{asset_id}/{variant} | Get Public Image | READ | 부분 | get_public_store_detail | store_media.py · get_public_image | authenticated_customer_chat | asset_id, variant | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/summary | Get Store Summary | READ | 부분 | store_sales_summary | store_crm.py · get_store_summary | reports.read | store_id, start, end | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/daily-report | Get Daily Report | READ | 연결 | store_daily_report | store_crm.py · get_daily_report | reports.read | store_id, days | 조회 응답 | 참조 / 참조 | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/no-show-report | Get No Show Report | READ | 연결 | store_no_show_report | store_crm.py · get_no_show_report | reports.read | store_id, days | 조회 응답 | – / 참조 | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/visits | List Visits | READ | 연결 | store_visits | store_crm.py · list_visits | visits.read | store_id, limit | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/visits/{visit_id} | Get Visit | READ | 연결 | store_visit | store_crm.py · get_visit | visits.read · crm.customers.read | store_id, visit_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/customers | List Customers | READ | 연결 | store_customers | store_crm.py · list_customers | crm.customers.read | store_id, limit, identified_only | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/anonymous-visits | List Anonymous Visits | READ | 부분 | store_anonymous_visits | store_crm.py · list_anonymous_visits | crm.customers.read | store_id, limit | 조회 응답 | 참조 / 참조 | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/phone-reservation-customers | List Phone Reservation Customers | READ | 부분 | store_phone_groups | store_crm.py · list_phone_reservation_customers | crm.customers.read | store_id, limit | 조회 응답 | 참조 / 참조 | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/customers/{customer_id} | Get Customer | READ | 연결 | store_customer | store_crm.py · get_customer | crm.customers.read | store_id, customer_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/customers/{customer_id}/notes | List Notes | READ | 부분 | store_note_candidates | store_crm.py · list_notes | crm.notes.read | store_id, customer_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/crm/customers/{customer_id}/notes | Create Note | WRITE | 연결 | create_note | store_crm.py · create_note | crm.notes.write | store_id, customer_id, NoteBody | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id} | Update Note | WRITE | 연결 | update_note | store_crm.py · update_note | crm.notes.write | store_id, customer_id, note_id, NoteBody | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id} | Delete Note | WRITE | 제한 | 메모삭제 | store_crm.py · delete_note | crm.notes.write | store_id, customer_id, note_id | 전용 절차 | – / – | 직접 호출 차단 |
| 매장 | GET /stores/{store_id}/feedback/unread | Unread Feedback | READ | 연결 | store_unread_reviews,store_unread_complaints | store_feedback_notifications.py · unread_feedback | reviews.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PATCH /stores/{store_id}/feedback/reviews/{review_id}/read | Read Review | WRITE | 연결 | mark_review_read | store_feedback_notifications.py · read_review | reviews.read | store_id, review_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/feedback/complaints/{complaint_id}/read | Read Complaint | WRITE | 연결 | mark_complaint_read | store_feedback_notifications.py · read_complaint | complaints.read | store_id, complaint_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/folders | List Folders | READ | 연결 | store_conversation_index | store_ai_conversation_categories.py · list_folders | reports.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | POST /stores/{store_id}/crm/ai-conversations/folders | Create Folder | WRITE | 연결 | create_folder | store_ai_conversation_categories.py · create_folder | reports.read · 본인 기록/소유 범위 | store_id, FolderBody | 승인 카드 | – / – | 승인 전후 |
| 매장 | PATCH /stores/{store_id}/crm/ai-conversations/folders/{category_id} | Rename Folder | WRITE | 연결 | rename_folder | store_ai_conversation_categories.py · rename_folder | reports.read · 본인 기록/소유 범위 | store_id, category_id, FolderBody | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/crm/ai-conversations/folders/{category_id} | Delete Folder | WRITE | 부분 | delete_folder | store_ai_conversation_categories.py · delete_folder | reports.read · 본인 기록/소유 범위 | store_id, category_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/records | List Records | READ | 부분 | store_conversation_index | store_ai_conversation_categories.py · list_records | reports.read | store_id, selected_record | 조회 응답 | – / – | 조회 대조 |
| 매장 | PATCH /stores/{store_id}/crm/ai-conversations/records/{session_id}/title | Rename Record | WRITE | 연결 | rename_record | store_ai_conversation_categories.py · rename_record | reports.read · 본인 기록/소유 범위 | store_id, session_id, TitleBody | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/categories | List Categories | READ | 부분 | store_conversation_index | store_ai_conversation_categories.py · list_categories | reports.read | store_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | PUT /stores/{store_id}/crm/ai-conversations/{session_id}/category | Put Category | WRITE | 연결 | put_category | store_ai_conversation_categories.py · put_category | reports.read · 본인 기록/소유 범위 | store_id, session_id, CategoryBody | 승인 카드 | – / – | 승인 전후 |
| 매장 | DELETE /stores/{store_id}/crm/ai-conversations/{session_id}/category | Remove Category | WRITE | 연결 | remove_category | store_ai_conversation_categories.py · remove_category | reports.read · 본인 기록/소유 범위 | store_id, session_id | 승인 카드 | – / – | 승인 전후 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/records/{record_id}/artifacts | List Artifacts | READ | 부분 | 보고서조회 | store_ai_conversation_categories.py · list_artifacts | reports.read | store_id, record_id | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/artifacts | Find Artifacts | READ | 부분 | 보고서조회 | store_ai_conversation_categories.py · find_artifacts | reports.read | store_id, fmt, q, day, current, local_only | 조회 응답 | – / – | 조회 대조 |
| 매장 | GET /stores/{store_id}/crm/ai-conversations/records/{record_id}/artifacts/{report_id}/{fmt} | Get Artifact | READ | 부분 | 산출물화면 | store_ai_conversation_categories.py · get_artifact | reports.read | store_id, record_id, report_id, fmt, preview | 화면 처리 | – / – | 설정 이동 |

## merchant 기본 READ 및 승인 액션

- store_conversation_index · reports.read
- store_pos_tables · seating.manage
- store_pos_arrivals · visits.read
- store_staff_summary · staff.owner
- store_phone_groups · crm.customers.read
- store_anonymous_visits · crm.customers.read
- store_pos_segments · reports.read
- store_reservation_tables · reservations.manage
- store_visit_orders · visits.read
- store_policy_versions · stores.settings.read
- store_floor_plan_versions · stores.settings.read
- store_phone_booking_form · reservations.manage
- store_publication_readiness · stores.settings.read
- store_pos_hours · pos.manage
- store_reservation_journey · reservations.manage
- store_booking_comparison · reservations.manage, visits.read, reports.read
- store_booking_status_list · reservations.manage
- store_booking_name_candidates · reservations.manage
- store_field_customer_candidates · reservations.manage
- store_today_reservation_people · reservations.manage
- store_operations_report · reservations.manage, visits.read, reports.read
- store_unsettled_orders · pos.manage
- store_pos_report · reports.read
- store_recorded_payments · reports.read
- store_refunds · reports.read, pos.manage
- store_no_show_report · reports.read
- store_review_report · reviews.read
- store_current_waiting · reservations.manage
- store_note_candidates · crm.notes.read
- store_recall_candidates · reservations.manage
- store_active_waitlist · reservations.manage
- store_current_visitor_people · visits.read, crm.customers.read, reservations.manage
- store_current_visits · visits.read
- store_repeat_visits · crm.customers.read
- store_daily_report · reports.read
- store_order_detail · pos.manage
- store_customer_name_candidates · crm.customers.read
- store_customer_visit_analysis · crm.customers.read
- store_customer_booking_analysis · crm.customers.read, reservations.manage
- store_customer_payment_menu_analysis · crm.customers.read, pos.manage
- store_selected_customer_membership · crm.customers.read
- store_reviews · reviews.read
- store_complaints · complaints.read
- store_complaint · complaints.read
- store_unread_reviews · reviews.read
- store_unread_complaints · complaints.read
- store_coupon_history · crm.customers.read
- store_coupon_totals · crm.customers.read
- store_membership_earn_rate · stores.settings.manage
- store_campaigns · crm.customers.read
- store_menu_settings · stores.settings.read
- store_pos_menu · pos.manage
- store_current_policy · stores.settings.read
- store_layout_overview · stores.settings.read
- store_current_seats · seating.manage
- store_today_operations · reservations.manage, visits.read
- store_visit_comparison · reports.read
- store_sales_summary · reports.read
- store_customer_overview · crm.customers.read
- store_complaint_summary · complaints.read
- get_own_store_operations · stores.settings.read
- store_reservations · reservations.manage
- store_waitlist · reservations.manage
- store_reservation · reservations.manage
- store_waitlist_entry · reservations.manage
- store_visits · visits.read
- store_visit · visits.read, crm.customers.read
- store_customers · crm.customers.read
- store_customer · crm.customers.read
- store_customer_attributed_payments · crm.customers.read, pos.manage

승인 요청 구분값

- admit_reservation · PrepareReservationAdmission
- admit_waitlist · PrepareWaitlistAdmission
- call_waitlist · PrepareWaitlistCall
- staff_cancel_reservation · PrepareStaffReservationCancel
- staff_cancel_waitlist · PrepareStaffWaitlistCancel
- create_menu_item · AddMenu
- create_table · AddTable
- delete_exception · DeleteException
- delete_menu_item · DeleteMenu
- issue_campaign_coupons · IssueCampaign
- publish_policy · ChangePolicy
- put_exception · ExceptionDay
- replace_weekly_hours · Weekly
- set_campaign_app_visibility · Visibility
- update_membership_earn_rate · EarnRate
- update_menu_item · EditMenu
- update_settings · Basic
- update_table · EditTable
- add_store_message · InquiryMessage
- admit_pos_arrival · AdmitPosArrival
- append_order_items · ChangeOrder
- call_pos_arrival · CallPosArrival
- cancel_order · CancelOrder
- change_unpaid_line · ChangeUnpaidLine
- create_campaign · CreateCampaign
- create_folder · CreateFolder
- create_note · AddNote
- create_order · NewOrder
- create_reply · Reply
- create_walk_in_waitlist · RegisterWaiting
- delete_folder · DeleteFolder
- delete_reply · DeleteReply
- depart_visit · Depart
- edit_reply · Reply
- edit_waitlist_entry · EditWaiting
- expire_pos_arrival · ExpirePosArrival
- expire_reservation_grace · ExpireArrival
- expire_waitlist_call · ExpireCall
- mark_complaint_read · ReadFeedback
- mark_review_read · ReadFeedback
- put_category · PutCategory
- register_pos_arrival · RegisterPosArrival
- remove_category · RemoveCategory
- rename_folder · RenameFolder
- rename_record · RenameRecord
- resolve_complaint · Resolve
- revoke_staff_invitation · RevokeInvitation
- seat_walk_in · SeatWalkIn
- update_note · EditNote
- update_order · ChangeOrder

## customer 기본 READ 및 승인 액션

- my_memberships · authenticated_customer_chat
- my_coupons · authenticated_customer_chat
- my_store_campaigns · authenticated_customer_chat
- search_public_stores · authenticated_customer_chat
- search_public_menus_by_price · authenticated_customer_chat
- discover_public_stores · authenticated_customer_chat
- get_public_store_detail · authenticated_customer_chat
- my_reservations · authenticated_customer_chat
- my_reservation · authenticated_customer_chat
- my_waitlist · authenticated_customer_chat
- my_waitlist_entry · authenticated_customer_chat
- reservation_floor_plan · authenticated_customer_chat
- my_review_receipts · authenticated_customer_chat
- my_reviewable_visits · authenticated_customer_chat
- my_visits · authenticated_customer_chat
- my_visit · authenticated_customer_chat
- reservation_available_times · authenticated_customer_chat
- public_booking_policy · authenticated_customer_chat
- public_waitlist_policy · authenticated_customer_chat
- my_notifications · authenticated_customer_chat
- my_reviews · authenticated_customer_chat
- public_store_reviews · authenticated_customer_chat
- my_complaint_list · authenticated_customer_chat
- my_complaint_detail · authenticated_customer_chat
- search_external_places · authenticated_customer_chat

승인 요청 구분값

- cancel_reservation · PrepareReservationCancel
- cancel_waitlist · PrepareWaitlistCancel
- change_reservation · PrepareReservationChange
- create_reservation · PrepareReservationCreate
- submit_waitlist · PrepareWaitlistSubmit
- delete_review · DeleteReview
- edit_review · EditReview
- read_notification · ReadNotification
- submit_inquiry · SubmitInquiry
