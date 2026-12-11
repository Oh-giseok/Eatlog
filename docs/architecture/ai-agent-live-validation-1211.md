# AI 실제 실행 검증 · 2026-12-11

기준은 jisoo의 cf689ab와 PostgreSQL Migration 0040이다. 서비스 모델은 gpt-6-luna다. 실제 결제 청구액과 운영 사용자 기록은 측정 대상에서 제외했다.

| 단계 | 상태 | 근거 |
|---|---|---|
| 01–13 | 부분 검증 | 앞선 구현·회귀에 실제 모델, 검색, 승인, 저장, 브라우저 경로를 추가했다. 전 역할·전 도구 조합의 실모델 실행은 확인하지 않았다. |
| 14·18 | 부분 검증 | 아래 개별 도구 기록과 기존 업무·권한 대조표를 함께 사용한다. 새 업무 3종은 모델이 승인 카드를 만들고 격리 DB 변경까지 완료했다. |
| 15 | 부분 검증 | 고객 검색·메뉴·좌석·예약·웨이팅·방문·혜택 및 매장 조회, 고객 예약 시간·좌석 선택·승인, 웨이팅 승인·거절과 매장 정책 승인·거절을 실제 모델로 확인했다. 일부 고객 이력은 빈 목록 사례다. |
| 16 | 부분 검증 | 검색, 내부 조회와 조합, 출처 재사용, 근거 부족 시 처리. 질문당 최대 1회 정책을 유지한다. 모든 자료의 발행·행사 날짜를 독립 검증할 수는 없었다. |
| 17 | 실제 검증 완료 | 동일한 가격 질문 및 동일한 시장 비교 질문을 7개 모드에서 실행했다. 아래 수치는 독립 세션에서 측정했다. |
| 19 | 실제 검증 완료 | 같은 턴 저장, 후속 저장, 세 형식, 중복 재사용과 ID 유지 갱신. Chromium에서 원본 미리보기·탭 이동 및 API 원본 바이트를 확인했다. Chromium의 실제 다운로드 파일 3개를 격리 DB 원본과 SHA-256으로 비교했다. |
| 19-A | 실제 검증 완료 | 기존 매출·이벤트 보고서의 실제 JSON에서 지표·기간·출처·차트가 동일하다. 원본 지표 80개 중 날짜별 67개. 72행 운영표를 날짜 5행과 나머지 5행으로 표시했다. PDF 8→5쪽, Word 11→5쪽. MS Word PDF 내보내기와 페이지 이미지로 확인했다. |
| 20 | 부분 검증 | 응답에서 반환된 토큰·공급자 요청 수·일부 도구 감사 시간을 집계했다. 타임아웃 응답의 공급자 사용량과 청구액은 미확인이다. |
| 21·22 | 부분 검증 | 실제 문제를 재현하고 후속 조회, 검색의 연도·계절 필터, 현재 가격 근거 선택을 재검증했다. 외부 서비스 성공 및 지연 상한을 보장하지 않는다. |
| 23 | 검수 자료 제공 | 원본·개선본·13종 검증 자료는 로컬 .private/stage14-23/reports에 보관한다. |

### 공급자·도구 측정

- 채팅 기록 61개, 전체 왕복 중앙값 3.42초, 평균 4.12초, 범위 1.47–9.56초.
- 응답을 계측한 OpenAI 147건(독립 인증 확인 1건 포함). 확인된 입력 1,196,020, 출력 10,033토큰. 브라우저 준비 중 별도로 발생한 504는 공급자 응답·사용량 미수신.
- Tavily 10건(독립 검색 및 계절 필터 비교 4건 포함). 출처 재열람과 원본 재다운로드에는 추가 검색이 없었다.
- 채팅 응답에 기록된 성공 도구 101회. 준비용 계획 호출, 중복·실패까지 포함한 전체 디스패치 횟수와 다를 수 있다. 도구별 시간은 감사 기록을 수집한 재검증 분량이다.
- 보고서 갱신 요청부터 세 형식의 원본 바이트 비교까지 1.73초. 보고서 단독 렌더 시간과 구분한다.

