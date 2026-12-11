# 0040 기준 AI 도구와 업무 경로 대조

로컬 FastAPI OpenAPI와 실제 모델 도구 정의에서 집계했다. 업무 경로, READ 도구, 승인 요청의 action은 서로 다른 단위다. 경로 수로 기능 연결률을 계산할 수 없다.

## 고객

READ 등록 28개, 기본 모델 목록에 노출되는 READ 25개. 승인 준비 스키마의 업무 action 9개.

| READ 도구 | 처리 위치 | 필요 권한 | 모델에 제공 |
|---|---|---|---|
| discover_public_stores | store_reads.discover_public_stores | authenticated_customer_chat | 예 |
| get_public_store_detail | store_reads.get_public_store_detail | authenticated_customer_chat | 예 |
| my_complaint_detail | extra_reads.own_complaint | authenticated_customer_chat | 예 |
| my_complaint_list | extra_reads.own_complaints | authenticated_customer_chat | 예 |
| my_complaints | tools.my_complaints | authenticated_customer_chat | 기존 별칭 |
| my_memberships | benefit_reads.memberships → customer_membership_benefits.my_memberships | 계정에 연결된 활성 멤버십 | 예 |
| my_coupons | benefit_reads.coupons → customer_membership_benefits.my_coupons | 계정 소유 쿠폰 | 예 |
| my_store_campaigns | benefit_reads.customer_campaigns → customer_membership_benefits.my_store_campaigns | 연결 매장·공개 행사 | 예 |
| my_notifications | extra_reads.own_notifications | authenticated_customer_chat | 예 |
| my_reservation | reservation_reads.my_reservation | authenticated_customer_chat | 예 |
| my_reservations | reservation_reads.my_reservations | authenticated_customer_chat | 예 |
| my_review_receipts | visit_reads.my_review_receipts | authenticated_customer_chat | 예 |
| my_reviewable_visits | visit_reads.reviewable_visits | authenticated_customer_chat | 예 |
| my_reviews | extra_reads.own_reviews | authenticated_customer_chat | 예 |
| my_visit | visit_reads.my_visit | authenticated_customer_chat | 예 |
| my_visits | visit_reads.my_visits | authenticated_customer_chat | 예 |
| my_waitlist | waitlist_reads.my_waitlist | authenticated_customer_chat | 예 |
| my_waitlist_entry | waitlist_reads.my_waitlist_entry | authenticated_customer_chat | 예 |
| public_booking_policy | extra_reads.public_booking_policy | authenticated_customer_chat | 예 |
| public_store_reviews | extra_reads.public_store_reviews | authenticated_customer_chat | 예 |
| public_waitlist_policy | extra_reads.customer_waitlist_terms | authenticated_customer_chat | 예 |
| reservation_available_times | extra_reads.available_times | authenticated_customer_chat | 예 |
| reservation_floor_plan | reservation_reads.reservation_floor_plan | authenticated_customer_chat | 예 |
| search_external_places | extra_reads.external_places | authenticated_customer_chat | 예 |
| search_public_menus_by_price | store_reads.search_public_menus_by_price | authenticated_customer_chat | 예 |
| search_public_stores | store_reads.search_public_stores | authenticated_customer_chat | 예 |
| search_stores | store_reads.search_public_stores | authenticated_customer_chat | 기존 별칭 |
| store_detail | store_reads.get_public_store_detail | authenticated_customer_chat | 기존 별칭 |

**승인 준비가 제공되는 action**

`cancel_reservation`, `cancel_waitlist`, `change_reservation`, `create_reservation`, `delete_review`, `edit_review`, `read_notification`, `submit_inquiry`, `submit_waitlist`

## 매장

READ 등록 62개, 기본 모델 목록에 노출되는 READ 62개. 승인 준비 스키마의 업무 action 35개.

