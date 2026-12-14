`0038_reservation_setup_window.sql` adds a versioned store setup interval (default 30 minutes), a per-reservation snapshot (zero for existing bookings), and an occupied early-arrival marker in POS. [Contract](../../docs/architecture/reservation-setup-window-2026-12-11.md).

`0037_campaign_app_visibility.sql` adds default-private app publication metadata for store events. Only an authorized store action can publish an active event; customer reads require the same-store explicit app membership link. [Contract](../../docs/architecture/customer-store-membership-events-2026-12-11.md).

# 물리 마이그레이션

`0043_store_food_category_defaults.sql`은 매장 설정 1A의 필수 음식 카테고리 선택지인 한식·중식·일식·양식·분식을 기존 `food_categories`에 추가한다. `전체`는 고객 검색 필터이므로 저장하지 않는다. 기존 매장에 분류를 임의로 배정하지 않으며 점주가 설정에서 선택해야 신규 공개 준비 조건을 충족한다.

`0036_feedback_notifications.sql`은 리뷰·불편 접수의 직원별 읽음 기록을 매장과 원본 항목에 묶어 저장한다. 공개 불편 접수 답변과 리뷰 답변 생성·재공개 시 기존 고객 `notifications`에 원본 항목 ID를 담은 알림을 같은 트랜잭션에서 생성한다. 내부 메모와 리뷰 답변 수정·삭제는 새 알림을 만들지 않는다. 고객 알림 조회·읽음 API는 기존 경로를 사용한다.

`0035_coupon_campaign_removal.sql`은 `issued_coupons`에 `revoked` 상태와 취소 시각·처리 계정을, `store_campaigns`에 `cancelled` 상태와 취소 시각·처리 계정을 추가한다. 삭제 API는 매장 목록에서 숨기되 결제·쿠폰 이력은 보존한다. 취소 이벤트의 사용 쿠폰을 환불할 때도 복원하지 않는다.

`0034_campaign_coupon_link.sql`은 매장 이벤트에 쿠폰 조건·발행 상태를 추가하고 발행 쿠폰을 `campaign_id`로 연결한다. 회원별 중복 발행을 유일 인덱스로 막고 이벤트 사용 시작 시각을 쿠폰에 기록한다. 기존 가입 쿠폰 및 이전 독립 발행 쿠폰은 `campaign_id=NULL`로 유지한다. 새 쿠폰 발행은 이벤트 작성·발행 API에서만 수행한다.

`0033_manual_member_coupons.sql`은 매장 멤버십 회원에게 직접 발행하는 정액 쿠폰의 이름·할인액·최소 결제액·발행자·요청 키를 `issued_coupons`에 추가한다. 기존 가입 축하 쿠폰은 1,000원 할인·10,000원 이상 결제로 이행하고, 수동 발행 요청 키의 매장별 유일 인덱스와 POS 결제 할인액 제약을 확장한다. 로컬 개발·테스트 DB에 적용했고 빈 스키마 전체 적용을 확인했다.

`0032_store_campaign_drafts.sql`은 M10 매장 멤버십 전용 이벤트 초안을 저장한다. 고객 앱 공개와 쿠폰 자동 발급은 포함하지 않는다. 이벤트 생성은 `(store_id, created_by_account_id, request_key)`로 재시도를 중복 없이 처리한다. `scripts/migrate_auth.py`로 기존 DB에 순차 적용한다.

`0024_store_memberships.sql`은 매장별 전화번호 고유 멤버십, 최초 가입 쿠폰 1회, 결제별 혜택 귀속과 포인트 원장을 추가합니다. 기존 `store_customers`의 전화번호 없는 앱/익명 연계 행은 그대로 보존합니다. `pgcrypto` 확장을 사용하며 API는 기존 `EATLOG_PERSON_KEY_SECRET`으로 전화번호 조회값과 암호문을 만듭니다. 각자 API 환경에 안정적인 32자 이상 비밀값을 유지하고 `scripts/migrate_auth.py`로 적용합니다. 화면 연결은 후속 작업입니다. [시연 계약](../../docs/architecture/store-membership-demo-contract-2026-12-09.md)을 참고합니다.