### 모드별 실제 복합 질문

같은 시험 매장의 2,500원 보리차에 대해 외식 동향을 참고한 가격 판단을 요청했다. 별도 2,000원 단순 조회에서는 7개 모드 모두 동일 가격이었다.

| 모드 | 조회 도구 | 왕복(초) | 본문에 실제 가격 표시 | 출처 카드 자료 수 |
|---|---|---:|---|---:|
| auto | store_menu_settings, external_public_search, store_pos_report | 8.27 | 예 | 1 |
| data | store_menu_settings, external_public_search, store_pos_report | 7.2 | 예 | 1 |
| analysis | store_menu_settings, external_public_search | 7.81 | 예 | 2 |
| strategy | external_public_search, store_pos_report | 6.53 | 아니요 | 1 |
| realistic | store_menu_settings, external_public_search, store_pos_report | 8.12 | 예 | 2 |
| balanced | store_menu_settings, external_public_search, store_pos_report | 6.8 | 예 | 2 |
| creative | store_menu_settings, external_public_search, store_pos_report | 6.61 | 예 | 2 |
| strategy 재검증 | store_menu_settings, external_public_search, store_pos_report | 7.88 | 예 | 1 |

### 고객·매장 도구별 검증 범위

READ의 서비스·권한 및 업무 API 대응은 [0040 대조표](ai-agent-tool-inventory-0040.md)에 있다. READ에는 변경 승인이 없다. 아래 호출 수는 성공 응답에서 확인한 횟수다. 0회는 이번 실모델 미검증으로 표시했다. 자동화 과정을 개별 실사용 성공으로 환산하지 않았다.

#### 고객