| READ 도구 | 처리 위치 | 필요 권한 | 모델에 제공 |
|---|---|---|---|
| get_own_store_operations | store_reads.get_own_store_operations | stores.settings.read | 예 |
| store_active_waitlist | waitlist_reads.active_waitlist | reservations.manage | 예 |
| store_booking_comparison | report_reads.operations_comparison | reservations.manage, visits.read, reports.read | 예 |
| store_booking_name_candidates | extra_reads.booking_name_candidates | reservations.manage | 예 |
| store_booking_status_list | report_reads.booking_status_list | reservations.manage | 예 |
| store_campaigns | benefit_reads.merchant_campaigns → store_campaigns.list_campaigns | crm.customers.read | 예 |
| store_unread_reviews | benefit_reads.unread_reviews → store_feedback_notifications.unread_feedback | reviews.read | 예 |
| store_unread_complaints | benefit_reads.unread_complaints → store_feedback_notifications.unread_feedback | complaints.read | 예 |
| store_coupon_totals | benefit_reads.coupon_totals → store_memberships.list_store_coupons | crm.customers.read | 예 |
| store_membership_earn_rate | benefit_reads.earn_rate → store_memberships.get_membership_settings | stores.settings.manage | 예 |
| store_complaint | extra_reads.store_complaint | complaints.read | 예 |
| store_complaint_summary | tools.store_complaint_summary | complaints.read | 예 |
| store_complaints | extra_reads.store_complaints | complaints.read | 예 |
| store_current_policy | catalog_reads.store_current_policy | stores.settings.read | 예 |
| store_current_seats | seat_reads.store_current_seats | seating.manage | 예 |
| store_current_visitor_people | report_reads.current_visitor_people | visits.read, crm.customers.read, reservations.manage | 예 |
| store_current_visits | report_reads.current_visits | visits.read | 예 |
| store_current_waiting | report_reads.current_waiting | reservations.manage | 예 |
| store_customer | crm_reads.store_customer | crm.customers.read | 예 |
| store_customer_attributed_payments | crm_reads.store_customer_attributed_payments | crm.customers.read, pos.manage | 예 |
| store_customer_booking_analysis | customer_analysis.booking_analysis | crm.customers.read, reservations.manage | 예 |
| store_customer_name_candidates | extra_reads.customer_name_candidates | crm.customers.read | 예 |
| store_customer_overview | tools.store_customer_overview | crm.customers.read | 예 |
| store_customer_payment_menu_analysis | customer_analysis.payment_menu_analysis | crm.customers.read, pos.manage | 예 |
| store_customer_visit_analysis | customer_analysis.visit_analysis | crm.customers.read | 예 |
| store_customers | crm_reads.store_customers | crm.customers.read | 예 |
| store_daily_report | extra_reads.daily_report | reports.read | 예 |
| store_field_customer_candidates | extra_reads.field_customer_candidates | reservations.manage | 예 |
| store_floor_plan_versions | catalog_reads.floor_plan_versions | stores.settings.read | 예 |
| store_layout_overview | catalog_reads.store_layout_overview | stores.settings.read | 예 |
| store_menu_settings | catalog_reads.store_menu_settings | stores.settings.read | 예 |
| store_no_show_report | report_reads.no_show_report | reports.read | 예 |
| store_note_candidates | crm_reads.note_candidates | crm.notes.read | 예 |
| store_operations_report | report_reads.operations_report | reservations.manage, visits.read, reports.read | 예 |
| store_order_detail | extra_reads.order_detail | pos.manage | 예 |
| store_phone_booking_form | staff_customer_forms.phone_form_read | reservations.manage | 예 |
| store_policy_versions | catalog_reads.policy_versions | stores.settings.read | 예 |
| store_pos_hours | catalog_reads.pos_operating_hours | pos.manage | 예 |
| store_pos_menu | catalog_reads.store_pos_menu | pos.manage | 예 |
| store_pos_report | report_reads.pos_report | reports.read | 예 |
| store_publication_readiness | catalog_reads.publication_readiness | stores.settings.read | 예 |
| store_recall_candidates | waitlist_reads.recall_candidates | reservations.manage | 예 |
| store_recorded_payments | report_reads.recorded_payments | reports.read | 예 |
| store_refunds | report_reads.refund_records | reports.read, pos.manage | 예 |
| store_repeat_visits | report_reads.repeat_visits | crm.customers.read | 예 |
| store_reservation | reservation_reads.store_reservation | reservations.manage | 예 |
| store_reservation_journey | catalog_reads.reservation_journey | reservations.manage | 예 |
| store_reservation_tables | catalog_reads.reservation_tables | reservations.manage | 예 |
| store_reservations | reservation_reads.store_reservations | reservations.manage | 예 |
| store_review_report | extra_reads.review_report | reviews.read | 예 |
| store_reviews | extra_reads.store_reviews | reviews.read | 예 |
| store_sales_summary | tools.store_sales_summary | reports.read | 예 |
| store_selected_customer_membership | membership_reads.selected_customer_membership | crm.customers.read | 예 |
| store_today_operations | comparison_reads.store_today_operations | reservations.manage, visits.read | 예 |
| store_today_reservation_people | reservation_reads.today_reservation_people | reservations.manage | 예 |
| store_unsettled_orders | report_reads.unsettled_orders | pos.manage | 예 |
| store_visit | crm_reads.store_visit | visits.read, crm.customers.read | 예 |
| store_visit_comparison | comparison_reads.store_visit_comparison | reports.read | 예 |
| store_visit_orders | catalog_reads.visit_orders | visits.read | 예 |
| store_visits | crm_reads.store_visits | visits.read | 예 |
| store_waitlist | waitlist_reads.store_waitlist | reservations.manage | 예 |
| store_waitlist_entry | waitlist_reads.store_waitlist_entry | reservations.manage | 예 |

