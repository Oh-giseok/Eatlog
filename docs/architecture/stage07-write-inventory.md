# STAGE 07-0 업무 명령별 코드 근거

FastAPI에 실제 등록된 고객·매장 변경 메서드 기준. 동일 경로로 처리하는 날짜·인원 변경이나 결제 부수효과는 중복 집계하지 않는다. POST 멤버십 lookup은 조회다. 공통 인증·AI 세션 관리는 업무 명령 집계에서 제외한다. 호출 경로의 SQL은 가능한 분기를 포함한다. 동적 SQL·트리거 및 간접 화면 참조는 정적 추적에서 빠질 수 있다. 각 함수 링크에서 정확한 조건과 반환 필드를 확인할 수 있다.

## 고객용 · 11개

| 기능(서버 함수) | 등급 |
|---|---|
| create_reservation | B |
| change_reservation | B |
| join_waitlist | B |
| cancel_reservation | B |
| cancel_waitlist | B |
| create_complaint | B |
| create_review | B |
| edit_review | B |
| delete_review | B |
| upload_review_image | D |
| mark_notification_read | B |

### 고객 · create_reservation

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/reservations |
| 라우터 | [create_reservation](../../apps/api/src/eatlog_api/domains/booking/customer_reservations.py#L105) |
| 업무 서비스 및 호출 경로 | [get_create_reservation](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L105), [store_reservation_application](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L87), [customer_booking_transaction](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L54), [load_application_policy](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L69), [load_registered_floor_plan](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L15), [reservation_row](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L77) |
| 입력 (경로 포함) | eatlog_session: string/null, table_id: string, scheduled_start: string, party_size: integer, store_id: string |
| 성공 응답 | 201 ReservationSummary · 반환 객체/업무 헬퍼에 명시된 키 id, store_id, store_name, scheduled_start, scheduled_end, party_size, status |
| 변경 SQL 및 컬럼 | reservations (id,store_id,booked_by_account_id,policy_id,party_size, scheduled_start,scheduled_end,status)<br>seat_allocations (id,store_id,resource_id,floor_plan_id,reservation_id, starts_at,ends_at,status)<br>reservation_events (id,reservation_id,actor_account_id,event_type,to_status,occurred_at) |
| 인증·권한 | 의존성 require_customer_account_id, get_create_reservation · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if exc.diag.constraint_name != "waitlist_one_active_account_per_store_uq": |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/ai-chat-parts.tsx, apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_store_isolated_integration.py, tests/test_ai_write_integration.py, tests/test_ai_write_prepare.py, tests/test_ai_write_schemas.py, tests/test_customer_store_db_integration.py, tests/test_store_reservation_writes.py, tests/customer/test_booking_storage.py, tests/customer/test_postgres_reads.py, tests/customer/test_reservation_history.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · change_reservation

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /customer/me/reservations/{reservation_id} |
| 라우터 | [change_reservation](../../apps/api/src/eatlog_api/domains/booking/customer_reservations.py#L113) |
| 업무 서비스 및 호출 경로 | [get_change_reservation](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L120), [reservation_row](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L77), [reservation_policy_id](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L87), [store_reservation_change](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L192), [customer_booking_transaction](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L54), [lock_owned_reservation](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L174), [load_registered_floor_plan](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L15) |
| 입력 (경로 포함) | reservation_id: string, eatlog_session: string/null, table_id: string, scheduled_start: string, party_size: integer |
| 성공 응답 | 200 ReservationSummary · 반환 객체/업무 헬퍼에 명시된 키 id, store_id, store_name, scheduled_start, scheduled_end, party_size, status |
| 변경 SQL 및 컬럼 | seat_allocations (status, is_blocking, released_at)<br>seat_allocations (id, store_id, resource_id, floor_plan_id, reservation_id, starts_at, ends_at, status)<br>reservations (scheduled_start, scheduled_end, party_size)<br>reservation_events (id, reservation_id, actor_account_id, event_type, from_status, to_status, changed_fields, occurred_at) |
| 인증·권한 | 의존성 require_customer_account_id, get_change_reservation · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if selection.scheduled_start <= conn.execute("SELECT statement_timestamp() AS at").fetchone()["at"]:<br>if exc.diag.constraint_name != "waitlist_one_active_account_per_store_uq": |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/ai-chat-parts.tsx, apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_store_isolated_integration.py, tests/test_ai_write_integration.py, tests/test_ai_write_prepare.py, tests/test_ai_write_schemas.py, tests/customer/test_postgres_reads.py, tests/customer/test_reservation_history.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · join_waitlist

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/waitlist |
| 라우터 | [join_waitlist](../../apps/api/src/eatlog_api/domains/booking/customer_waitlist.py#L97) |
| 업무 서비스 및 호출 경로 | [get_submit_waitlist](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L156), [store_waitlist_application](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L132), [customer_booking_transaction](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L54), [load_application_policy](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L69), [owned_waitlist](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L98), [load_waitlist_status](../../apps/api/src/eatlog_api/domains/booking/waitlist_reads.py#L34), [active_policy_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L12) |
| 입력 (경로 포함) | eatlog_session: string/null, store_id: string, party_size: integer, origin_reservation_id: string/null (선택) |
| 성공 응답 | 201 WaitlistStatus · 반환 객체/업무 헬퍼에 명시된 키 id, store_id, origin_reservation_id, position, is_called, status, waiting_team_count |
| 변경 SQL 및 컬럼 | waitlist_entries (id,store_id,requested_by_account_id,policy_id,origin_reservation_id, service_date,queue_number,party_size,status,registered_at)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,to_status,occurred_at) |
| 인증·권한 | 의존성 require_customer_account_id, get_submit_waitlist · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if origin is None or origin["status"] != "grace_expired":<br>if exc.diag.constraint_name != "waitlist_one_active_account_per_store_uq": |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | REWAIT_ORIGIN_NOT_ELIGIBLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_store_isolated_integration.py, tests/test_seat_lifecycle_flow.py, tests/test_store_waitlist_calls.py, tests/customer/test_booking_storage.py, tests/customer/test_postgres_reads.py, tests/customer/test_waitlist.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · cancel_reservation

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/reservations/{reservation_id}/cancel |
| 라우터 | [cancel_reservation](../../apps/api/src/eatlog_api/domains/booking/customer_reservations.py#L122) |
| 업무 서비스 및 호출 경로 | [get_cancel_reservation](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L141), [reservation_row](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L77), [store_reservation_cancellation](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L266), [customer_booking_transaction](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L54), [lock_owned_reservation](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L174) |
| 입력 (경로 포함) | reservation_id: string, eatlog_session: string/null |
| 성공 응답 | 200 ReservationSummary · 반환 객체/업무 헬퍼에 명시된 키 id, store_id, store_name, scheduled_start, scheduled_end, party_size, status |
| 변경 SQL 및 컬럼 | seat_allocations (status, is_blocking, released_at)<br>reservations (status, cancelled_at)<br>reservation_events (id, reservation_id, actor_account_id, event_type, from_status, to_status, occurred_at) |
| 인증·권한 | 의존성 require_customer_account_id, get_cancel_reservation · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if reservation["cancelled_at"] is not None and reservation["status"] == cancelled_status:<br>if exc.diag.constraint_name != "waitlist_one_active_account_per_store_uq": |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/ai-chat-parts.tsx, apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_write_integration.py, tests/test_ai_write_schemas.py, tests/customer/test_reservation_history.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · cancel_waitlist

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/waitlist/{entry_id}/cancel |
| 라우터 | [cancel_waitlist](../../apps/api/src/eatlog_api/domains/booking/customer_waitlist.py#L105) |
| 업무 서비스 및 호출 경로 | [get_cancel_waitlist](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L172), [owned_waitlist](../../apps/api/src/eatlog_api/domains/booking/booking_writes.py#L98), [load_waitlist_status](../../apps/api/src/eatlog_api/domains/booking/waitlist_reads.py#L34), [store_waitlist_cancellation](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L299), [customer_booking_transaction](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L54), [lock_owned_waitlist_entry](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L183) |
| 입력 (경로 포함) | entry_id: string, eatlog_session: string/null |
| 성공 응답 | 200 WaitlistStatus · 반환 객체/업무 헬퍼에 명시된 키 id, store_id, origin_reservation_id, position, is_called, status, waiting_team_count |
| 변경 SQL 및 컬럼 | seat_allocations (status, is_blocking, released_at)<br>waitlist_entries (status, cancelled_at, is_active)<br>waitlist_events (id, waitlist_entry_id, actor_account_id, event_type, from_status, to_status, occurred_at) |
| 인증·권한 | 의존성 require_customer_account_id, get_cancel_waitlist · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if entry["cancelled_at"] is not None and entry["status"] == cancelled_status:<br>if exc.diag.constraint_name != "waitlist_one_active_account_per_store_uq": |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/ai-chat-parts.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_write_integration.py, tests/test_ai_write_schemas.py, tests/test_store_waitlist_calls.py, tests/customer/test_waitlist.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · create_complaint

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/complaints |
| 라우터 | [create_complaint](../../apps/api/src/eatlog_api/domains/complaints.py#L54) |
| 업무 서비스 및 호출 경로 | [clean](../../apps/api/src/eatlog_api/domains/complaints.py#L31), [customer_detail](../../apps/api/src/eatlog_api/domains/complaints.py#L38) |
| 입력 (경로 포함) | eatlog_session: string/null, store_id: string, visit_id: string/null (선택), reservation_id: string/null (선택), request_key: string, subject: string, body: string |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 public_replies |
| 변경 SQL 및 컬럼 | complaint_events (id,complaint_id,actor_account_id,event_type,to_status)<br>complaints (id,store_id,submitted_by_account_id,visit_id,reservation_id,request_key,subject,body) |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if (old["store_id"], old["visit_id"], old["reservation_id"], old["subject"], old["body"]) != ( |
| 거래·잠금·재시도 관련 근거 | request_key, ON CONFLICT, conn.transaction, auth.connection |
| 감사·이력 SQL | complaint_events |
| 오류 코드 | COMPLAINT_CONTEXT_CONFLICT, COMPLAINT_REQUEST_KEY_CONFLICT, STORE_NOT_FOUND, VISIT_NOT_FOUND, RESERVATION_NOT_FOUND, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, COMPLAINT_NOT_FOUND |
| 프론트 경로/함수 참조 | apps/web/src/customer-store-detail.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · create_review

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/visits/{visit_id}/review |
| 라우터 | [create_review](../../apps/api/src/eatlog_api/domains/reviews.py#L95) |
| 업무 서비스 및 호출 경로 | [clean_body](../../apps/api/src/eatlog_api/domains/reviews.py#L26), [validate_assets](../../apps/api/src/eatlog_api/domains/reviews.py#L50), [attach_media](../../apps/api/src/eatlog_api/domains/reviews.py#L70), [revision](../../apps/api/src/eatlog_api/domains/reviews.py#L83), [detail](../../apps/api/src/eatlog_api/domains/reviews.py#L33), [owns_visit](../../apps/api/src/eatlog_api/domains/review_media.py#L23) |
| 입력 (경로 포함) | visit_id: string, eatlog_session: string/null, request_key: string, rating: integer, body: string, receipt_asset_id: string, photo_asset_ids: array[string] |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 media, store_reply |
| 변경 SQL 및 컬럼 | reviews (id,account_id,store_id,visit_id,request_key,rating,body)<br>media_assets (expires_at)<br>review_media (id,review_id,store_id,asset_id,kind,position)<br>review_revisions (id,review_id,edited_by_account_id,request_key,event_type,rating, body_snapshot,receipt_asset_id,photo_asset_ids) |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if not visit or not owns_visit(conn, account["id"], visit["store_id"], visit_id):<br>if existing["account_id"] == account["id"] and existing["request_key"] == data.request_key: |
| 거래·잠금·재시도 관련 근거 | request_key, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | VISIT_NOT_FOUND, REVIEW_REQUEST_KEY_CONFLICT, VISIT_ALREADY_REVIEWED, REVIEW_BODY_REQUIRED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, REVIEW_DUPLICATE_IMAGE, REVIEW_IMAGE_INVALID, REVIEW_IMAGE_ALREADY_USED |
| 프론트 경로/함수 참조 | apps/web/src/customer-review-write.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · edit_review

| 항목 | 확인 내용 |
|---|---|
| API | PUT /customer/me/reviews/{review_id} |
| 라우터 | [edit_review](../../apps/api/src/eatlog_api/domains/reviews.py#L136) |
| 업무 서비스 및 호출 경로 | [clean_body](../../apps/api/src/eatlog_api/domains/reviews.py#L26), [validate_assets](../../apps/api/src/eatlog_api/domains/reviews.py#L50), [attach_media](../../apps/api/src/eatlog_api/domains/reviews.py#L70), [revision](../../apps/api/src/eatlog_api/domains/reviews.py#L83), [detail](../../apps/api/src/eatlog_api/domains/reviews.py#L33) |
| 입력 (경로 포함) | review_id: string, eatlog_session: string/null, request_key: string, rating: integer, body: string, receipt_asset_id: string, photo_asset_ids: array[string] |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 media, store_reply |
| 변경 SQL 및 컬럼 | review_media 행 삭제<br>reviews (rating, body, updated_at)<br>media_assets (expires_at)<br>review_media (id,review_id,store_id,asset_id,kind,position)<br>review_revisions (id,review_id,edited_by_account_id,request_key,event_type,rating, body_snapshot,receipt_asset_id,photo_asset_ids) |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if not review or review["account_id"] != account["id"]:<br>if review["status"] != "published": |
| 거래·잠금·재시도 관련 근거 | request_key, FOR UPDATE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | REVIEW_NOT_FOUND, REVIEW_REQUEST_KEY_CONFLICT, REVIEW_DELETED, REVIEW_BODY_REQUIRED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, REVIEW_DUPLICATE_IMAGE, REVIEW_IMAGE_INVALID, REVIEW_IMAGE_ALREADY_USED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · delete_review

| 항목 | 확인 내용 |
|---|---|
| API | DELETE /customer/me/reviews/{review_id} |
| 라우터 | [delete_review](../../apps/api/src/eatlog_api/domains/reviews.py#L169) |
| 업무 서비스 및 호출 경로 | [revision](../../apps/api/src/eatlog_api/domains/reviews.py#L83), [clean_body](../../apps/api/src/eatlog_api/domains/reviews.py#L26), [detail](../../apps/api/src/eatlog_api/domains/reviews.py#L33) |
| 입력 (경로 포함) | review_id: string, request_key: string, eatlog_session: string/null |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 media, store_reply |
| 변경 SQL 및 컬럼 | reviews (status, deleted_at, updated_at)<br>review_revisions (id,review_id,edited_by_account_id,request_key,event_type,rating, body_snapshot,receipt_asset_id,photo_asset_ids) |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if not review or review["account_id"] != account["id"]:<br>if review["status"] == "deleted": |
| 거래·잠금·재시도 관련 근거 | request_key, FOR UPDATE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | REVIEW_NOT_FOUND, REVIEW_REQUEST_KEY_CONFLICT, REVIEW_DELETED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, REVIEW_BODY_REQUIRED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 고객 · upload_review_image

| 항목 | 확인 내용 |
|---|---|
| API | POST /customer/me/visits/{visit_id}/review-images |
| 라우터 | [upload_review_image](../../apps/api/src/eatlog_api/domains/review_media.py#L64) |
| 업무 서비스 및 호출 경로 | [owns_visit](../../apps/api/src/eatlog_api/domains/review_media.py#L23) · convert_image → save_image (asyncio.to_thread) |
| 입력 (경로 포함) | 필수 이미지 바이너리 본문 및 지원 Content-Type, visit_id: string, X-File-Name: string/null, eatlog_session: string/null |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 asset_id |
| 변경 SQL 및 컬럼 | media_assets (id,owner_account_id,store_id,storage_key,mime_type,byte_size, original_name,status,expires_at) · review_uploads (asset_id,store_id,visit_id,account_id) · 이미지 파일 원본/썸네일 저장 |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | if not visit or not owns_visit(conn, account["id"], visit["store_id"], visit_id): |
| 거래·잠금·재시도 관련 근거 | auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | UNSUPPORTED_IMAGE_TYPE, IMAGE_TOO_LARGE, VISIT_NOT_FOUND, INVALID_IMAGE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/customer-review-write.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 고객 · mark_notification_read

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /customer/me/notifications/{notification_id}/read |
| 라우터 | [mark_notification_read](../../apps/api/src/eatlog_api/domains/notifications.py#L32) |
| 업무 서비스 및 호출 경로 | 라우터 본문에서 직접 처리 |
| 입력 (경로 포함) | notification_id: string, eatlog_session: string/null |
| 성공 응답 | 200 object |
| 변경 SQL 및 컬럼 | notifications (read_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | 직접 근거 미확인 |
| 거래·잠금·재시도 관련 근거 | conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | NOTIFICATION_NOT_FOUND, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/work-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

## 매장용 · 45개

| 기능(서버 함수) | 등급 |
|---|---|
| add_store_message | B |
| resolve_complaint | B |
| create_reply | B |
| edit_reply | B |
| delete_reply | B |
| create_phone_reservation | B |
| expire_reservation_grace | B |
| admit_reservation | B |
| cancel_store_reservation | B |
| confirm_reservation_no_show | D |
| create_walk_in_waitlist | B |
| edit_waitlist_entry | B |
| cancel_waitlist_entry | B |
| call_waitlist_entry | B |
| expire_waitlist_call | B |
| admit_waitlist_entry | B |
| seat_walk_in | B |
| depart_visit | B |
| create_order | B |
| update_order | B |
| append_order_items | B |
| cancel_order | B |
| record_payment | D |
| refund_payment | D |
| register_member | D |
| correct_member | D |
| register_store | D |
| update_settings | B |
| replace_weekly_hours | B |
| put_exception | B |
| delete_exception | B |
| create_table | B |
| update_table | B |
| create_draft | B |
| resize_draft | B |
| replace_placements | B |
| publish_plan | D |
| create_menu_item | B |
| update_menu_item | B |
| delete_menu_item | B |
| publish_policy | B |
| publish_store | D |
| upload_menu_image | D |
| create_note | B |
| update_note | B |

### 매장 · add_store_message

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/complaints/{complaint_id}/messages |
| 라우터 | [add_store_message](../../apps/api/src/eatlog_api/domains/complaints.py#L179) |
| 업무 서비스 및 호출 경로 | [clean](../../apps/api/src/eatlog_api/domains/complaints.py#L31), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70) |
| 입력 (경로 포함) | store_id: string, complaint_id: string, eatlog_session: string/null, request_key: string, visibility: string, body: string |
| 성공 응답 | 201 object |
| 변경 SQL 및 컬럼 | complaint_messages (id,complaint_id,author_account_id,request_key,visibility,body,published_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 complaints.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | request_key, ON CONFLICT, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | COMPLAINT_NOT_FOUND, COMPLAINT_MESSAGE_KEY_CONFLICT, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · resolve_complaint

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/complaints/{complaint_id}/resolve |
| 라우터 | [resolve_complaint](../../apps/api/src/eatlog_api/domains/complaints.py#L215) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70) |
| 입력 (경로 포함) | store_id: string, complaint_id: string, eatlog_session: string/null |
| 성공 응답 | 200 object |
| 변경 SQL 및 컬럼 | complaints (status, resolved_at)<br>complaint_events (id,complaint_id,actor_account_id,event_type,from_status,to_status) |
| 인증·권한 | 의존성 current_account · 역할/권한 complaints.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] != "resolved":<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | complaint_events |
| 오류 코드 | COMPLAINT_NOT_FOUND, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · create_reply

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/reviews/{review_id}/reply |
| 라우터 | [create_reply](../../apps/api/src/eatlog_api/domains/review_replies.py#L71) |
| 업무 서비스 및 호출 경로 | [reply_body](../../apps/api/src/eatlog_api/domains/review_replies.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [require_review](../../apps/api/src/eatlog_api/domains/review_replies.py#L42), [reply_row](../../apps/api/src/eatlog_api/domains/review_replies.py#L32), [add_revision](../../apps/api/src/eatlog_api/domains/review_replies.py#L61), [reply_response](../../apps/api/src/eatlog_api/domains/review_replies.py#L38), [previous_action](../../apps/api/src/eatlog_api/domains/review_replies.py#L53) |
| 입력 (경로 포함) | store_id: string, review_id: string, eatlog_session: string/null, request_key: string, body: string |
| 성공 응답 | 201 object |
| 변경 SQL 및 컬럼 | review_replies (id,review_id,store_id,author_account_id,body)<br>review_replies (body, status, deleted_at, updated_at, author_account_id)<br>review_reply_revisions (id,reply_id,actor_account_id,request_key,event_type,body_snapshot) |
| 인증·권한 | 의존성 current_account · 역할/권한 reviews.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if existing["status"] == "published":<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True:<br>if review["status"] != "published": |
| 거래·잠금·재시도 관련 근거 | request_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | REVIEW_REPLY_REQUEST_KEY_CONFLICT, REVIEW_ALREADY_REPLIED, REVIEW_REPLY_BODY_REQUIRED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, REVIEW_NOT_FOUND, REVIEW_DELETED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · edit_reply

| 항목 | 확인 내용 |
|---|---|
| API | PUT /stores/{store_id}/reviews/{review_id}/reply |
| 라우터 | [edit_reply](../../apps/api/src/eatlog_api/domains/review_replies.py#L105) |
| 업무 서비스 및 호출 경로 | [reply_body](../../apps/api/src/eatlog_api/domains/review_replies.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [require_review](../../apps/api/src/eatlog_api/domains/review_replies.py#L42), [reply_row](../../apps/api/src/eatlog_api/domains/review_replies.py#L32), [previous_action](../../apps/api/src/eatlog_api/domains/review_replies.py#L53), [add_revision](../../apps/api/src/eatlog_api/domains/review_replies.py#L61), [reply_response](../../apps/api/src/eatlog_api/domains/review_replies.py#L38) |
| 입력 (경로 포함) | store_id: string, review_id: string, eatlog_session: string/null, request_key: string, body: string |
| 성공 응답 | 200 object |
| 변경 SQL 및 컬럼 | review_replies (body, updated_at)<br>review_reply_revisions (id,reply_id,actor_account_id,request_key,event_type,body_snapshot) |
| 인증·권한 | 의존성 current_account · 역할/권한 reviews.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if current["status"] != "published":<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True:<br>if review["status"] != "published": |
| 거래·잠금·재시도 관련 근거 | request_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | REVIEW_REPLY_NOT_FOUND, REVIEW_REPLY_REQUEST_KEY_CONFLICT, REVIEW_REPLY_DELETED, REVIEW_REPLY_BODY_REQUIRED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, REVIEW_NOT_FOUND, REVIEW_DELETED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · delete_reply

| 항목 | 확인 내용 |
|---|---|
| API | DELETE /stores/{store_id}/reviews/{review_id}/reply |
| 라우터 | [delete_reply](../../apps/api/src/eatlog_api/domains/review_replies.py#L130) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [require_review](../../apps/api/src/eatlog_api/domains/review_replies.py#L42), [reply_row](../../apps/api/src/eatlog_api/domains/review_replies.py#L32), [previous_action](../../apps/api/src/eatlog_api/domains/review_replies.py#L53), [add_revision](../../apps/api/src/eatlog_api/domains/review_replies.py#L61), [reply_response](../../apps/api/src/eatlog_api/domains/review_replies.py#L38) |
| 입력 (경로 포함) | store_id: string, review_id: string, eatlog_session: string/null, request_key: string |
| 성공 응답 | 200 object |
| 변경 SQL 및 컬럼 | review_replies (status, deleted_at, updated_at)<br>review_reply_revisions (id,reply_id,actor_account_id,request_key,event_type,body_snapshot) |
| 인증·권한 | 의존성 current_account · 역할/권한 reviews.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if current["status"] != "published":<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True:<br>if review["status"] != "published": |
| 거래·잠금·재시도 관련 근거 | request_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | REVIEW_REPLY_NOT_FOUND, REVIEW_REPLY_REQUEST_KEY_CONFLICT, REVIEW_REPLY_DELETED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, REVIEW_NOT_FOUND, REVIEW_DELETED |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | tests/test_feedback.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · create_phone_reservation

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/reservations |
| 라우터 | [create_phone_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L100) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [active_policy_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L12), [published_plan_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L23), [validate_reservation_slot](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L74), [operating_windows](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L34), [load_registered_floor_plan](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L15), [response](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L252), [existing_visit](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L205) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, request_key: string, contact_name: string, contact_phone: string, table_id: string, scheduled_start: string, party_size: integer |
| 성공 응답 | 201 ReservationState · 반환 객체/업무 헬퍼에 명시된 키 reservation_id, store_id, status, visit_id |
| 변경 SQL 및 컬럼 | reservations (id,store_id,recorded_by_account_id,policy_id,party_size,scheduled_start, scheduled_end,contact_name_snapshot,contact_phone_snapshot,status)<br>seat_allocations (id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)<br>reservation_events (id,reservation_id,actor_account_id,event_type,to_status,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:<br>if published_plan_id(conn, store_id, start) != plan_id: |
| 거래·잠금·재시도 관련 근거 | request_key, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | RESERVATION_CONTACT_REQUIRED, RESERVATION_REQUEST_KEY_CONFLICT, RESERVATIONS_UNAVAILABLE, RESERVATION_TIME_PASSED, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-booking-pages.tsx, apps/web/src/crm-dashboard.tsx, apps/web/src/crm-pos-pages.tsx, apps/web/src/crm-waiting.tsx, apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_store_isolated_integration.py, tests/test_customer_store_db_integration.py, tests/test_seat_lifecycle_flow.py, tests/test_store_onboarding.py, tests/test_store_operations.py, tests/test_store_operations_registration.py, tests/test_store_reservation_writes.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · expire_reservation_grace

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/reservations/{reservation_id}/grace-expire |
| 라우터 | [expire_reservation_grace](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L357) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L191), [expire_confirmed](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L259), [existing_visit](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L205), [reservation_transition](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L45), [response](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L252) |
| 입력 (경로 포함) | store_id: string, reservation_id: string, eatlog_session: string/null |
| 성공 응답 | 200 ReservationState · 반환 객체/업무 헬퍼에 명시된 키 status, reservation_id, store_id, visit_id |
| 변경 SQL 및 컬럼 | reservations (status)<br>reservation_events (id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at)<br>seat_allocations (status, is_blocking, released_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:<br>if row["status"] == ReservationStatus.GRACE_EXPIRED.value:<br>if row["status"] != ReservationStatus.CONFIRMED.value:<br>if existing_visit(conn, row["store_id"], row["id"]): |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, RESERVATION_NOT_FOUND, RESERVATION_STATE_CONFLICT, RESERVATION_GRACE_NOT_CONFIGURED, RESERVATION_GRACE_NOT_ELAPSED, RESERVATION_ALREADY_ADMITTED, RESERVATION_ALLOCATION_MISSING |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-booking-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · admit_reservation

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/reservations/{reservation_id}/admit |
| 라우터 | [admit_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L368) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L191), [confirmed_reservation_customer](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L213), [expire_confirmed](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L259), [existing_visit](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L205), [reservation_transition](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L45), [response](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L252), [published_plan_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L23), [load_registered_floor_plan](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L15), [admission_window_open](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L296), [operating_windows](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L34) |
| 입력 (경로 포함) | store_id: string, reservation_id: string, eatlog_session: string/null, table_id: string/null (선택) |
| 성공 응답 | 200 ReservationState · 반환 객체/업무 헬퍼에 명시된 키 status, reservation_id, store_id, visit_id |
| 변경 SQL 및 컬럼 | visits (id,store_id,reservation_id,party_size,entry_channel,arrived_at,status)<br>reservations (status)<br>reservation_events (id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at)<br>visit_customers (id,store_id,visit_id,store_customer_id,party_role, confirmed_by_account_id,account_id_at_confirmation,confirmed_at)<br>seat_allocations (id,store_id,resource_id,floor_plan_id,reservation_id,visit_id, starts_at,ends_at,occupied_at,status)<br>seat_allocations (visit_id, occupied_at, status)<br>store_customers (id,store_id,current_account_id,display_name,status)<br>seat_allocations (status, is_blocking, released_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == ReservationStatus.CONFIRMED.value and row["grace_deadline"] is not None and now >= row["grace_deadline"]:<br>if row["status"] == ReservationStatus.ADMITTED.value:<br>if row["status"] == ReservationStatus.CONFIRMED.value:<br>if row["status"] not in {ReservationStatus.CONFIRMED.value, ReservationStatus.GRACE_EXPIRED.value}:<br>if not admission_window_open(conn, store_id, now, end):<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:<br>if account_id is None and customer_id is None:<br>if customer is None or (account_id is not None and customer["current_account_id"] != account_id):<br>if account is None:<br>if customer["status"] != "active":<br>if row["status"] == ReservationStatus.GRACE_EXPIRED.value:<br>if row["status"] != ReservationStatus.CONFIRMED.value:<br>if existing_visit(conn, row["store_id"], row["id"]): |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | RESERVATION_NOT_STARTED, RESERVATION_GRACE_NOT_CONFIGURED, RESERVATION_GRACE_ELAPSED_RETRY, RESERVATION_STATE_CONFLICT, LATE_ADMISSION_TABLE_REQUIRED, RESERVATION_DURATION_NOT_CONFIGURED, STORE_NOT_OPEN_FOR_ADMISSION, TABLE_UNAVAILABLE, RESERVATION_ALLOCATION_MISSING, RESERVATION_SEAT_WINDOW_ENDED, RESERVATION_TABLE_MISMATCH, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, RESERVATION_NOT_FOUND, RESERVATION_CUSTOMER_IDENTITY_CONFLICT, RESERVATION_GRACE_NOT_ELAPSED, RESERVATION_ALREADY_ADMITTED |
| 프론트 경로/함수 참조 | apps/web/src/ai-chat-parts.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_write_integration.py, tests/test_ai_write_prepare.py, tests/test_ai_write_schemas.py, tests/test_store_reservation_writes.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · cancel_store_reservation

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/reservations/{reservation_id}/cancel |
| 라우터 | [cancel_store_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L470) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L191), [response](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L252), [existing_visit](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L205) |
| 입력 (경로 포함) | store_id: string, reservation_id: string, eatlog_session: string/null, reason: string |
| 성공 응답 | 200 ReservationState · 반환 객체/업무 헬퍼에 명시된 키 reservation_id, store_id, status, visit_id |
| 변경 SQL 및 컬럼 | seat_allocations (status, is_blocking, released_at)<br>reservations (status, cancelled_at)<br>reservation_events (id,reservation_id,actor_account_id,event_type,from_status,to_status,reason,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == "cancelled":<br>if row["status"] not in {"confirmed", "grace_expired"} or existing_visit(conn, store_id, reservation_id):<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | CANCELLATION_REASON_REQUIRED, RESERVATION_STATE_CONFLICT, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, RESERVATION_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-booking-pages.tsx, apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · confirm_reservation_no_show

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/reservations/{reservation_id}/no-show |
| 라우터 | [confirm_reservation_no_show](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L502) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_reservation](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L191), [reservation_transition](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L45), [response](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L252), [existing_visit](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L205), [expire_confirmed](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L259) |
| 입력 (경로 포함) | store_id: string, reservation_id: string, eatlog_session: string/null, reason: string |
| 성공 응답 | 200 ReservationState · 반환 객체/업무 헬퍼에 명시된 키 status, reservation_id, store_id, visit_id |
| 변경 SQL 및 컬럼 | seat_allocations (status, is_blocking, released_at)<br>reservations (status, no_show_assessed_at)<br>reservation_events (id,reservation_id,actor_account_id,event_type,from_status,to_status,reason,occurred_at)<br>reservations (status)<br>reservation_events (id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == ReservationStatus.NO_SHOW.value:<br>if row["status"] == ReservationStatus.CONFIRMED.value:<br>if row["status"] != ReservationStatus.GRACE_EXPIRED.value or existing_visit(conn, store_id, reservation_id):<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:<br>if row["status"] == ReservationStatus.GRACE_EXPIRED.value:<br>if row["status"] != ReservationStatus.CONFIRMED.value:<br>if existing_visit(conn, row["store_id"], row["id"]): |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | reservation_events |
| 오류 코드 | NO_SHOW_REASON_REQUIRED, RESERVATION_STATE_CONFLICT, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, RESERVATION_NOT_FOUND, RESERVATION_GRACE_NOT_CONFIGURED, RESERVATION_GRACE_NOT_ELAPSED, RESERVATION_ALREADY_ADMITTED, RESERVATION_ALLOCATION_MISSING |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-booking-pages.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · create_walk_in_waitlist

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/waitlist |
| 라우터 | [create_walk_in_waitlist](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L56) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [active_policy_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L12), [admission_window_open](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L296), [operating_windows](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L34) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, request_key: string, party_size: integer, contact_name: string/null (선택) |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 id, party_size, contact_snapshot, queue_number, status |
| 변경 SQL 및 컬럼 | waitlist_entries (id,store_id,policy_id,service_date,queue_number,party_size,contact_snapshot, status,is_active,registered_at)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,to_status,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if not policy["waitlist_enabled"] or not admission_window_open(conn, store_id, now, now + timedelta(microseconds=1)):<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True: |
| 거래·잠금·재시도 관련 근거 | request_key, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | WAITLIST_REQUEST_KEY_CONFLICT, WAITLIST_UNAVAILABLE, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | apps/web/src/customer-booking-flow.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_store_isolated_integration.py, tests/test_seat_lifecycle_flow.py, tests/test_store_operations.py, tests/test_store_operations_registration.py, tests/test_store_waitlist_calls.py, tests/customer/test_booking_storage.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · edit_waitlist_entry

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/waitlist/{entry_id} |
| 라우터 | [edit_waitlist_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L173) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L160), [blocking_allocation](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L266) |
| 입력 (경로 포함) | store_id: string, entry_id: string, eatlog_session: string/null, party_size: integer/null (선택), contact_name: string/null (선택) |
| 성공 응답 | 200 WaitlistChangeState · 반환 객체/업무 헬퍼에 명시된 키 entry_id, store_id, status, party_size, contact_snapshot, cancelled_at |
| 변경 SQL 및 컬럼 | waitlist_entries (party_size, contact_snapshot)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at,note) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] != "waiting" or not row["is_active"]:<br>if blocking_allocation(conn, store_id, entry_id) is not None:<br>if "contact_name" in request.model_fields_set and row["requested_by_account_id"] is not None:<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | WAITLIST_EDIT_NOT_ALLOWED, WAITLIST_ALLOCATION_ACTIVE, WAITLIST_APP_IDENTITY_FIXED, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, WAITLIST_ENTRY_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-waiting.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_operations.py, tests/test_store_operations_registration.py, tests/test_store_waitlist_calls.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · cancel_waitlist_entry

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/waitlist/{entry_id}/cancel |
| 라우터 | [cancel_waitlist_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L213) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L160), [blocking_allocation](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L266) |
| 입력 (경로 포함) | store_id: string, entry_id: string, eatlog_session: string/null, reason: string |
| 성공 응답 | 200 WaitlistChangeState · 반환 객체/업무 헬퍼에 명시된 키 entry_id, store_id, status, party_size, contact_snapshot, cancelled_at |
| 변경 SQL 및 컬럼 | waitlist_entries (status, is_active, cancelled_at)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at,note)<br>seat_allocations (status, is_blocking, released_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == "cancelled":<br>if row["status"] not in {"waiting", "called", "call_expired"}:<br>if row["status"] == "called" and allocation is None:<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | WAITLIST_CANCEL_REASON_REQUIRED, WAITLIST_CANCEL_NOT_ALLOWED, WAITLIST_ALREADY_ADMITTED, WAITLIST_ALLOCATION_MISSING, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, WAITLIST_ENTRY_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-waiting.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_store_waitlist_calls.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · call_waitlist_entry

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/waitlist/{entry_id}/call |
| 라우터 | [call_waitlist_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L324) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L160), [require_call_policy](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L285), [published_plan_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L23), [load_registered_floor_plan](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L15), [state](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L274), [blocking_allocation](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L266), [admission_window_open](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L296), [operating_windows](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L34), [require_waiting_turn](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L292), [choose_waiting_candidate](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L171), [seat_accepts_party](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L165), [waitlist_transition](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L79) |
| 입력 (경로 포함) | store_id: string, entry_id: string, eatlog_session: string/null, table_id: string |
| 성공 응답 | 200 CallState · 반환 객체/업무 헬퍼에 명시된 키 entry_id, store_id, status, called_at, call_expires_at, table_id |
| 변경 SQL 및 컬럼 | seat_allocations (id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status)<br>waitlist_entries (status, is_active, called_at)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == WaitlistStatus.CALLED.value:<br>if recalled and row["requested_by_account_id"] is None:<br>if not admission_window_open(conn, store_id, now, end):<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:<br>if row["status"] == WaitlistStatus.CALLED.value and row["called_at"] and grace is not None else None), |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | WAITLIST_CALL_EXPIRED_PENDING, WAITLIST_ALREADY_CALLED, WAITLIST_STATE_CONFLICT, WAITLIST_RECOVERY_APP_ONLY, WAITLIST_NEWER_ACTIVE_ENTRY, STORE_NOT_OPEN_FOR_CALL, TABLE_UNAVAILABLE, WAITLIST_ACTIVE_CONFLICT, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, WAITLIST_ENTRY_NOT_FOUND, WAITLIST_CALL_POLICY_INCOMPLETE, WAITLIST_TURN_NOT_READY |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-waiting.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_write_integration.py, tests/test_seat_lifecycle_flow.py, tests/test_store_waitlist_calls.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · expire_waitlist_call

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/waitlist/{entry_id}/call-expire |
| 라우터 | [expire_waitlist_call](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L408) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L160), [require_call_policy](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L285), [waitlist_transition](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L79), [blocking_allocation](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L266), [state](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L274) |
| 입력 (경로 포함) | store_id: string, entry_id: string, eatlog_session: string/null |
| 성공 응답 | 200 CallState · 반환 객체/업무 헬퍼에 명시된 키 entry_id, store_id, status, called_at, call_expires_at, table_id |
| 변경 SQL 및 컬럼 | seat_allocations (status, is_blocking, released_at)<br>waitlist_entries (status, is_active)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == WaitlistStatus.CALL_EXPIRED.value:<br>if row["status"] != WaitlistStatus.CALLED.value or row["called_at"] is None:<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:<br>if row["status"] == WaitlistStatus.CALLED.value and row["called_at"] and grace is not None else None), |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events |
| 오류 코드 | WAITLIST_STATE_CONFLICT, WAITLIST_CALL_GRACE_NOT_ELAPSED, WAITLIST_ALLOCATION_MISSING, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, WAITLIST_ENTRY_NOT_FOUND, WAITLIST_CALL_POLICY_INCOMPLETE |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-waiting.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · admit_waitlist_entry

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/waitlist/{entry_id}/admit |
| 라우터 | [admit_waitlist_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L446) |
| 업무 서비스 및 호출 경로 | [transaction](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L304), [authorize_manager](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L175), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [lock_entry](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L160), [require_call_policy](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L285), [blocking_allocation](../../apps/api/src/eatlog_api/domains/store_waitlist_calls.py#L266), [waitlist_transition](../../apps/api/src/eatlog_api/domains/store_crm_rules.py#L79) |
| 입력 (경로 포함) | store_id: string, entry_id: string, eatlog_session: string/null |
| 성공 응답 | 200 WaitlistAdmission · 반환 객체/업무 헬퍼에 명시된 키 entry_id, store_id, status, visit_id, table_id |
| 변경 SQL 및 컬럼 | visits (id,store_id,waitlist_entry_id,party_size,entry_channel,arrived_at,status)<br>seat_allocations (visit_id, occupied_at, ends_at, status)<br>waitlist_entries (status, is_active, admitted_at)<br>waitlist_events (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at)<br>visit_events (id,visit_id,actor_account_id,event_type,to_status,occurred_at)<br>visit_customers (id,store_id,visit_id,store_customer_id,party_role, confirmed_by_account_id,account_id_at_confirmation,confirmed_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner, reservations.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if row["status"] == WaitlistStatus.ADMITTED.value:<br>if row["status"] != WaitlistStatus.CALLED.value or not row["is_active"] or row["called_at"] is None:<br>if customer is None or (row["requested_by_account_id"] is not None<br>elif row["requested_by_account_id"] is not None:<br>if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | waitlist_events, visit_events |
| 오류 코드 | WAITLIST_ADMISSION_INCOMPLETE, WAITLIST_NOT_CALLED, WAITLIST_CALL_EXPIRED_PENDING, WAITLIST_ALLOCATION_MISSING, WAITLIST_ALLOCATION_WINDOW_CLOSED, WAITLIST_STATE_CONFLICT, WAITLIST_CUSTOMER_IDENTITY_CONFLICT, TABLE_UNAVAILABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, WAITLIST_ENTRY_NOT_FOUND, WAITLIST_CALL_POLICY_INCOMPLETE |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-waiting.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_ai_write_integration.py, tests/test_seat_lifecycle_flow.py, tests/test_store_waitlist_calls.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · seat_walk_in

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/walk-in |
| 라우터 | [seat_walk_in](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L275) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [published_plan_id](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L23), [load_registered_floor_plan](../../apps/api/src/eatlog_api/domains/booking/booking_storage.py#L15), [visit_state](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L108), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [operating_windows](../../apps/api/src/eatlog_api/domains/booking/booking_schedule.py#L34) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, source_key: string, table_id: string, party_size: integer, verified_store_customer_id: string/null (선택) |
| 성공 응답 | 201 VisitState · 반환 객체/업무 헬퍼에 명시된 키 visit_id, store_id, status, table_id, verified_store_customer_id |
| 변경 SQL 및 컬럼 | visits (id,store_id,party_size,entry_channel,source_key,arrived_at,status)<br>seat_allocations (id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,occupied_at,status)<br>visit_events (id,visit_id,actor_account_id,event_type,to_status,occurred_at)<br>visit_customers (id,store_id,visit_id,store_customer_id,party_role, confirmed_by_account_id,account_id_at_confirmation,confirmed_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 seating.manage |
| 소유권·상태·중복 조건 (소스 발췌) | 직접 근거 미확인 |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | visit_events |
| 오류 코드 | WALK_IN_SOURCE_KEY_CONFLICT, STORE_NOT_OPEN_FOR_SEATING, TABLE_UNAVAILABLE, STORE_CUSTOMER_NOT_VERIFIED, VISIT_ALLOCATION_MISSING |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_memberships.py, tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · depart_visit

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/{visit_id}/depart |
| 라우터 | [depart_visit](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L376) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [visit_for_store](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L99), [complete_visit](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L351), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [visit_state](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L108) |
| 입력 (경로 포함) | store_id: string, visit_id: string, eatlog_session: string/null |
| 성공 응답 | 200 VisitState · 반환 객체/업무 헬퍼에 명시된 키 status, completed_at, visit_id, store_id, table_id, verified_store_customer_id |
| 변경 SQL 및 컬럼 | visits (status, completed_at)<br>visit_events (id,visit_id,actor_account_id,event_type,from_status,to_status,occurred_at)<br>seat_allocations (is_blocking, status, released_at, ends_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 seating.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if visit["status"] != "arrived": |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | visit_events |
| 오류 코드 | TABLE_UNAVAILABLE, VISIT_NOT_FOUND, VISIT_STATE_CONFLICT, VISIT_ALLOCATION_MISSING |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_onboarding.py, tests/test_store_reservation_writes.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · create_order

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/{visit_id}/orders |
| 라우터 | [create_order](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L418) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [visit_for_store](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L99), [priced_menu_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L128), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [insert_order_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L148) |
| 입력 (경로 포함) | store_id: string, visit_id: string, eatlog_session: string/null, source_key: string, items: array[OrderItemRequest] |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 order_id, visit_id, net_amount, currency |
| 변경 SQL 및 컬럼 | sales_orders (id,store_id,visit_id,origin,source_key,ordered_at,status,currency, gross_amount,discount_amount,net_amount)<br>sales_order_items (id,store_id,visit_id,order_id,menu_item_id,name_snapshot,quantity,unit_price, discount_amount,line_amount,status) |
| 인증·권한 | 의존성 current_account · 역할/권한 pos.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if visit["status"] != "arrived": |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | ORDER_SOURCE_KEY_CONFLICT, VISIT_STATE_CONFLICT, TABLE_UNAVAILABLE, VISIT_NOT_FOUND, MENU_ITEM_UNAVAILABLE, ORDER_CURRENCY_MISMATCH, ORDER_TOTAL_INVALID |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_memberships.py, tests/test_store_onboarding.py, tests/test_store_reservation_writes.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · update_order

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id} |
| 라우터 | [update_order](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L457) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [visit_for_store](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L99), [change_fingerprint](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L201), [existing_change](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L208), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [priced_menu_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L128), [order_snapshot](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L160), [insert_order_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L148), [save_order_change](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L224) |
| 입력 (경로 포함) | store_id: string, visit_id: string, order_id: string, eatlog_session: string/null, source_key: string, items: array[OrderItemRequest] |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 event_type, items, order_id, visit_id, status, currency, gross_amount, discount_amount, net_amount, item_customer_attributions |
| 변경 SQL 및 컬럼 | item_customer_attributions 행 삭제<br>sales_order_items 행 삭제<br>sales_orders (currency, gross_amount, discount_amount, net_amount)<br>sales_order_items (id,store_id,visit_id,order_id,menu_item_id,name_snapshot,quantity,unit_price, discount_amount,line_amount,status)<br>sales_order_events (id,store_id,order_id,actor_account_id,event_type,source_key, request_fingerprint,before_snapshot,after_snapshot,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 pos.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if order["origin"] != "virtual_pos" or order["status"] != "placed":<br>if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s LIMIT 1", |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | sales_order_events |
| 오류 코드 | ORDER_NOT_FOUND, ORDER_CHANGE_NOT_ALLOWED, ORDER_HAS_PAYMENT, TABLE_UNAVAILABLE, VISIT_NOT_FOUND, ORDER_CHANGE_SOURCE_KEY_CONFLICT, MENU_ITEM_UNAVAILABLE, ORDER_CURRENCY_MISMATCH, ORDER_TOTAL_INVALID |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_memberships.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · append_order_items

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items |
| 라우터 | [append_order_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L499) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [visit_for_store](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L99), [existing_change](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L208), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [priced_menu_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L128), [order_snapshot](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L160), [insert_order_items](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L148), [save_order_change](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L224), [change_fingerprint](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L201) |
| 입력 (경로 포함) | store_id: string, visit_id: string, order_id: string, eatlog_session: string/null, source_key: string, items: array[OrderItemRequest] |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 order_id, visit_id, status, currency, gross_amount, discount_amount, net_amount, items, item_customer_attributions, event_type |
| 변경 SQL 및 컬럼 | sales_orders (gross_amount, net_amount)<br>sales_order_items (id,store_id,visit_id,order_id,menu_item_id,name_snapshot,quantity,unit_price, discount_amount,line_amount,status)<br>sales_order_events (id,store_id,order_id,actor_account_id,event_type,source_key, request_fingerprint,before_snapshot,after_snapshot,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 pos.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if visit["status"] != "arrived" or order["origin"] != "virtual_pos" or order["status"] != "placed":<br>if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s LIMIT 1", |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | sales_order_events |
| 오류 코드 | ORDER_NOT_FOUND, ORDER_CHANGE_SOURCE_KEY_CONFLICT, ORDER_CHANGE_NOT_ALLOWED, ORDER_HAS_PAYMENT, ORDER_CURRENCY_MISMATCH, ORDER_TOTAL_INVALID, TABLE_UNAVAILABLE, VISIT_NOT_FOUND, MENU_ITEM_UNAVAILABLE |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · cancel_order

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel |
| 라우터 | [cancel_order](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L546) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [visit_for_store](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L99), [change_fingerprint](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L201), [existing_change](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L208), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [order_snapshot](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L160), [save_order_change](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L224) |
| 입력 (경로 포함) | store_id: string, visit_id: string, order_id: string, eatlog_session: string/null, source_key: string |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 event_type, items, order_id, visit_id, status, currency, gross_amount, discount_amount, net_amount, item_customer_attributions |
| 변경 SQL 및 컬럼 | sales_orders (status)<br>sales_order_items (status)<br>sales_order_events (id,store_id,order_id,actor_account_id,event_type,source_key, request_fingerprint,before_snapshot,after_snapshot,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 pos.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if order["origin"] != "virtual_pos" or order["status"] != "placed":<br>if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s LIMIT 1", |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | sales_order_events |
| 오류 코드 | ORDER_NOT_FOUND, ORDER_CHANGE_NOT_ALLOWED, ORDER_HAS_PAYMENT, TABLE_UNAVAILABLE, VISIT_NOT_FOUND, ORDER_CHANGE_SOURCE_KEY_CONFLICT |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · record_payment

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments |
| 라우터 | [record_payment](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L579) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [visit_for_store](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L99), [member_for_participant](../../apps/api/src/eatlog_api/domains/membership_benefits.py#L13), [planned_discount](../../apps/api/src/eatlog_api/domains/membership_benefits.py#L31), [conflict](../../apps/api/src/eatlog_api/domains/membership_benefits.py#L9), [points_balance](../../apps/api/src/eatlog_api/domains/membership_benefits.py#L24), [apply_payment_benefits](../../apps/api/src/eatlog_api/domains/membership_benefits.py#L60), [conflict](../../apps/api/src/eatlog_api/domains/store_reservation_writes.py#L171), [complete_visit](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L351) |
| 입력 (경로 포함) | store_id: string, visit_id: string, order_id: string, eatlog_session: string/null, source_key: string, amount: number/string, method_code: string, visit_customer_id: string/null (선택), points_to_use: integer (선택), coupon_id: string/null (선택) |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 payment_id, order_id, visit_id, visit_customer_id, visit_completed, discount_amount, remaining_amount, status, completed_at |
| 변경 SQL 및 컬럼 | payments (id,store_id,order_id,source_key,amount,currency,method_code,status,paid_at)<br>sales_orders (discount_amount, net_amount)<br>payment_customer_attributions (payment_id,order_id,store_id,visit_id,visit_customer_id, confirmed_by_account_id,confirmed_at)<br>sales_orders (status)<br>payment_benefits (payment_id,store_id,membership_id,coupon_id,coupon_discount,points_spent,points_earned)<br>points_ledger (id,store_id,membership_id,payment_id,event_type,points_delta,occurred_at)<br>issued_coupons (status, used_payment_id)<br>visits (status, completed_at)<br>visit_events (id,visit_id,actor_account_id,event_type,from_status,to_status,occurred_at)<br>seat_allocations (is_blocking, status, released_at, ends_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 pos.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if order["status"] == "cancelled":<br>if unfinished is None and visit["status"] == "arrived":<br>if points_spent > points_balance(conn, store_id, member["id"]):<br>if coupon is None or coupon["status"] != "available" or coupon["expires_at"] <= now:<br>if visit["status"] != "arrived": |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | points_ledger, visit_events |
| 오류 코드 | ORDER_NOT_FOUND, PAYMENT_SOURCE_KEY_CONFLICT, ORDER_CANCELLED, PAYMENT_CUSTOMER_NOT_ON_VISIT, ORDER_BENEFIT_ALREADY_APPLIED, PAYMENT_EXCEEDS_ORDER, TABLE_UNAVAILABLE, VISIT_NOT_FOUND, MEMBERSHIP_REQUIRED_FOR_BENEFIT, BENEFIT_KRW_ONLY, BENEFITS_CANNOT_STACK, INSUFFICIENT_POINTS, POINTS_EXCEED_PAYMENT_LIMIT, COUPON_UNAVAILABLE, COUPON_MINIMUM_NOT_MET, VISIT_STATE_CONFLICT, VISIT_ALLOCATION_MISSING |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_memberships.py |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · refund_payment

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds |
| 라우터 | [refund_payment](../../apps/api/src/eatlog_api/domains/pos_refunds.py#L29) |
| 업무 서비스 및 호출 경로 | [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [apply_refund_benefits](../../apps/api/src/eatlog_api/domains/membership_benefits.py#L98), [conflict](../../apps/api/src/eatlog_api/domains/pos_refunds.py#L25) |
| 입력 (경로 포함) | store_id: string, visit_id: string, order_id: string, payment_id: string, eatlog_session: string/null, source_key: string, amount: number/string, reason: string |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 refund_id, payment_id, amount, currency, occurred_at |
| 변경 SQL 및 컬럼 | payment_adjustments (id,store_id,payment_id,source_key,kind,amount,reason,occurred_at,recorded_by_account_id)<br>issued_coupons (status, used_payment_id)<br>points_ledger (id,store_id,membership_id,adjustment_id,event_type,points_delta,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 pos.manage |
| 소유권·상태·중복 조건 (소스 발췌) | if payment["status"] != "paid": |
| 거래·잠금·재시도 관련 근거 | source_key, FOR UPDATE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | payment_adjustments, points_ledger |
| 오류 코드 | REFUND_REASON_REQUIRED, PAYMENT_NOT_FOUND, REFUND_SOURCE_KEY_CONFLICT, PAYMENT_NOT_PAID, REFUND_EXCEEDS_PAYMENT, TABLE_UNAVAILABLE |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_seat_lifecycle_flow.py, tests/test_store_memberships.py |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · register_member

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/memberships |
| 라우터 | [register_member](../../apps/api/src/eatlog_api/domains/store_memberships.py#L79) |
| 업무 서비스 및 호출 경로 | [normalized_phone](../../apps/api/src/eatlog_api/domains/store_memberships.py#L41), [phone_hash](../../apps/api/src/eatlog_api/domains/store_memberships.py#L55), [phone_key](../../apps/api/src/eatlog_api/domains/store_memberships.py#L48), [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [public_member](../../apps/api/src/eatlog_api/domains/store_memberships.py#L59) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, name: string, phone: string, store_customer_id: string/null (선택), customer_confirmed: boolean |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 welcome_coupon_id, membership_id, store_customer_id, name, status, joined_at, points_balance, available_coupons |
| 변경 SQL 및 컬럼 | store_memberships (id,store_id,store_customer_id,phone_lookup_hash,joined_at,registered_by_account_id)<br>issued_coupons (id,store_id,membership_id,kind,status,issued_at,expires_at)<br>membership_events (id,store_id,membership_id,actor_account_id,event_type,details,occurred_at)<br>store_customers (display_name, phone_cipher, phone_lookup_hash, phone_verified_at, status)<br>store_customers (id,store_id,display_name,phone_cipher,phone_lookup_hash,phone_verified_at,status) |
| 인증·권한 | 의존성 current_account · 역할/권한 crm.memberships.write |
| 소유권·상태·중복 조건 (소스 발췌) | if conn.execute("SELECT 1 FROM store_memberships WHERE store_id=%s AND store_customer_id=%s",<br>if len(key) < 32: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | membership_events |
| 오류 코드 | CUSTOMER_CONFIRMATION_REQUIRED, MEMBER_NAME_REQUIRED, MEMBER_PHONE_ALREADY_REGISTERED, STORE_CUSTOMER_NOT_FOUND, STORE_CUSTOMER_PHONE_CONFLICT, CUSTOMER_ALREADY_MEMBER, INVALID_MOBILE_PHONE, EATLOG_PERSON_KEY_SECRET, PERSON_KEY_SECRET_NOT_CONFIGURED, TABLE_UNAVAILABLE, MEMBERSHIP_NOT_FOUND |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_store_memberships.py |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · correct_member

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/memberships/{member_id} |
| 라우터 | [correct_member](../../apps/api/src/eatlog_api/domains/store_memberships.py#L165) |
| 업무 서비스 및 호출 경로 | [normalized_phone](../../apps/api/src/eatlog_api/domains/store_memberships.py#L41), [phone_hash](../../apps/api/src/eatlog_api/domains/store_memberships.py#L55), [phone_key](../../apps/api/src/eatlog_api/domains/store_memberships.py#L48), [operation](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L87), [public_member](../../apps/api/src/eatlog_api/domains/store_memberships.py#L59) |
| 입력 (경로 포함) | store_id: string, member_id: string, eatlog_session: string/null, name: string, phone: string, customer_confirmed: boolean |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 membership_id, store_customer_id, name, status, joined_at, points_balance, available_coupons |
| 변경 SQL 및 컬럼 | store_customers (display_name, phone_cipher, phone_lookup_hash, phone_verified_at)<br>store_memberships (phone_lookup_hash, updated_at)<br>membership_events (id,store_id,membership_id,actor_account_id,event_type,details,occurred_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 crm.memberships.write |
| 소유권·상태·중복 조건 (소스 발췌) | if len(key) < 32: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, conn.transaction, auth.connection, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | membership_events |
| 오류 코드 | CUSTOMER_CONFIRMATION_REQUIRED, MEMBER_NAME_REQUIRED, MEMBERSHIP_NOT_FOUND, MEMBER_PHONE_ALREADY_REGISTERED, INVALID_MOBILE_PHONE, EATLOG_PERSON_KEY_SECRET, PERSON_KEY_SECRET_NOT_CONFIGURED, TABLE_UNAVAILABLE |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | tests/test_store_memberships.py |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · register_store

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores |
| 라우터 | [register_store](../../apps/api/src/eatlog_api/domains/store_onboarding.py#L36) |
| 업무 서비스 및 호출 경로 | 라우터 본문에서 직접 처리 |
| 입력 (경로 포함) | Idempotency-Key: string, eatlog_session: string/null, name: string, address: string |
| 성공 응답 | 201 RegisteredStore · 반환 객체/업무 헬퍼에 명시된 키 store_id, name, role_code |
| 변경 SQL 및 컬럼 | stores (id,name,address,timezone,status,is_published)<br>store_staff (id,store_id,account_id,role_code,status)<br>store_registration_requests (account_id,request_key,request_hash,store_id) |
| 인증·권한 | 의존성 current_account · 역할/권한 owner |
| 소유권·상태·중복 조건 (소스 발췌) | if not key: |
| 거래·잠금·재시도 관련 근거 | request_key, FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | INVALID_REQUEST, ACCOUNT_INACTIVE, IDEMPOTENCY_CONFLICT, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | 직접 근거 미확인 |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · update_settings

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/settings |
| 라우터 | [update_settings](../../apps/api/src/eatlog_api/domains/store_settings.py#L103) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [read_settings](../../apps/api/src/eatlog_api/domains/store_settings.py#L53) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, name: string/null (선택), address: string/null (선택), timezone: string/null (선택) |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 store_id, name, address, timezone, is_published, role_code, setup_progress |
| 변경 SQL 및 컬럼 | stores (PATCH 본문의 검증된 변경 필드만) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | STORE_TIMEZONE_LOCKED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | apps/web/src/store-settings-client.ts |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · replace_weekly_hours

| 항목 | 확인 내용 |
|---|---|
| API | PUT /stores/{store_id}/settings/hours |
| 라우터 | [replace_weekly_hours](../../apps/api/src/eatlog_api/domains/store_hours.py#L144) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [publication_guard_snapshot](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L83), [evaluate_publication_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L16), [preserve_published_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L88), [read_hours](../../apps/api/src/eatlog_api/domains/store_hours.py#L104) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, periods: array[WeeklyPeriod] |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 store_id, is_published, ready, missing, checks, evaluated_at, periods, exceptions |
| 변경 SQL 및 컬럼 | operating_hours 행 삭제<br>operating_hours (id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, PUBLISHED_STORE_REQUIRES_SETTINGS |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · put_exception

| 항목 | 확인 내용 |
|---|---|
| API | PUT /stores/{store_id}/settings/hours/exceptions/{service_date} |
| 라우터 | [put_exception](../../apps/api/src/eatlog_api/domains/store_hours.py#L166) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [read_hours](../../apps/api/src/eatlog_api/domains/store_hours.py#L104) |
| 입력 (경로 포함) | store_id: string, service_date: string, eatlog_session: string/null, is_closed: boolean, starts_at: string/null (선택), ends_at: string/null (선택), note: string/null (선택) |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 store_id, periods, exceptions |
| 변경 SQL 및 컬럼 | operating_exceptions 행 삭제<br>operating_exceptions (id,store_id,service_date,is_closed,starts_at,ends_at,note) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · delete_exception

| 항목 | 확인 내용 |
|---|---|
| API | DELETE /stores/{store_id}/settings/hours/exceptions/{service_date} |
| 라우터 | [delete_exception](../../apps/api/src/eatlog_api/domains/store_hours.py#L186) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70) |
| 입력 (경로 포함) | store_id: string, service_date: string, eatlog_session: string/null |
| 성공 응답 | 204 object |
| 변경 SQL 및 컬럼 | operating_exceptions 행 삭제 |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | HOURS_EXCEPTION_NOT_FOUND, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · create_table

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/tables |
| 라우터 | [create_table](../../apps/api/src/eatlog_api/domains/store_layout.py#L160) |
| 업무 서비스 및 호출 경로 | [lock_store](../../apps/api/src/eatlog_api/domains/store_layout.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [table_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L104), [fail](../../apps/api/src/eatlog_api/domains/store_layout.py#L21) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, label: string, min_capacity: integer, max_capacity: integer |
| 성공 응답 | 201 object |
| 변경 SQL 및 컬럼 | seating_resources (id,store_id,resource_kind,label,min_capacity,max_capacity) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, UniqueViolation, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | TABLE_LABEL_EXISTS, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, TABLE_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · update_table

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/settings/tables/{table_id} |
| 라우터 | [update_table](../../apps/api/src/eatlog_api/domains/store_layout.py#L179) |
| 업무 서비스 및 호출 경로 | [lock_store](../../apps/api/src/eatlog_api/domains/store_layout.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [table_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L104), [fail](../../apps/api/src/eatlog_api/domains/store_layout.py#L21), [publication_guard_snapshot](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L83), [evaluate_publication_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L16), [preserve_published_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L88), [has_blocking_allocation](../../apps/api/src/eatlog_api/domains/store_layout.py#L134) |
| 입력 (경로 포함) | store_id: string, table_id: string, eatlog_session: string/null, label: string/null (선택), min_capacity: integer/null (선택), max_capacity: integer/null (선택), is_active: boolean/null (선택) |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 store_id, is_published, ready, missing, checks, evaluated_at |
| 변경 SQL 및 컬럼 | seating_resources (PATCH 본문의 검증된 변경 필드만) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if any(next_row[key] != old[key] for key in ("min_capacity", "max_capacity", "is_active")):<br>if has_blocking_allocation(conn, store_id, table_id):<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, UniqueViolation, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | INVALID_CAPACITY, TABLE_HAS_ACTIVE_ALLOCATION, TABLE_LABEL_EXISTS, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, TABLE_NOT_FOUND, PUBLISHED_STORE_REQUIRES_SETTINGS |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · create_draft

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/floor-plans/drafts |
| 라우터 | [create_draft](../../apps/api/src/eatlog_api/domains/store_layout.py#L216) |
| 업무 서비스 및 호출 경로 | [lock_store](../../apps/api/src/eatlog_api/domains/store_layout.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [plan_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L115), [fail](../../apps/api/src/eatlog_api/domains/store_layout.py#L21) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, canvas_width: integer, canvas_height: integer |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 placements |
| 변경 SQL 및 컬럼 | floor_plan_versions (id,store_id,version,status,canvas_width,canvas_height) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | FLOOR_PLAN_DRAFT_EXISTS, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, FLOOR_PLAN_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · resize_draft

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/settings/floor-plans/{plan_id} |
| 라우터 | [resize_draft](../../apps/api/src/eatlog_api/domains/store_layout.py#L240) |
| 업무 서비스 및 호출 경로 | [lock_store](../../apps/api/src/eatlog_api/domains/store_layout.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [plan_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L115), [fail](../../apps/api/src/eatlog_api/domains/store_layout.py#L21) |
| 입력 (경로 포함) | store_id: string, plan_id: string, eatlog_session: string/null, canvas_width: integer, canvas_height: integer |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 placements |
| 변경 SQL 및 컬럼 | floor_plan_versions (canvas_width, canvas_height) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if plan["status"] != "draft":<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | FLOOR_PLAN_NOT_DRAFT, PLACEMENT_OUT_OF_BOUNDS, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, FLOOR_PLAN_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · replace_placements

| 항목 | 확인 내용 |
|---|---|
| API | PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements |
| 라우터 | [replace_placements](../../apps/api/src/eatlog_api/domains/store_layout.py#L260) |
| 업무 서비스 및 호출 경로 | [lock_store](../../apps/api/src/eatlog_api/domains/store_layout.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [plan_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L115), [fail](../../apps/api/src/eatlog_api/domains/store_layout.py#L21), [table_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L104) |
| 입력 (경로 포함) | store_id: string, plan_id: string, eatlog_session: string/null, placements: array[Placement] |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 placements |
| 변경 SQL 및 컬럼 | floor_plan_placements 행 삭제<br>floor_plan_placements (id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if plan["status"] != "draft":<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | FLOOR_PLAN_NOT_DRAFT, TABLE_INACTIVE, PLACEMENT_OUT_OF_BOUNDS, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, FLOOR_PLAN_NOT_FOUND, TABLE_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · publish_plan

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish |
| 라우터 | [publish_plan](../../apps/api/src/eatlog_api/domains/store_layout.py#L290) |
| 업무 서비스 및 호출 경로 | [lock_store](../../apps/api/src/eatlog_api/domains/store_layout.py#L25), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [plan_row](../../apps/api/src/eatlog_api/domains/store_layout.py#L115), [fail](../../apps/api/src/eatlog_api/domains/store_layout.py#L21), [has_blocking_allocation](../../apps/api/src/eatlog_api/domains/store_layout.py#L134) |
| 입력 (경로 포함) | store_id: string, plan_id: string, eatlog_session: string/null |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 placements |
| 변경 SQL 및 컬럼 | floor_plan_versions (effective_to)<br>floor_plan_versions (status, effective_from) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if plan["status"] != "draft":<br>if has_blocking_allocation(conn, store_id):<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | FLOOR_PLAN_NOT_DRAFT, FLOOR_PLAN_EMPTY, FLOOR_PLAN_HAS_ACTIVE_ALLOCATION, FLOOR_PLAN_SCHEDULED, FLOOR_PLAN_HAS_INACTIVE_TABLE, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, FLOOR_PLAN_NOT_FOUND |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · create_menu_item

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/menu |
| 라우터 | [create_menu_item](../../apps/api/src/eatlog_api/domains/store_menu.py#L130) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [require_image](../../apps/api/src/eatlog_api/domains/store_menu.py#L92), [retain_image](../../apps/api/src/eatlog_api/domains/store_menu.py#L105), [read_menu](../../apps/api/src/eatlog_api/domains/store_menu.py#L76) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, name: string, description: string/null (선택), current_price: number/string, currency: string (선택), image_asset_id: string/null (선택) |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 image_url |
| 변경 SQL 및 컬럼 | menu_items (id,store_id,name,description,current_price,currency,is_active,image_asset_id)<br>media_assets (expires_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, MENU_IMAGE_UNAVAILABLE, MENU_ITEM_NOT_FOUND |
| 프론트 경로/함수 참조 | apps/web/src/store-settings-client.ts |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · update_menu_item

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/settings/menu/{menu_item_id} |
| 라우터 | [update_menu_item](../../apps/api/src/eatlog_api/domains/store_menu.py#L151) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [read_menu](../../apps/api/src/eatlog_api/domains/store_menu.py#L76), [publication_guard_snapshot](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L83), [evaluate_publication_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L16), [preserve_published_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L88), [require_image](../../apps/api/src/eatlog_api/domains/store_menu.py#L92), [retain_image](../../apps/api/src/eatlog_api/domains/store_menu.py#L105) |
| 입력 (경로 포함) | store_id: string, menu_item_id: string, eatlog_session: string/null, name: string/null (선택), description: string/null (선택), current_price: number/string/null (선택), currency: string/null (선택), is_active: boolean/null (선택), image_asset_id: string/null (선택) |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 image_url, store_id, is_published, ready, missing, checks, evaluated_at |
| 변경 SQL 및 컬럼 | media_assets (expires_at)<br>menu_items (PATCH 본문의 검증된 변경 필드만) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, MENU_ITEM_NOT_FOUND, PUBLISHED_STORE_REQUIRES_SETTINGS, MENU_IMAGE_UNAVAILABLE |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · delete_menu_item

| 항목 | 확인 내용 |
|---|---|
| API | DELETE /stores/{store_id}/settings/menu/{menu_item_id} |
| 라우터 | [delete_menu_item](../../apps/api/src/eatlog_api/domains/store_menu.py#L175) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [read_menu](../../apps/api/src/eatlog_api/domains/store_menu.py#L76), [publication_guard_snapshot](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L83), [evaluate_publication_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L16), [preserve_published_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L88), [remove_asset_files](../../apps/api/src/eatlog_api/domains/store_media.py#L32), [media_root](../../apps/api/src/eatlog_api/domains/store_media.py#L27) |
| 입력 (경로 포함) | store_id: string, menu_item_id: string, eatlog_session: string/null |
| 성공 응답 | 204 object · 반환 객체/업무 헬퍼에 명시된 키 image_url, store_id, is_published, ready, missing, checks, evaluated_at |
| 변경 SQL 및 컬럼 | sales_order_items (menu_item_id)<br>menu_items 행 삭제<br>media_assets 행 삭제 |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, MENU_ITEM_NOT_FOUND, PUBLISHED_STORE_REQUIRES_SETTINGS, EATLOG_MEDIA_ROOT |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · publish_policy

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/policies |
| 라우터 | [publish_policy](../../apps/api/src/eatlog_api/domains/store_policies.py#L82) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [publication_response](../../apps/api/src/eatlog_api/domains/store_policies.py#L68), [list_policies](../../apps/api/src/eatlog_api/domains/store_policies.py#L54) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null, request_key: string, activation: string, effective_from: string/null (선택), reservation_enabled: boolean, waitlist_enabled: boolean, confirmation_mode: string, booking_unit: string, slot_minutes: integer/null (선택), occupancy_minutes: integer/null (선택), no_show_grace_minutes: integer/null (선택), waitlist_call_grace_minutes: integer/null (선택) |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 published_policy, store_id, current_policy, pending_policy, versions |
| 변경 SQL 및 컬럼 | operating_policies (id,store_id,version,reservation_enabled,waitlist_enabled, confirmation_mode,booking_unit,slot_minutes,occupancy_minutes, no_show_grace_minutes,waitlist_call_grace_minutes,cancellation_rule, effective_from,publish_request_key,publish_request_digest)<br>operating_policies (effective_to) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if any(row["effective_from"] > now for row in versions):<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True:<br>if row["publish_request_key"] == request_key) |
| 거래·잠금·재시도 관련 근거 | request_key, FOR UPDATE, FOR SHARE, conn.transaction, auth.connection, UniqueViolation, ExclusionViolation, pg_advisory |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | POLICY_REQUEST_KEY_CONFLICT, POLICY_EFFECTIVE_TIME_PAST, POLICY_PENDING_EXISTS, POLICY_EFFECTIVE_GAP, POLICY_VERSION_CONFLICT, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · publish_store

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/publication |
| 라우터 | [publish_store](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L108) |
| 업무 서비스 및 호출 경로 | [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [evaluate_publication_readiness](../../apps/api/src/eatlog_api/domains/store_publication_readiness.py#L16) |
| 입력 (경로 포함) | store_id: string, eatlog_session: string/null |
| 성공 응답 | 200 object · 반환 객체/업무 헬퍼에 명시된 키 store_id, is_published, ready, missing, checks, evaluated_at |
| 변경 SQL 및 컬럼 | stores (is_published)<br>store_publication_events (id,store_id,actor_account_id,previous_is_published,new_is_published) |
| 인증·권한 | 의존성 current_account · 역할/권한 stores.settings.manage, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner":<br>if state["is_published"]:<br>if not state["ready"]:<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection, pg_advisory |
| 감사·이력 SQL | store_publication_events |
| 오류 코드 | STORE_ACCESS_DENIED, STORE_PUBLICATION_NOT_READY, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE |
| 프론트 경로/함수 참조 | 상대 경로/동일 자원 화면 apps/web/src/crm-store-settings.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · upload_menu_image

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/settings/menu-images |
| 라우터 | [upload_menu_image](../../apps/api/src/eatlog_api/domains/store_media.py#L108) |
| 업무 서비스 및 호출 경로 | 라우터 본문에서 직접 처리 · convert_image → persist_image (asyncio.to_thread) |
| 입력 (경로 포함) | 필수 이미지 바이너리 본문 및 지원 Content-Type, store_id: string, X-File-Name: string/null, eatlog_session: string/null |
| 성공 응답 | 201 object · 반환 객체/업무 헬퍼에 명시된 키 asset_id, preview_url |
| 변경 SQL 및 컬럼 | media_assets (id,owner_account_id,store_id,storage_key,mime_type,byte_size, original_name,status,expires_at) · 이미지 파일 원본/썸네일 저장 |
| 인증·권한 | 의존성 current_account · 역할/권한 라우터 및 호출 경로 참조 |
| 소유권·상태·중복 조건 (소스 발췌) | 직접 근거 미확인 |
| 거래·잠금·재시도 관련 근거 | 직접 근거 미확인 |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | UNSUPPORTED_IMAGE_TYPE, IMAGE_TOO_LARGE, INVALID_IMAGE |
| 프론트 경로/함수 참조 | apps/web/src/store-settings-client.ts |
| 테스트 경로/함수 참조 (정적) | tests/test_store_onboarding.py |
| 연결 등급 및 선행 작업 | D · 금전·신원·파일·공개 전환 또는 불이익 확정. 기존 담당 화면에서 처리 |

### 매장 · create_note

| 항목 | 확인 내용 |
|---|---|
| API | POST /stores/{store_id}/crm/customers/{customer_id}/notes |
| 라우터 | [create_note](../../apps/api/src/eatlog_api/domains/store_crm.py#L438) |
| 업무 서비스 및 호출 경로 | [clean_body](../../apps/api/src/eatlog_api/domains/store_crm.py#L34), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [require_customer](../../apps/api/src/eatlog_api/domains/store_crm.py#L23) |
| 입력 (경로 포함) | store_id: string, customer_id: string, eatlog_session: string/null, body: string |
| 성공 응답 | 201 object |
| 변경 SQL 및 컬럼 | customer_notes (id,store_id,store_customer_id,author_account_id,body) |
| 인증·권한 | 의존성 current_account · 역할/권한 crm.notes.write, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | NOTE_BODY_REQUIRED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, STORE_CUSTOMER_NOT_FOUND |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |

### 매장 · update_note

| 항목 | 확인 내용 |
|---|---|
| API | PATCH /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id} |
| 라우터 | [update_note](../../apps/api/src/eatlog_api/domains/store_crm.py#L458) |
| 업무 서비스 및 호출 경로 | [clean_body](../../apps/api/src/eatlog_api/domains/store_crm.py#L34), [authorize](../../apps/api/src/eatlog_api/domains/store_visit_writes.py#L70), [require_customer](../../apps/api/src/eatlog_api/domains/store_crm.py#L23) |
| 입력 (경로 포함) | store_id: string, customer_id: string, note_id: string, eatlog_session: string/null, body: string |
| 성공 응답 | 200 object |
| 변경 SQL 및 컬럼 | customer_notes (body, updated_at) |
| 인증·권한 | 의존성 current_account · 역할/권한 crm.notes.write, owner |
| 소유권·상태·중복 조건 (소스 발췌) | if staff["role_code"] != "owner" and note["author_account_id"] != account["id"]:<br>if staff["role_code"] != "owner" and permissions.get(permission) is not True: |
| 거래·잠금·재시도 관련 근거 | FOR UPDATE, FOR SHARE, conn.transaction, auth.connection |
| 감사·이력 SQL | 직접 근거 미확인 |
| 오류 코드 | NOTE_NOT_FOUND, NOTE_EDIT_DENIED, NOTE_BODY_REQUIRED, DATABASE_NOT_CONFIGURED, DATABASE_UNAVAILABLE, STORE_ACCESS_DENIED, STORE_CUSTOMER_NOT_FOUND |
| 프론트 경로/함수 참조 | apps/web/src/crm-pos-pages.tsx |
| 테스트 경로/함수 참조 (정적) | 직접 근거 미확인 |
| 연결 등급 및 선행 작업 | B · 승인 대상·변경값 고정 및 업무 처리와 승인 소비 원자화 |