| READ 도구 | 처리 경로 | 권한 조건 | 실모델 성공 횟수 | 통과 자동화 사례 |
|---|---|---|---:|---|
| discover_public_stores | store_reads.discover_public_stores | authenticated_customer_chat | 0 | test_ai_read_presentation.py/test_older_turn_and_search_pagination_survive |
| get_public_store_detail | store_reads.get_public_store_detail | authenticated_customer_chat | 2 | test_ai_agent.py/test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available |
| my_complaint_detail | extra_reads.own_complaint | authenticated_customer_chat | 0 | test_ai_stage05_reads.py/test_complaint_detail_does_not_turn_other_account_404_into_disclosure |
| my_complaint_list | extra_reads.own_complaints | authenticated_customer_chat | 0 | test_ai_agent.py/test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available |
| my_complaints | tools.my_complaints | authenticated_customer_chat | 0 | test_ai_agent.py/test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available |
| my_memberships | benefit_reads.memberships → customer_membership_benefits.my_memberships | 계정에 연결된 활성 멤버십 | 2 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| my_coupons | benefit_reads.coupons → customer_membership_benefits.my_coupons | 계정 소유 쿠폰 | 2 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| my_store_campaigns | benefit_reads.customer_campaigns → customer_membership_benefits.my_store_campaigns | 연결 매장·공개 행사 | 2 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| my_notifications | extra_reads.own_notifications | authenticated_customer_chat | 0 | test_ai_stage05_reads.py/test_notification_uses_authenticated_account_and_exact_unread_count |
| my_reservation | reservation_reads.my_reservation | authenticated_customer_chat | 0 | test_ai_store_isolated_integration.py/test_ai5_customer_ownership_and_queue_status |
| my_reservations | reservation_reads.my_reservations | authenticated_customer_chat | 1 | test_ai_chat_progress.py/test_stream_reports_only_actual_tool_events_and_result |
| my_review_receipts | visit_reads.my_review_receipts | authenticated_customer_chat | 0 | test_ai_customer_decisions_db.py/test_first_review_from_form |
| my_reviewable_visits | visit_reads.reviewable_visits | authenticated_customer_chat | 0 | test_ai_customer_decisions_db.py/test_first_review_from_form |
| my_reviews | extra_reads.own_reviews | authenticated_customer_chat | 0 | 직접 인용 테스트 개별 미매핑 |
| my_visit | visit_reads.my_visit | authenticated_customer_chat | 0 | test_ai_store_isolated_integration.py/test_ai6_customer_personal_visit_attribution |
| my_visits | visit_reads.my_visits | authenticated_customer_chat | 1 | test_ai_execution_audit_db.py/test_records_only_metadata_and_failure_code |
| my_waitlist | waitlist_reads.my_waitlist | authenticated_customer_chat | 1 | test_ai_store_isolated_integration.py/test_ai5_customer_ownership_and_queue_status |
| my_waitlist_entry | waitlist_reads.my_waitlist_entry | authenticated_customer_chat | 0 | test_ai_store_isolated_integration.py/test_ai5_customer_ownership_and_queue_status |
| public_booking_policy | extra_reads.public_booking_policy | authenticated_customer_chat | 1 | test_ai_stage05_reads.py/test_public_policy_and_review_reads_preserve_store_reference |
| public_store_reviews | extra_reads.public_store_reviews | authenticated_customer_chat | 0 | test_ai_stage05_reads.py/test_public_policy_and_review_reads_preserve_store_reference |
| public_waitlist_policy | extra_reads.customer_waitlist_terms | authenticated_customer_chat | 4 | test_ai_read_presentation.py/test_waitlist_answer_distinguishes_intake_from_execution |
| reservation_available_times | extra_reads.available_times | authenticated_customer_chat | 4 | test_ai_agent.py/test_model_answer_facts_use_actual_nearest_slot_and_keep_card_source |
| reservation_floor_plan | reservation_reads.reservation_floor_plan | authenticated_customer_chat | 2 | test_ai_store_isolated_integration.py/test_ai5_public_reservation_floor_plan_is_a_snapshot |
| search_external_places | extra_reads.external_places | authenticated_customer_chat | 0 | test_ai_stage05_reads.py/test_external_places_cannot_be_presented_as_eatlog_bookable |
| search_public_menus_by_price | store_reads.search_public_menus_by_price | authenticated_customer_chat | 0 | test_ai_stage05_reads.py/test_price_tool_selection_and_inclusive_boundary_wording |
| search_public_stores | store_reads.search_public_stores | authenticated_customer_chat | 5 | test_ai_agent.py/test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available |
| search_stores | store_reads.search_public_stores | authenticated_customer_chat | 0 | test_ai_agent.py/test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available |
| store_detail | store_reads.get_public_store_detail | authenticated_customer_chat | 0 | test_ai_agent.py/test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available |

| 승인 WRITE action | 실모델 승인 후 DB 실행 | 통과 자동화 사례 |
|---|---|---|
| cancel_reservation | 개별 미검증 | test_ai_customer_decisions_db.py/test_booking_lifecycle_and_atomic_replay |
| cancel_waitlist | 개별 미검증 | test_ai_customer_decisions_db.py/test_waitlist_and_cancelled_decision |
| change_reservation | 개별 미검증 | test_ai_customer_decisions_db.py/test_booking_lifecycle_and_atomic_replay |
| create_reservation | 확인 | test_ai_customer_decisions_db.py/test_booking_lifecycle_and_atomic_replay |
| delete_review | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| edit_review | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| read_notification | 개별 미검증 | test_ai_customer_decisions_db.py/test_inquiry_and_inbox |
| submit_inquiry | 개별 미검증 | test_ai_customer_decisions_db.py/test_service_rejection_is_terminal |
| submit_waitlist | 확인 | test_ai_customer_decisions_db.py/test_waitlist_and_cancelled_decision |
#### 매장