**승인 준비가 제공되는 action**

`add_store_message`, `admit_reservation`, `admit_waitlist`, `append_order_items`, `call_waitlist`, `cancel_order`, `create_menu_item`, `create_note`, `create_order`, `create_reply`, `create_table`, `create_walk_in_waitlist`, `delete_exception`, `delete_menu_item`, `delete_reply`, `depart_visit`, `edit_reply`, `edit_waitlist_entry`, `expire_reservation_grace`, `expire_waitlist_call`, `publish_policy`, `put_exception`, `replace_weekly_hours`, `resolve_complaint`, `seat_walk_in`, `staff_cancel_reservation`, `staff_cancel_waitlist`, `update_menu_item`, `update_note`, `update_order`, `update_settings`, `update_table`, `issue_campaign_coupons`, `set_campaign_app_visibility`, `update_membership_earn_rate`

## 업무 API 비교 기준

아래는 현재 등록된 고객·매장 경로다. AI는 해당 경로의 업무 서비스를 재사용하며 HTTP를 한 번 더 경유하지 않을 수 있다. 개별 업무와 기존 서비스·권한·화면의 대응은 [WRITE 연결표](stage07-write-connection-audit.md), 조회 결과별 보존 필드는 [보고서 도구 대조표](ai-report-tool-coverage.md)를 함께 참조한다. 과거 연결표의 완료율은 이번 실측치로 사용하지 않았다.

