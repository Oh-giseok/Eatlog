# STAGE 02-4 조건 수집과 복원 범위

C05·C06·M01·M16 및 [기존 업무 경로](ai-agent-024-matrix.md). 0042 기준. 아래 목록은 공개 도구 및 승인 스키마에서 재집계했다. 개별 실모델 질의 성공률과 구분한다. 참조 키와 서버에서 확인할 필드는 사용자에게 직접 입력을 요구하지 않는다. action은 실행 구분자다. 조건부 검증과 값의 유효성은 원래 Pydantic·업무 서비스가 최종 판단한다.

## 처리 순서

1. 로그인과 세션 권한 확인 후 직전 서버 응답의 내부 조건 상태만 읽는다. 화면과 재전송 응답에서는 내부 상태를 제거한다.
2. 현재 노출된 함수의 JSON Schema와 변경 요청 구분값에서 필수·선택 조건을 읽는다. 필수 누락과 Pydantic 검증 실패 항목을 모델에 전달한다. READ와 승인 준비의 원래 검증 및 업무 제약을 유지한다.
3. 같은 도구·액션과 참조 지문이 일치하고 모델이 동일 업무 계속을 명시한 경우에만 누락된 제한적 날짜·수량을 보충한다. 명시적으로 입력한 값이 우선이다. 원문·인명·연락처·식별자·승인 키는 공통 값 저장 대상에서 제외한다. 변경 후 조회를 재실행하며 기존 승인 재사용을 허용하지 않는다. 동일 종류의 독립 업무 구분은 모델의 문맥 판단에도 의존한다.
4. 예약은 명시한 값과 직전 같은 매장 예약 카드의 확인값을 구분한다. 조회용 임시 날짜와 인원은 확정 필드에 넣지 않는다. 시간이 불가능하면 선택지를 다시 연다. 예약 서비스가 요구하는 좌석은 고객이 직접 지정하고, 최종 확인은 기존 승인 절차를 따른다.
5. 전화예약과 리뷰는 민감한 입력·증빙을 기존 폼과 전용 검증에 남긴다. 직전 문장에서 명확히 표시된 입력에 한해 브라우저 폼 초깃값을 채운다. 애매한 이름이나 자유 서술은 확인이 필요하다.
6. 보고서·검색·경제 분석 계획과 화면 이동 같은 조건부 도구는 기본 156개 분모에 포함하지 않는다. 경영 상담의 DecisionPlan과 기존 검증 경로는 유지한다.

## 업무 계약상 남는 조건

- 고객용 예약은 매장·일시·인원이 있어도 table_id가 필요하다. 좌석을 자동 지정하지 않는다. 조건 변경은 최신 슬롯과 배치도에서 다시 확인한 뒤 새 승인을 만든다. 기존 확정 예약의 변경은 소유자 예약의 기존 배정과 변경 입력을 대조한다.
- 매장 전화예약은 연락처와 좌석을 전용 폼에서 확인한다. 단일 고객명으로 판별할 수 있으면 브라우저에서 미리 채우며 수정할 수 있다. 리뷰는 표시가 명확한 별점과 인용한 본문만 초깃값으로 사용한다. 증빙 파일은 직접 선택한다.
- issue_campaign_coupons는 정액 할인과 최소 결제액을 받는다. 비율 할인은 지원하지 않는다. 캠페인 기간 등록과 쿠폰 발급은 별도 승인이다. 기간만으로 발급 대상을 확정하지 않는다.
- 기본 조회 95개 가운데 사용자 입력이 가능한 67개는 매장 44개와 고객 23개다. 나머지 28개는 빈 입력 계약이며 로그인·매장·권한 검사는 유지한다. WRITE 61개는 매장 승인 50개와 폼 1개, 고객 승인 9개와 폼 1개다. 목록에 표시된 입력은 도구 계약이고 실제 업무에서 서버가 보충하는 값도 포함한다.
- 공통 값의 명시적 재사용은 같은 업무와 참조에 대한 날짜 및 일부 수량으로 제한된다. 제목·금액·자유문·업무 대상은 매번 사용자 문맥과 기존 검증을 활용한다. 모든 도구의 자연어가 동일하게 복원되는지 또는 각 전용 폼의 모든 입력이 자동으로 생략되는지는 검증하지 않았다.

## 검증 경계