| READ 도구 | 처리 경로 | 권한 조건 | 실모델 성공 횟수 | 통과 자동화 사례 |
|---|---|---|---:|---|
| get_own_store_operations | store_reads.get_own_store_operations | stores.settings.read | 1 | test_ai_read_presentation.py/test_multiple_requested_reports_and_required_selection |
| store_active_waitlist | waitlist_reads.active_waitlist | reservations.manage | 0 | test_ai_merchant_stage04.py/test_stage044_waiting_pages_keep_total_order_and_status_counts |
| store_booking_comparison | report_reads.operations_comparison | reservations.manage, visits.read, reports.read | 0 | 직접 인용 테스트 개별 미매핑 |
| store_booking_name_candidates | extra_reads.booking_name_candidates | reservations.manage | 0 | 직접 인용 테스트 개별 미매핑 |
| store_booking_status_list | report_reads.booking_status_list | reservations.manage | 0 | 직접 인용 테스트 개별 미매핑 |
| store_campaigns | benefit_reads.merchant_campaigns → store_campaigns.list_campaigns | crm.customers.read | 3 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| store_unread_reviews | benefit_reads.unread_reviews → store_feedback_notifications.unread_feedback | reviews.read | 1 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| store_unread_complaints | benefit_reads.unread_complaints → store_feedback_notifications.unread_feedback | complaints.read | 1 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| store_coupon_totals | benefit_reads.coupon_totals → store_memberships.list_store_coupons | crm.customers.read | 1 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| store_membership_earn_rate | benefit_reads.earn_rate → store_memberships.get_membership_settings | stores.settings.manage | 3 | test_ai_benefit_reads_db.py/test_benefits_reuse_account_and_store_scope |
| store_complaint | extra_reads.store_complaint | complaints.read | 0 | 직접 인용 테스트 개별 미매핑 |
| store_complaint_summary | tools.store_complaint_summary | complaints.read | 0 | test_ai_stage_gate.py/test_read_scope_and_arguments_cannot_be_chosen_by_model |
| store_complaints | extra_reads.store_complaints | complaints.read | 0 | test_ai_sessions_db.py/test_merchant_history_rechecks_read_permission_after_role_change |
| store_current_policy | catalog_reads.store_current_policy | stores.settings.read | 1 | test_ai_merchant_catalog_reads.py/test_seat_permission_denied_before_query_and_customer_tool_denied |
| store_current_seats | seat_reads.store_current_seats | seating.manage | 0 | test_ai_external_search.py/test_optional_lookup_after_internal_read_across_modes |
| store_current_visitor_people | report_reads.current_visitor_people | visits.read, crm.customers.read, reservations.manage | 0 | 직접 인용 테스트 개별 미매핑 |
| store_current_visits | report_reads.current_visits | visits.read | 0 | 직접 인용 테스트 개별 미매핑 |
| store_current_waiting | report_reads.current_waiting | reservations.manage | 1 | test_ai_agent.py/test_missing_live_eta_does_not_distract_from_waiting_count |
| store_customer | crm_reads.store_customer | crm.customers.read | 0 | test_ai_store_isolated_integration.py/test_ai6_merchant_scoped_visits_and_crm_minimization |
| store_customer_attributed_payments | crm_reads.store_customer_attributed_payments | crm.customers.read, pos.manage | 0 | test_ai_store_isolated_integration.py/test_ai6_merchant_attributed_payments_require_both_permissions |
| store_customer_booking_analysis | customer_analysis.booking_analysis | crm.customers.read, reservations.manage | 0 | test_ai_merchant_stage04.py/test_stage041_review_empty_and_tool_registry |
| store_customer_name_candidates | extra_reads.customer_name_candidates | crm.customers.read | 0 | test_ai_read_presentation.py/test_multiple_requested_reports_and_required_selection |
| store_customer_overview | tools.store_customer_overview | crm.customers.read | 0 | test_ai_execution_audit_db.py/test_merchant_read_rechecks_membership_and_store |
| store_customer_payment_menu_analysis | customer_analysis.payment_menu_analysis | crm.customers.read, pos.manage | 0 | test_ai_merchant_stage04.py/test_short_followup_uses_last_verified_topic_only |
| store_customer_visit_analysis | customer_analysis.visit_analysis | crm.customers.read | 0 | test_ai_merchant_stage04.py/test_stage041_review_empty_and_tool_registry |
| store_customers | crm_reads.store_customers | crm.customers.read | 0 | test_ai_store_isolated_integration.py/test_ai6_customer_personal_visit_attribution |
| store_daily_report | extra_reads.daily_report | reports.read | 0 | test_ai_conversation_reports.py/test_topic_kpis_and_exact_daily_series |
| store_field_customer_candidates | extra_reads.field_customer_candidates | reservations.manage | 0 | test_ai_merchant_stage04.py/test_stage042_field_name_search_is_record_scoped_and_card_only |
| store_floor_plan_versions | catalog_reads.floor_plan_versions | stores.settings.read | 0 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_layout_overview | catalog_reads.store_layout_overview | stores.settings.read | 0 | test_ai_merchant_catalog_reads.py/test_seat_permission_denied_before_query_and_customer_tool_denied |
| store_menu_settings | catalog_reads.store_menu_settings | stores.settings.read | 19 | test_ai_external_search.py/test_optional_lookup_after_internal_read_across_modes |
| store_no_show_report | report_reads.no_show_report | reports.read | 0 | test_ai_merchant_stage04.py/test_stage041_no_show_custom_range_matches_shared_status_basis |
| store_note_candidates | crm_reads.note_candidates | crm.notes.read | 0 | 직접 인용 테스트 개별 미매핑 |
| store_operations_report | report_reads.operations_report | reservations.manage, visits.read, reports.read | 0 | test_ai_conversation_reports.py/test_kpi_and_chart_selection_follow_the_requested_subject |
| store_order_detail | extra_reads.order_detail | pos.manage | 0 | 직접 인용 테스트 개별 미매핑 |
| store_phone_booking_form | staff_customer_forms.phone_form_read | reservations.manage | 0 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_policy_versions | catalog_reads.policy_versions | stores.settings.read | 1 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_pos_hours | catalog_reads.pos_operating_hours | pos.manage | 0 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_pos_menu | catalog_reads.store_pos_menu | pos.manage | 0 | test_ai_external_search.py/test_optional_lookup_after_internal_read_across_modes |
| store_pos_report | report_reads.pos_report | reports.read | 9 | test_ai_conversation_reports.py/test_kpi_and_chart_selection_follow_the_requested_subject |
| store_publication_readiness | catalog_reads.publication_readiness | stores.settings.read | 0 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_recall_candidates | waitlist_reads.recall_candidates | reservations.manage | 0 | 직접 인용 테스트 개별 미매핑 |
| store_recorded_payments | report_reads.recorded_payments | reports.read | 1 | test_ai_merchant_stage04.py/test_order_and_recorded_payment_projections |
| store_refunds | report_reads.refund_records | reports.read, pos.manage | 0 | test_ai_merchant_stage04.py/test_stage041_shared_refund_amounts_and_partial_then_full |
| store_repeat_visits | report_reads.repeat_visits | crm.customers.read | 1 | test_ai_conversation_reports.py/test_kpi_and_chart_selection_follow_the_requested_subject |
| store_reservation | reservation_reads.store_reservation | reservations.manage | 0 | test_ai_store_isolated_integration.py/test_ai5_merchant_single_records_and_scoped_permissions |
| store_reservation_journey | catalog_reads.reservation_journey | reservations.manage | 0 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_reservation_tables | catalog_reads.reservation_tables | reservations.manage | 0 | test_ai_customer_decisions_db.py/test_phone_booking_from_form |
| store_reservations | reservation_reads.store_reservations | reservations.manage | 0 | test_ai_store_isolated_integration.py/test_ai5_merchant_permissions_and_private_fields |
| store_review_report | extra_reads.review_report | reviews.read | 0 | test_ai_merchant_stage04.py/test_stage041_review_empty_and_tool_registry |
| store_reviews | extra_reads.store_reviews | reviews.read | 0 | 직접 인용 테스트 개별 미매핑 |
| store_sales_summary | tools.store_sales_summary | reports.read | 0 | test_ai_discovery.py/test_untrusted_parameters_and_roles_fail_closed |
| store_selected_customer_membership | membership_reads.selected_customer_membership | crm.customers.read | 0 | test_ai_stage05_reads.py/test_membership_tool_requires_selected_customer_and_store_scope |
| store_today_operations | comparison_reads.store_today_operations | reservations.manage, visits.read | 1 | test_ai_conversation_reports.py/test_topic_kpis_and_exact_daily_series |
| store_today_reservation_people | reservation_reads.today_reservation_people | reservations.manage | 0 | test_ai_agent.py/test_merchant_reservation_time_reaches_model_without_private_label |
| store_unsettled_orders | report_reads.unsettled_orders | pos.manage | 1 | test_ai_store_isolated_integration.py/test_unsettled_order_count_requires_pos_access_in_target_store |
| store_visit | crm_reads.store_visit | visits.read, crm.customers.read | 0 | test_ai_store_isolated_integration.py/test_ai6_empty_reads_do_not_invent_visits_or_spend |
| store_visit_comparison | comparison_reads.store_visit_comparison | reports.read | 0 | test_ai_external_search.py/test_tailored_research_requests_only_needed_store_data |
| store_visit_orders | catalog_reads.visit_orders | visits.read | 0 | 직접 인용 테스트 개별 미매핑 |
| store_visits | crm_reads.store_visits | visits.read | 0 | test_ai_store_isolated_integration.py/test_ai6_empty_reads_do_not_invent_visits_or_spend |
| store_waitlist | waitlist_reads.store_waitlist | reservations.manage | 0 | test_ai_merchant_read_views.py/test_view_removes_unapproved_identity_and_failed_lookups |
| store_waitlist_entry | waitlist_reads.store_waitlist_entry | reservations.manage | 0 | test_ai_store_isolated_integration.py/test_ai5_merchant_single_records_and_scoped_permissions |