- `GET /customer/stores`
- `GET /customer/discovery/stores`
- `GET /customer/stores/{store_id}`
- `GET /customer/stores/{store_id}/waitlist-eligibility`
- `GET /customer/places/search`
- `GET,POST /customer/me/reservations`
- `GET /customer/stores/{store_id}/booking-policy`
- `GET /customer/stores/{store_id}/reservation-floor-plan`
- `GET /customer/stores/{store_id}/reservation-slots`
- `GET,PATCH /customer/me/reservations/{reservation_id}`
- `GET /customer/me/waitlist/{entry_id}`
- `GET,POST /customer/me/waitlist`
- `POST /customer/me/reservations/{reservation_id}/cancel`
- `POST /customer/me/waitlist/{entry_id}/cancel`
- `GET /customer/me/visits`
- `POST,GET /customer/me/complaints`
- `GET /customer/me/complaints/{complaint_id}`
- `GET /stores/{store_id}/complaints`
- `GET /stores/{store_id}/complaints/{complaint_id}`
- `POST /stores/{store_id}/complaints/{complaint_id}/messages`
- `POST /stores/{store_id}/complaints/{complaint_id}/resolve`
- `POST /customer/me/visits/{visit_id}/review`
- `GET /customer/me/reviews`
- `PUT,DELETE /customer/me/reviews/{review_id}`
- `GET /customer/stores/{store_id}/reviews`
- `GET /stores/{store_id}/reviews`
- `POST,PUT,DELETE /stores/{store_id}/reviews/{review_id}/reply`
- `POST /customer/me/visits/{visit_id}/review-images`
- `GET /stores/{store_id}/reservations/tables`
- `GET,POST /stores/{store_id}/reservations`
- `GET /stores/{store_id}/reservations/{reservation_id}/journey`
- `POST /stores/{store_id}/reservations/{reservation_id}/grace-expire`
- `POST /stores/{store_id}/reservations/{reservation_id}/admit`
- `POST /stores/{store_id}/reservations/{reservation_id}/cancel`
- `POST /stores/{store_id}/reservations/{reservation_id}/no-show`
- `POST,GET /stores/{store_id}/waitlist`
- `PATCH,GET /stores/{store_id}/waitlist/{entry_id}`
- `POST /stores/{store_id}/waitlist/{entry_id}/cancel`
- `GET /stores/{store_id}/waitlist/recovery`
- `POST /stores/{store_id}/waitlist/{entry_id}/call`
- `POST /stores/{store_id}/waitlist/{entry_id}/call-expire`
- `POST /stores/{store_id}/waitlist/{entry_id}/admit`
- `GET /stores/{store_id}/visits/tables`
- `POST /stores/{store_id}/visits/walk-in`
- `POST,GET /stores/{store_id}/visits/arrivals`
- `POST /stores/{store_id}/visits/arrivals/{arrival_id}/call`
- `POST /stores/{store_id}/visits/arrivals/{arrival_id}/call-expire`
- `POST /stores/{store_id}/visits/arrivals/{arrival_id}/admit`
- `POST /stores/{store_id}/visits/{visit_id}/cancel`
- `POST /stores/{store_id}/visits/{visit_id}/depart`
- `GET /stores/{store_id}/visits/{visit_id}`
- `POST /stores/{store_id}/visits/{visit_id}/members`
- `POST /stores/{store_id}/visits/{visit_id}/orders`
- `PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id}`
- `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items`
- `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel`
- `PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items/{order_item_id}`
- `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments`
- `POST /stores/{store_id}/visits/{visit_id}/checkout`
- `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds`
- `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items/{order_item_id}/refunds`
- `GET,PATCH /stores/{store_id}/memberships/settings`
- `GET /stores/{store_id}/memberships/coupons`
- `DELETE /stores/{store_id}/memberships/coupons/{coupon_id}`
- `GET,POST /stores/{store_id}/memberships`
- `GET,PATCH /stores/{store_id}/memberships/{member_id}`
- `POST /stores/{store_id}/memberships/lookup`
- `GET,POST /stores/{store_id}/campaigns`
- `POST /stores/{store_id}/campaigns/{campaign_id}/issue`
- `PATCH /stores/{store_id}/campaigns/{campaign_id}/app-visibility`
- `DELETE /stores/{store_id}/campaigns/{campaign_id}`
- `GET /customer/me/memberships`
- `GET /customer/me/coupons`
- `GET /customer/me/campaigns`
- `GET /customer/me/notifications`
- `PATCH /customer/me/notifications/{notification_id}/read`
- `GET /stores/{store_id}/reservations/{reservation_id}`
- `POST /stores`
- `GET,PATCH /stores/{store_id}/settings`
- `GET,PUT /stores/{store_id}/settings/hours`
- `PUT,DELETE /stores/{store_id}/settings/hours/exceptions/{service_date}`
- `GET /stores/{store_id}/pos/hours`
- `GET,POST /stores/{store_id}/settings/tables`
- `PATCH /stores/{store_id}/settings/tables/{table_id}`
- `GET /stores/{store_id}/settings/floor-plans`
- `POST /stores/{store_id}/settings/floor-plans/drafts`
- `PATCH /stores/{store_id}/settings/floor-plans/{plan_id}`
- `PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements`
- `POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish`
- `GET,POST /stores/{store_id}/settings/menu`
- `PATCH,DELETE /stores/{store_id}/settings/menu/{menu_item_id}`
- `GET /stores/{store_id}/pos/menu`
- `GET,POST /stores/{store_id}/settings/policies`
- `GET /stores/{store_id}/settings/publication-readiness`
- `POST /stores/{store_id}/settings/publication`
- `POST /stores/{store_id}/settings/menu-images`
- `POST /stores/{store_id}/settings/store-images`
- `PUT,DELETE /stores/{store_id}/settings/representative-image`
- `GET /stores/{store_id}/settings/store-images/{asset_id}/{variant}`
- `GET /customer/store-images/{asset_id}/{variant}`
- `GET /stores/{store_id}/settings/menu-images/{asset_id}/{variant}`
- `GET /stores/{store_id}/pos/menu-images/{asset_id}/{variant}`
- `GET /customer/menu-images/{asset_id}/{variant}`
- `GET /stores/{store_id}/crm/summary`
- `GET /stores/{store_id}/crm/daily-report`
- `GET /stores/{store_id}/crm/no-show-report`
- `GET /stores/{store_id}/crm/visits`
- `GET /stores/{store_id}/crm/visits/{visit_id}`
- `GET /stores/{store_id}/crm/customers`
- `GET /stores/{store_id}/crm/anonymous-visits`
- `GET /stores/{store_id}/crm/customers/{customer_id}`
- `GET,POST /stores/{store_id}/crm/customers/{customer_id}/notes`
- `PATCH,DELETE /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id}`
- `GET /stores/{store_id}/feedback/unread`
- `PATCH /stores/{store_id}/feedback/reviews/{review_id}/read`
- `PATCH /stores/{store_id}/feedback/complaints/{complaint_id}/read`
- `GET,POST /stores/{store_id}/crm/ai-conversations/folders`
- `PATCH,DELETE /stores/{store_id}/crm/ai-conversations/folders/{category_id}`
- `GET /stores/{store_id}/crm/ai-conversations/records`
- `PATCH /stores/{store_id}/crm/ai-conversations/records/{session_id}/title`
- `GET /stores/{store_id}/crm/ai-conversations/categories`
- `PUT,DELETE /stores/{store_id}/crm/ai-conversations/{session_id}/category`
- `GET /stores/{store_id}/crm/ai-conversations/records/{record_id}/artifacts`
- `GET /stores/{store_id}/crm/ai-conversations/artifacts`
- `GET /stores/{store_id}/crm/ai-conversations/records/{record_id}/artifacts/{report_id}/{fmt}`