tests/test_ai_slots.py는 스키마, 날짜·인원·시간 8조합, 임시값, 변경·복원, 참조 격리, 승인 값 재사용 금지, 모의 모델 연속 대화를 검사한다. tests/ai-schedule-browser.test.mjs는 모의 슬롯으로 실제 Chromium을 구동한다. 모든 액션별 자연어 대화와 실제 모델 자율 선택은 검증하지 않았다. 승인 전후 충돌·중복과 고객 소유권은 기존 격리 DB 테스트에 포함된다.

## 도구별 입력 조건

|영역|구분|업무|필수 필드|선택 필드|
|---|---|---|---|---|
| merchant | READ | store_conversation_index | – | offset |
| merchant | READ | store_pos_tables | – | – |
| merchant | READ | store_pos_arrivals | – | offset, scope, business_date |
| merchant | READ | store_staff_summary | – | – |
| merchant | READ | store_phone_groups | – | – |
| merchant | READ | store_anonymous_visits | – | – |
| merchant | READ | store_pos_segments | – | period_days, start_date, end_date, dimension, menu_name |
| merchant | READ | store_reservation_tables | – | – |
| merchant | READ | store_visit_orders | record_id | – |
| merchant | READ | store_policy_versions | – | – |
| merchant | READ | store_floor_plan_versions | – | – |
| merchant | READ | store_phone_booking_form | – | – |
| merchant | READ | store_publication_readiness | – | – |
| merchant | READ | store_pos_hours | – | – |
| merchant | READ | store_reservation_journey | record_id | – |
| merchant | READ | store_booking_comparison | – | period_days, start_date, end_date |
| merchant | READ | store_booking_status_list | kind | period_days, start_date, end_date, status, offset |
| merchant | READ | store_booking_name_candidates | name, kind | offset |
| merchant | READ | store_field_customer_candidates | name | offset |
| merchant | READ | store_today_reservation_people | – | scope, offset |
| merchant | READ | store_operations_report | – | period_days, start_date, end_date |
| merchant | READ | store_unsettled_orders | – | start_date, end_date |
| merchant | READ | store_pos_report | – | period_days, start_date, end_date |
| merchant | READ | store_recorded_payments | – | period_days, start_date, end_date |
| merchant | READ | store_refunds | – | period_days, start_date, end_date, offset |
| merchant | READ | store_no_show_report | – | period_days, start_date, end_date |
| merchant | READ | store_review_report | – | period_days, start_date, end_date |
| merchant | READ | store_current_waiting | – | – |
| merchant | READ | store_note_candidates | record_id | – |
| merchant | READ | store_recall_candidates | – | – |
| merchant | READ | store_active_waitlist | – | offset |
| merchant | READ | store_current_visitor_people | – | offset |
| merchant | READ | store_current_visits | – | offset |
| merchant | READ | store_repeat_visits | – | period_days, start_date, end_date |
| merchant | READ | store_daily_report | – | period_days |
| merchant | READ | store_order_detail | record_id | – |
| merchant | READ | store_customer_name_candidates | name | offset |
| merchant | READ | store_customer_visit_analysis | record_id | – |
| merchant | READ | store_customer_booking_analysis | record_id | – |
| merchant | READ | store_customer_payment_menu_analysis | record_id | – |
| merchant | READ | store_selected_customer_membership | record_id | – |
| merchant | READ | store_reviews | – | – |
| merchant | READ | store_complaints | – | – |
| merchant | READ | store_complaint | record_id | – |
| merchant | READ | store_unread_reviews | – | – |
| merchant | READ | store_unread_complaints | – | – |
| merchant | READ | store_coupon_history | – | offset |
| merchant | READ | store_coupon_totals | – | – |
| merchant | READ | store_membership_earn_rate | – | – |
| merchant | READ | store_campaigns | – | offset |
| merchant | READ | store_menu_settings | – | query, offset |
| merchant | READ | store_pos_menu | – | query, offset |
| merchant | READ | store_current_policy | – | – |
| merchant | READ | store_layout_overview | – | offset |
| merchant | READ | store_current_seats | – | offset |
| merchant | READ | store_today_operations | – | – |
| merchant | READ | store_visit_comparison | – | period_days |
| merchant | READ | store_sales_summary | – | period |
| merchant | READ | store_customer_overview | – | – |
| merchant | READ | store_complaint_summary | – | – |
| merchant | READ | get_own_store_operations | – | exception_days, exception_offset |
| merchant | READ | store_reservations | – | – |
| merchant | READ | store_waitlist | – | – |
| merchant | READ | store_reservation | record_id | – |
| merchant | READ | store_waitlist_entry | record_id | – |
| merchant | READ | store_visits | – | – |
| merchant | READ | store_visit | record_id | – |
| merchant | READ | store_customers | – | – |
| merchant | READ | store_customer | record_id | – |
| merchant | READ | store_customer_attributed_payments | record_id | – |
| merchant | 승인 | admit_reservation | request.reservation_id | – |
| merchant | 승인 | admit_waitlist | request.entry_id | – |
| merchant | 승인 | call_waitlist | request.entry_id, request.table_id | – |
| merchant | 승인 | staff_cancel_reservation | request.reservation_id, request.reason | – |
| merchant | 승인 | staff_cancel_waitlist | request.entry_id, request.reason | – |
| merchant | 승인 | create_menu_item | request.changes.name, request.changes.current_price | request.changes.description, request.changes.currency, request.changes.image_asset_id, request.changes.is_representative |
| merchant | 승인 | create_table | request.changes.label, request.changes.min_capacity, request.changes.max_capacity | – |
| merchant | 승인 | delete_exception | request.service_date | – |
| merchant | 승인 | delete_menu_item | request.menu_id | – |
| merchant | 승인 | issue_campaign_coupons | request.campaign_title, request.audience, request.coupon.name, request.coupon.discount_amount, request.coupon.minimum_payment_amount | – |
| merchant | 승인 | publish_policy | request.changes | request.changes.reservation_enabled, request.changes.waitlist_enabled, request.changes.slot_minutes, request.changes.occupancy_minutes, request.changes.no_show_grace_minutes, request.changes.waitlist_call_grace_minutes, request.effective_from |
| merchant | 승인 | put_exception | request.service_date, request.changes.is_closed | request.changes.starts_at, request.changes.ends_at, request.changes.note |
| merchant | 승인 | replace_weekly_hours | request.weekdays, request.period_kind, request.periods | – |
| merchant | 승인 | set_campaign_app_visibility | request.campaign_title, request.app_visible | – |
| merchant | 승인 | update_membership_earn_rate | request.changes.earn_rate_bps | – |
| merchant | 승인 | update_menu_item | request.menu_id, request.changes | request.changes.name, request.changes.description, request.changes.current_price, request.changes.currency, request.changes.is_active, request.changes.image_asset_id, request.changes.is_representative |
| merchant | 승인 | update_settings | request.changes | request.changes.name, request.changes.address, request.changes.timezone |
| merchant | 승인 | update_table | request.table_id, request.changes | request.changes.label, request.changes.min_capacity, request.changes.max_capacity, request.changes.is_active |
| merchant | 승인 | add_store_message | request.complaint_id, request.visibility, request.body | – |
| merchant | 승인 | admit_pos_arrival | request.arrival_id | – |
| merchant | 승인 | append_order_items | request.order_id, request.visit_id, request.items | – |
| merchant | 승인 | call_pos_arrival | request.arrival_id, request.table_id | – |
| merchant | 승인 | cancel_order | request.order_id, request.visit_id | – |
| merchant | 승인 | change_unpaid_line | request.visit_id, request.order_id, request.order_item_id, request.expected_revision, request.quantity | – |
| merchant | 승인 | create_campaign | request.title, request.starts_at, request.ends_at | request.description, 전용 폼의 선택 coupon (name, discount_amount, minimum_payment_amount) |
| merchant | 승인 | create_folder | request.name | – |
| merchant | 승인 | create_note | request.customer_id, request.body | – |
| merchant | 승인 | create_order | request.visit_id, request.items | – |
| merchant | 승인 | create_reply | request.review_id, request.body | – |
| merchant | 승인 | create_walk_in_waitlist | request.party_size | request.contact_name |
| merchant | 승인 | delete_folder | request.category_id | – |
| merchant | 승인 | delete_reply | request.review_id | – |
| merchant | 승인 | depart_visit | request.visit_id | – |
| merchant | 승인 | edit_reply | request.review_id, request.body | – |
| merchant | 승인 | edit_waitlist_entry | request.entry_id, request.changes | request.changes.party_size, request.changes.contact_name |
| merchant | 승인 | expire_pos_arrival | request.arrival_id | – |
| merchant | 승인 | expire_reservation_grace | request.reservation_id | – |
| merchant | 승인 | expire_waitlist_call | request.entry_id | – |
| merchant | 승인 | mark_complaint_read | request.record_id | – |
| merchant | 승인 | mark_review_read | request.record_id | – |
| merchant | 승인 | put_category | request.record_id, request.category_id | – |
| merchant | 승인 | register_pos_arrival | request.party_size | – |
| merchant | 승인 | remove_category | request.record_id | – |
| merchant | 승인 | rename_folder | request.category_id, request.name | – |
| merchant | 승인 | rename_record | request.record_id, request.title | – |
| merchant | 승인 | resolve_complaint | request.complaint_id | – |
| merchant | 승인 | revoke_staff_invitation | request.invitation_id | – |
| merchant | 승인 | seat_walk_in | request.table_id, request.party_size | – |
| merchant | 승인 | update_note | request.customer_id, request.note_id, request.body | – |
| merchant | 승인 | update_order | request.order_id, request.visit_id, request.items | – |
| merchant | 폼 | create_phone_reservation | store_id, contact_name, contact_phone, scheduled_start, table_id, party_size | – |
| customer | READ | my_memberships | – | offset |
| customer | READ | my_coupons | – | offset |
| customer | READ | my_store_campaigns | – | offset |
| customer | READ | search_public_stores | query | – |
| customer | READ | search_public_menus_by_price | max_price | store_id, region, category, inclusive, query |
| customer | READ | discover_public_stores | – | region, latitude, longitude, category, price_band |
| customer | READ | get_public_store_detail | store_id | – |
| customer | READ | my_reservations | – | day, date_basis, status |
| customer | READ | my_reservation | record_id | – |
| customer | READ | my_waitlist | – | day, status |
| customer | READ | my_waitlist_entry | record_id | – |
| customer | READ | reservation_floor_plan | store_id, scheduled_start, party_size | – |
| customer | READ | my_review_receipts | – | – |
| customer | READ | my_reviewable_visits | – | – |
| customer | READ | my_visits | – | day |
| customer | READ | my_visit | record_id | – |
| customer | READ | reservation_available_times | store_id, service_date, party_size | – |
| customer | READ | public_booking_policy | store_id | – |
| customer | READ | public_waitlist_policy | store_id | party_size, after_call |
| customer | READ | my_notifications | – | day, reservation_calls_only, unread_only |
| customer | READ | my_reviews | – | day |
| customer | READ | public_store_reviews | store_id | – |
| customer | READ | my_complaint_list | – | day, status |
| customer | READ | my_complaint_detail | record_id | – |
| customer | READ | search_external_places | query | – |
| customer | 승인 | cancel_reservation | request.reservation_id | – |
| customer | 승인 | cancel_waitlist | request.entry_id | – |
| customer | 승인 | change_reservation | request.reservation_id, request.selection | request.selection.table_id, request.selection.scheduled_start, request.selection.party_size |
| customer | 승인 | create_reservation | request.request.table_id, request.request.scheduled_start, request.request.party_size, request.request.store_id | – |
| customer | 승인 | submit_waitlist | request.request.store_id, request.request.party_size | request.request.origin_reservation_id |
| customer | 승인 | delete_review | request.review_id | – |
| customer | 승인 | edit_review | request.review_id | request.rating, request.body |
| customer | 승인 | read_notification | request.notification_id | – |
| customer | 승인 | submit_inquiry | request.store_id, request.subject, request.body | – |
| customer | 폼 | create_review | visit_id, rating, body, receipt_asset_id, photo_asset_ids | – |

### 02-4 추가 검수 · C05, M16
예약 조건과 승인 카드에서 선택된 현지 시각을 표시한다. 종료된 승인에서 좌석과 시각을 이어받지 않는다. 매장 캠페인 생성은 조건을 먼저 수집하고 별도 승인에서만 캠페인을 저장한다. 고객 발급과 앱 공개는 포함하지 않는다. 입력 종료일은 현지 다음 날 0시 미만으로 변환한다. 전화예약과 리뷰는 기존 전용 폼을 유지한다. 나머지 승인 스키마에서 노출 가능한 단순 필드가 누락되면 대화창에 입력하는 보조 카드를 사용한다. 식별자와 민감한 값은 표시하지 않는다. 참조 선택과 복합 변경은 기존 조회 및 대화 경로를 사용한다. 61개 계약 검사와 개별 실모델 성공은 구분한다.
월별 비교는 매장 현지 달력의 전월 전체와 당월 누적을 분리하고 순결제액 변화율은 양의 기준값과 같은 일수가 있을 때만 계산한다. 검증은 test_ai_workflow, test_ai_customer_decisions_db 및 ai-schedule-browser에서 진행한다.