| 승인 WRITE action | 실모델 승인 후 DB 실행 | 통과 자동화 사례 |
|---|---|---|
| add_store_message | 개별 미검증 | test_ai_customer_decisions_db.py/test_inquiry_and_inbox |
| admit_reservation | 개별 미검증 | test_ai_customer_decisions_db.py/test_merchant_reservation_admission |
| admit_waitlist | 개별 미검증 | test_ai_customer_decisions_db.py/test_merchant_call_and_admission |
| append_order_items | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_pos_and_walkin |
| call_waitlist | 개별 미검증 | test_ai_customer_decisions_db.py/test_merchant_call_and_admission |
| cancel_order | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_pos_and_walkin |
| create_menu_item | 확인 | test_ai_customer_decisions_db.py/test_representative_menu_changed_after_preview_requires_new_approval |
| create_note | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| create_order | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_pos_and_walkin |
| create_reply | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| create_table | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| create_walk_in_waitlist | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_waiting_and_expirations |
| delete_exception | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| delete_menu_item | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| delete_reply | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| depart_visit | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_pos_and_walkin |
| edit_reply | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| edit_waitlist_entry | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_waiting_and_expirations |
| expire_reservation_grace | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_waiting_and_expirations |
| expire_waitlist_call | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_waiting_and_expirations |
| publish_policy | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| put_exception | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| replace_weekly_hours | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| resolve_complaint | 개별 미검증 | test_ai_customer_decisions_db.py/test_inquiry_and_inbox |
| seat_walk_in | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_pos_and_walkin |
| staff_cancel_reservation | 개별 미검증 | test_ai_customer_decisions_db.py/test_merchant_reservation_cancel |
| staff_cancel_waitlist | 개별 미검증 | test_ai_customer_decisions_db.py/test_merchant_waitlist_cancel |
| update_menu_item | 개별 미검증 | test_ai_customer_decisions_db.py/test_representative_menu_changed_after_preview_requires_new_approval |
| update_note | 개별 미검증 | test_ai_customer_decisions_db.py/test_owned_review_deletion |
| update_order | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_pos_and_walkin |
| update_settings | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| update_table | 개별 미검증 | test_ai_customer_decisions_db.py/test_staff_settings_against_settings_screen |
| issue_campaign_coupons | 확인 | test_ai_customer_decisions_db.py/test_campaign_and_membership_policy_approval |
| set_campaign_app_visibility | 확인 | test_ai_customer_decisions_db.py/test_campaign_and_membership_policy_approval |
| update_membership_earn_rate | 확인 | test_ai_customer_decisions_db.py/test_campaign_and_membership_policy_approval |