## 확인된 예외

- 만료된 웨이팅을 다시 호출하는 action은 현재 업무 서비스 정책에 따라 신규 모델 요청에서 제외한다.
- 배치도 직접 편집, 전체 교체 등의 업무는 기존 관리 화면을 사용한다.
- 고객 리뷰 최초 작성과 전화 예약 등록은 일반 Function Calling 승인 준비 스키마 밖에 있다. 각각 전용 입력 폼에서 staff_customer_forms를 거쳐 같은 최종 승인 절차에 연결된다. 사진·영수증과 신청자 식별은 기존 입력/권한 검증을 거친다.
- 대표 메뉴 변경은 기존 메뉴 설정 승인에 포함된다. 승인 이후 다른 대표 메뉴가 지정되면 변경 전후 비교가 달라져 재확인이 필요하다.
- 도구 등록·테스트 통과는 실모델 선택·화면 이동·모든 직원 역할별 실행 확인과 구분한다. 신규 미연결 업무의 개별 실행 가능 여부와 실제 공급자 선택률은 별도로 검수해야 한다.

### 업무 연결 상태 해석

| 업무 범위 | 상태 | 서비스에서 확인한 경계 |
|---|---|---|
| 고객 본인 멤버십·적립 잔액·발급 쿠폰·공개 캠페인 | 정상 연결 | 고객 Registry → Dispatcher → 기존 고객 API 함수. 명시적으로 연결된 회원만 조회했다. 다른 계정은 빈 목록이며 내부 식별자와 연락처를 모델에 전달하지 않는다. |
| 매장 캠페인·쿠폰 집계·멤버십 적립률 | 정상 연결 | 기존 매장 서비스 권한을 적용한다. 발급량·사용량·당일 사용량은 각각 별도 수치다. 캠페인 서비스가 100행을 초과해 잘랐다면 전체 발급량을 추정하지 않는다. |
| 대표 메뉴 설정 | 정상 연결 | 기존 메뉴 설정 승인에서 다른 대표 메뉴가 해제되는 영향까지 표시한다. 격리 DB에서 승인 대기 중 대표 메뉴가 바뀌자 changed가 반환됐고 기존 대표 메뉴가 유지됐다. |
| 대화·카테고리 관리, 저장 파일 원본, 이미지 바이너리 | 화면/API 연결 | 관리 화면, 미리보기, 다운로드 경로에서 접근 권한을 확인한다. 원본 바이너리나 계정 정보를 모델 도구 인자로 전달하지 않는다. |
| 결제·환불·회원 등록과 정정 | 정책상 직접 실행 제외 | 기존 WRITE 연결표의 재무·개인정보 처리 정책을 유지한다. |
| 캠페인 대량 발급·앱 공개, 멤버십 적립 기준 변경 | 실모델·격리 DB 승인 실행 | 기존 캠페인 발급·공개 서비스와 멤버십 설정 서비스를 재사용한다. 승인 직전 활성 수신 회원·캠페인 변경 시각·기존 발급 또는 적립 기준을 다시 비교한다. 실제 쿠폰 1건, 앱 공개, 275bp 적용 및 적립률 변경 거절을 확인했다. |
| 역할별 피드백 미열람 현황 | 정상 연결 | 담당 직원의 리뷰·문의 미열람 건수를 서로 다른 권한으로 검사한다. 매장 전체의 운영 실적이 아니므로 보고서의 매장 성과로 집계하지 않는다. |
| 전체 역할·화면·자연어 조합 | 실제 검증 불가 | API별 코드 경로와 테스트 데이터에서 확인한 범위만 표에 기록했다. 운영 권한 분포와 실제 모델 선택 결과는 측정하지 않았다. |