`0019_ai_conversations.sql`은 C13/M16의 작성 계정·모드·매장 범위에 고정된 30일 대화, 요청 키별 진행 상태와 순서 있는 메시지를 만든다. 대화 삭제·만료 정리 시 하위 기록이 함께 삭제된다. 배포 환경에서는 `scripts/purge_ai_sessions.py`를 매일 실행해 API 트래픽이 없는 동안에도 만료 원문을 물리 삭제한다. [AI 1~2단계 계약](../../docs/architecture/ai-conversations-stage-1-2-contract.md)을 참고한다.
`0029_crm_ai_conversation_categories.sql`은 매장 AI 대화의 작성 계정·매장에 종속된 CRM 카테고리 분류를 추가한다. 대화의 30일 만료 또는 삭제 시 분류도 함께 삭제된다. 분석 브리핑 텍스트 산출물의 장기 보관용 테이블이 아니다.
`0030_crm_ai_custom_categories.sql`은 위 고정 코드 분류를 점주가 이름을 직접 입력하는 매장별 카테고리로 전환한다. 기존 배정은 매출·방문·예약·웨이팅 이름으로 이행하고, 카테고리는 대화가 사라진 후에도 남는다. 삭제한 카테고리의 배정만 해제하며 대화는 보존한다.
`0031_crm_ai_conversation_records.sql`은 M16의 카드 메타데이터(작성자·매장·시각·명시 제목·카테고리)를 원문 세션과 분리한다. 세션 삭제·30일 만료 후에도 카드는 남고 원문과 답변은 복사하지 않는다. 기존 분류를 이행하며 이후 카테고리 변경은 새 카드 테이블을 사용한다.
`0020_ai_execution_audit.sql`은 본문·도구 인자·조회 결과 없이 AI 실행/도구 상태·시간·토큰 수·오류 코드의 30일 기록을 만든다. 같은 정리 스크립트가 만료 실행 기록도 삭제한다. [AI 3~4단계 계약](../../docs/architecture/ai-read-tools-and-audit-stage-3-4.md)을 참고한다.

`0016_complaints.sql`은 고객 불편 접수·공개 답변/내부 메모·상태 이력을 저장한다. `0017_visit_reviews.sql`은 확인된 방문의 리뷰 1건 유일 제약, 별점·글·사진 증빙 제약, 이미지 메타데이터와 수정·삭제 이력을 저장한다. 사진 바이너리는 DB에 넣지 않는다. `0021_review_reply_history.sql`·`0022_review_reply_restore.sql`은 리뷰당 매장 공개 답변 1개와 수정·삭제·재공개 이력을 보강한다. `0023_customer_notifications.sql`은 로그인 회원의 예약·웨이팅 이벤트 알림함을 추가한다. [4~6단계 백엔드 계약](../../docs/architecture/customer-feedback-backend-stage-4-6.md)·[시연 확장 계약](../../docs/architecture/demo-expansion-2026-12-08.md)을 참고한다.

`0018_complaint_reservations.sql`은 방문 전 앱 예약에 대한 불편 접수를 연결한다. 고객 API는 자기 계정으로 예약한 건만 참조하도록 검증하고, DB는 매장 일치와 방문/예약의 동시 연결 금지를 보장한다.

`0015_store_publication_events.sql`은 점주가 준비 조건을 통과한 신규 매장을 처음 고객에게 공개할 때 담당 계정과 시각을 한 번 기록합니다. 기존 공개 매장에는 소급 이력을 만들지 않습니다. 고객 검색은 기존 `stores.is_published` 필터를 사용합니다.

`0014_operating_policy_publication.sql`은 1E 정책 발행의 중복 요청 키·요청 지문을 `operating_policies`에 추가하고 `btree_gist` 배제 제약으로 같은 매장 정책 효력 구간의 중첩을 막습니다. 기존 예약·웨이팅의 `policy_id`는 유지합니다. 마이그레이션 전 기존 정책 구간이 중첩되어 있으면 적용이 중단되므로 자료를 먼저 확인해야 합니다.

`0013_menu_hard_delete_history.sql`은 메뉴 영구 삭제 후에도 주문 당시 메뉴 UUID를 `sales_order_items.menu_item_id_snapshot`에 보존한다. 기존 주문을 이행하고 새 주문의 스냅샷을 트리거로 채운다. 삭제 API는 실시간 `menu_item_id` FK만 해제하므로 과거 메뉴명·단가·주문 및 같은 요청 키 재시도를 유지한다.

`0012_order_change_events.sql`은 결제 전 가상 POS 주문의 수정·취소를 `sales_order_events`에 담당자, 요청 키, 요청 지문, 변경 전후 JSON 스냅샷으로 남깁니다. `(store_id, source_key)` 유일 제약으로 중복 변경을 막고, 주문과 같은 매장 FK로 이력을 묶습니다. `sales_order_items` 수정 전 개인 메뉴 귀속도 이전 스냅샷에 보존됩니다. [백엔드 인계](../../docs/team/crm-pos-backend-handoff-2026-12-04.md)를 참고합니다.