최초 리뷰와 전화 예약은 각각 기존 전용 입력 폼과 최종 승인 경로를 사용한다. 신규 3개 업무의 실행 서비스는 store_campaigns.issue_campaign, store_campaigns.change_app_visibility, store_memberships.update_membership_settings다. 캠페인에는 crm.campaigns.write, 적립률에는 stores.settings.manage와 현재 매장 소속이 필요하다. 대상이 변경되면 승인 시점에 보류한다. 쿠폰은 기존 서비스 제한에 따라 미발급 활성 회원 1~100명이 명확한 경우에만 한 번에 발급한다.

### 격리 DB 도구 시간

| 도구 | 기록 수 | 최소–최대(ms) |
|---|---:|---:|
| external_public_search | 11 | 37.4–797.7 |
| get_public_store_detail | 1 | 107.7–107.7 |
| prepare_write_preview | 9 | 56.2–199.3 |
| public_booking_policy | 1 | 62–62 |
| public_waitlist_policy | 3 | 79.1–82.2 |
| reservation_available_times | 4 | 315.8–477.2 |
| reservation_floor_plan | 1 | 74.3–74.3 |
| search_public_stores | 4 | 53.8–74.6 |
| store_campaigns | 2 | 86.5–180.3 |
| store_membership_earn_rate | 2 | 71.4–85.4 |
| store_menu_settings | 13 | 15.2–76.1 |
| store_pos_report | 7 | 42.7–93.4 |
| unknown | 2 | 22.2–39.3 |