`0011_visit_account_confirmation.sql`은 방문 당시 확인된 앱 계정을 `visit_customers.account_id_at_confirmation`에 보존합니다. 확인 직원 ID와 고객 계정을 분리하고, 매장 고객 계정의 사후 연결이 과거 직원 확인 방문을 자동 공개하지 않도록 합니다. 이전에 본인이 직접 확인해 공개되던 방문만 이행합니다. 예약·웨이팅·현장 입장 API가 새 방문 고객 연결 시 이 값을 기록합니다.

`0010_visit_payment_attribution.sql`은 실제 방문의 대표 고객을 방문당 한 명으로 제한하고, 결제 한 건을 같은 주문·방문의 확인 고객 한 명에 선택적으로 귀속하는 `payment_customer_attributions`를 추가합니다. 귀속 행이 없는 결제는 익명·미확인 상태로 남습니다. 예약자와 실제 방문 고객의 연결은 기존 `visits.reservation_id`·`visit_customers` 구조를 사용하며, 예약 계정과 매장 고객 일치 검사는 입장 API가 같은 트랜잭션에서 수행해야 합니다. 기존 POS의 `payments` INSERT 형식은 바뀌지 않습니다. 기존 방문에 대표 고객이 둘 이상이면 유일 인덱스 때문에 적용이 중단되므로 먼저 자료를 검토해야 합니다.

`0009_store_onboarding.sql`은 신규 매장의 고객용 비공개 플래그와 등록 중복 요청 기록을 추가합니다. 기존 매장의 공개 상태는 유지됩니다.

`0001_auth.sql`~`0003_mock_person_uniqueness.sql`은 A01~A02 인증과 가상 인물의 최소 스키마입니다. `0004_store_catalog.sql`은 매장·메뉴·운영시간·배치도·매장별 고객, `0005_booking_visits.sql`은 예약·웨이팅·실제 방문·자리 배정, `0006_visit_sales.sql`은 주문·결제·개인별 이용 메뉴 귀속·매장 요청을 추가합니다. `0007_waitlist_seat_links.sql`은 호출된 웨이팅의 임시 테이블 배정과 명시적 재웨이팅의 원예약 연결을 추가합니다. `0008_walk_in_idempotency.sql`은 현장 착석 재시도의 중복 방문을 막는 키를 추가합니다. 범위와 후속 API는 [고객·매장 DB 계약](../../docs/architecture/customer-store-db-contract.md), [자리·시간·상태 계약](../../docs/architecture/seat-time-state-contract.md), [현장 방문·POS 계약](../../docs/architecture/rewait-walkin-pos-api.md)에 정리했습니다. 전체 논리 ERD를 자동으로 테이블화한 것은 아닙니다.

저장소 루트에서 `DATABASE_URL`을 설정한 뒤 `uv run --project apps/api python scripts/migrate_auth.py`를 실행합니다. 스크립트 이름은 초기 인증 작업에서 정해졌지만 숫자 순서의 **모든** 마이그레이션을 적용하고 `schema_migrations`에 이력을 남깁니다. 2026-12-03 로컬 PostgreSQL 17의 개발·테스트 DB에 `0001`~`0008` 적용을 확인했습니다. 전체 마이그레이션은 별도 테스트 DB의 롤백되는 임시 스키마에서 제약 검증을 수행했습니다. 운영 DB에 적용했다는 의미는 아닙니다.

재현: `EATLOG_TEST_DATABASE_URL`을 로컬 테스트 DB로 지정하고 `apps/api/.venv/Scripts/python.exe tests/integration_schema.py`를 실행합니다. 테스트는 임시 스키마를 생성하고 전체 마이그레이션을 적용한 뒤 트랜잭션을 롤백합니다. 비밀값이나 실제 개인정보를 사용하지 않습니다.

### 0039 · CRM AI 분석 산출물

명시적으로 저장한 보고서의 정제 JSON과 조회 권한을 `crm_ai_saved_reports`에, 선택한 형식의 원본 바이트를 `crm_ai_saved_report_files`에 보관한다. 부모는 0031의 대화 기록 카드다. 원문 세션의 30일 만료 또는 사용자의 대화 삭제 이후에도 저장한 파일은 남는다. 같은 카드·스냅샷·형식은 한 번만 저장하고 새 판본은 별도로 유지한다. 기존 대화는 일괄 변환하지 않는다.

팀 공통 0037·0038 이후 적용한다. 로컬 구버전 `0037_crm_ai_report_artifacts.sql` 적용 이력이 있으면 두 테이블의 컬럼·제약조건과 조회 인덱스를 확인한 뒤 기존 데이터를 유지한다. 불일치 시 0039 적용을 중단한다. 기존 이력은 삭제하거나 이름을 바꾸지 않는다.