### 검증 범위와 인계

- 백엔드 전체 480건 중 전용 DB 이름을 요구하는 3건은 해당 DB에서 별도 통과했다. 고객 별도 50건, AI 전용 334건, 보고서·검색 집중 30건 통과. 실행별 집계는 서로 중복된다. Vite 빌드(tsc 포함), Chromium 갤러리, git diff --check 통과.
- 고객 웨이팅은 자리 여유 등 업무 조건이 맞지 않으면 승인 카드 없이 접수가 불가능하다고 안내했다. 좌석을 막은 격리 매장에서는 승인 후 1건, 거절 후 0건이었다. 고객 예약은 실제 조건·배치도에서 제시된 T1 선택 후 승인 완료했다.
- 클라이언트 요청 문구를 외부에 그대로 보내지 않는 계약과 개인정보 필터는 모의 HTTP 요청 본문으로 검사했다. 실사용자의 개인정보를 공급자에게 보내는 실험은 하지 않았다.
- 기간별 표는 동일 출처·계산 기준·시각·기간 역할·완료 상태·분류의 데이터만 합친다. 소스에 없는 칸은 기록 없음으로 표시한다. 충돌하는 중복 관측은 일반 상세 표에 남긴다. 실제 오류나 누락 원인이 원본에 없으면 사유를 추정하지 않는다.
- 기존 0039 호환 DB는 종전 환경의 상태로 보존했다. 현재 시험은 새 0040 격리 DB와 전용 eatlog_ai4_test에서 했다. 호환 DB가 0039로 남은 생성자의 의도는 기록에서 확인되지 않았다.
- 추가 패키지·Migration은 없다. 내일 범위는 그래프 통합, 전략 그룹화, 요약 및 디자인 검수다. 현재 검수 자료와 로그는 .private 아래에만 있다.
