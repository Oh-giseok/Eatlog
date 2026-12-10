# 매장 AI WRITE 진행 기록

## 2026-12-10 최종 업무 계약 반영 (18c47e6)

이전 검증 기록의 재호출 성공은 당시 계약에 해당한다. 현재 호출 유예시간이 지난 팀은 만료 처리 시 취소되고 좌석 점유가 해제된다. 과거 만료 기록도 재호출 대상에서 제외한다. AI는 재호출 승인을 만들지 않으며 저장된 요청도 실행할 수 없다. 처음 대기 중인 팀의 호출은 계속 지원한다. 매장별 유예시간은 기존 정책 서비스를 따른다.

모든 주문을 취소하고 결제 잔액이 없는 방문은 퇴장 승인을 준비할 수 없다. 미결 주문이 없고 유효 결제가 있는 방문은 기존 퇴장 서비스를 사용한다.


기준 브랜치 jisoo, 기준 커밋 bb8c2f8. 기존 고객 업무 9종과 매장 예약·웨이팅 6종을 유지한다.

- 재호출은 기존 매장 recovery 서비스에서 만료 기록을 조회한 뒤 기존 좌석·정책 미리보기와 직원 확정을 거친다. 격리 DB 승인·재전송 검사 통과. gpt-6-luna 한 대화에서 3회 요청, 입력 21,352토큰, 출력 111토큰. 이 시나리오의 실제 모델 재검증을 반복할 필요는 없다.
- 매장 기본 정보, 메뉴 생성·수정, 테이블 생성·수정, 즉시 적용 정책, 요일별 영업/브레이크 구간, 날짜별 예외 저장·삭제 9종을 기존 업무 함수에 연결했다. 격리 DB에서 실제 변경·재전송 및 기존 화면 조회 함수로 검증했다. 다른 직원의 주소 변경 시 기존 승인 무효화도 통과했다.
- 개발용 갤러리는 Vite 개발 서버의 /dev/ai-card-gallery 에서 공유 렌더러를 사용한다. 갤러리 SSR 검증 명령은 node tests/ai-gallery.test.mjs 이다. 업무 승인 검사의 모델 대체 경계와 DB 픽스처는 tests/test_ai_customer_decisions_db.py에 있다.
- 실제 모델 대표 검증은 재호출 및 예약 정책 변경을 대상으로 했다. 이전 실패인 test_definition_roles는 매장 취소 도구 두 개를 포함한 정확한 목록으로 갱신했다.

## STAGE 09 검수 대기

실제 서버 시각에 따른 오전·오후 전송/답변 시간(사용자 왼쪽·AI 오른쪽 하단, 10~11px), 날짜 구분선, 복원 및 답변별 모드를 검수한다. 기존 시각이 없는 메시지는 시각을 추정하지 않는다. 예약 조건 단일 요약 배경, 요청 시간과 대체 시간, 예정·지난 예약 구분, 본인 confirmed 예약의 날짜·시간·인원·좌석 변경, 취소와 승인 전 철회·만료의 구분을 검수한다. 웨이팅 조회·신청·취소·철회 및 매장 업무 대상 선택, 승인·완료, 설정 전후 값, 업무별 버튼을 검수한다. 갤러리의 모바일 가독성·터치 영역·네이비 및 중립색을 기준으로 기존 직접 예약·팀원 화면을 보호한다.

## 12월 10일 재개 결과

기존 인벤토리의 HTTP 경로와 업무 함수를 기준으로 집계했다. 연결된 행은 모델 준비 도구, 서버 승인, 격리 PostgreSQL 업무 실행과 재전송, 개발 갤러리 승인을 지원한다. 모델 열의 표시는 이번 재개의 실제 Responses 검증이다. 갤러리 SSR 일괄 검사와 대표 Chromium 검사를 수행했다. 개별 업무의 로그인 화면 전체 흐름은 미검증이다.

| 업무 함수 | 기존 HTTP API | 승인을 위한 직원 권한 | 격리 DB | 실제 모델 | 상태 또는 보류 사유 |
|---|---|---|---|---|---|
| `add_store_message` | `POST /stores/{store_id}/complaints/{complaint_id}/messages` | complaints.manage | 통과 | — | 연결 |
| `resolve_complaint` | `POST /stores/{store_id}/complaints/{complaint_id}/resolve` | complaints.manage | 통과 | — | 연결 |
| `create_reply` | `POST /stores/{store_id}/reviews/{review_id}/reply` | reviews.manage | 통과 | — | 연결 |
| `edit_reply` | `PUT /stores/{store_id}/reviews/{review_id}/reply` | reviews.manage | 통과 | — | 연결 |
| `delete_reply` | `DELETE /stores/{store_id}/reviews/{review_id}/reply` | reviews.manage | 통과 | — | 연결 |
| `create_phone_reservation` | `POST /stores/{store_id}/reservations` | 기존 업무 화면 | — | — | 전화번호 필수. 직원의 연락처를 모델 및 대화 기록에 전달하지 않는 별도 입력 경로 필요. |
| `expire_reservation_grace` | `POST /stores/{store_id}/reservations/{reservation_id}/grace-expire` | reservations.manage | 통과 | — | 연결 |
| `admit_reservation` | `POST /stores/{store_id}/reservations/{reservation_id}/admit` | reservations.manage | 통과 | — | 연결 |
| `cancel_store_reservation` | `POST /stores/{store_id}/reservations/{reservation_id}/cancel` | reservations.manage | 통과 | — | 연결 |
| `confirm_reservation_no_show` | `POST /stores/{store_id}/reservations/{reservation_id}/no-show` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `create_walk_in_waitlist` | `POST /stores/{store_id}/waitlist` | reservations.manage | 통과 | — | 연결 |
| `edit_waitlist_entry` | `PATCH /stores/{store_id}/waitlist/{entry_id}` | reservations.manage | 통과 | — | 연결 |
| `cancel_waitlist_entry` | `POST /stores/{store_id}/waitlist/{entry_id}/cancel` | reservations.manage | 통과 | — | 연결 |
| `call_waitlist_entry` | `POST /stores/{store_id}/waitlist/{entry_id}/call` | reservations.manage | 통과 | 재호출 통과 | 연결 |
| `expire_waitlist_call` | `POST /stores/{store_id}/waitlist/{entry_id}/call-expire` | reservations.manage | 통과 | — | 연결 |
| `admit_waitlist_entry` | `POST /stores/{store_id}/waitlist/{entry_id}/admit` | reservations.manage | 통과 | — | 연결 |
| `seat_walk_in` | `POST /stores/{store_id}/visits/walk-in` | seating.manage | 통과 | — | 연결 |
| `depart_visit` | `POST /stores/{store_id}/visits/{visit_id}/depart` | seating.manage | 통과 | — | 연결 |
| `create_order` | `POST /stores/{store_id}/visits/{visit_id}/orders` | pos.manage | 통과 | — | 연결 |
| `update_order` | `PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id}` | pos.manage | 통과 | — | 연결 |
| `append_order_items` | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items` | pos.manage | 통과 | — | 연결 |
| `cancel_order` | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel` | pos.manage | 통과 | — | 연결 |
| `record_payment` | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `refund_payment` | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `register_member` | `POST /stores/{store_id}/memberships` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `correct_member` | `PATCH /stores/{store_id}/memberships/{member_id}` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `register_store` | `POST /stores` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `update_settings` | `PATCH /stores/{store_id}/settings` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `replace_weekly_hours` | `PUT /stores/{store_id}/settings/hours` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `put_exception` | `PUT /stores/{store_id}/settings/hours/exceptions/{service_date}` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `delete_exception` | `DELETE /stores/{store_id}/settings/hours/exceptions/{service_date}` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `create_table` | `POST /stores/{store_id}/settings/tables` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `update_table` | `PATCH /stores/{store_id}/settings/tables/{table_id}` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `create_draft` | `POST /stores/{store_id}/settings/floor-plans/drafts` | 기존 업무 화면 | — | — | 시각적 작업. 배치 초안 생성 시 크기와 배치 화면 확인 필요. |
| `resize_draft` | `PATCH /stores/{store_id}/settings/floor-plans/{plan_id}` | 기존 업무 화면 | — | — | 시각적 작업. 크기 변경 후 기존 배치 확인 필요. |
| `replace_placements` | `PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements` | 기존 업무 화면 | — | — | 시각적 작업. 좌표·회전·충돌과 전체 교체 내용을 기존 편집기에서 확인. |
| `publish_plan` | `POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `create_menu_item` | `POST /stores/{store_id}/settings/menu` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `update_menu_item` | `PATCH /stores/{store_id}/settings/menu/{menu_item_id}` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `delete_menu_item` | `DELETE /stores/{store_id}/settings/menu/{menu_item_id}` | stores.settings.read + stores.settings.manage | 통과 | — | 연결 |
| `publish_policy` | `POST /stores/{store_id}/settings/policies` | stores.settings.read + stores.settings.manage | 통과 | 이용시간 변경 통과 | 연결 |
| `publish_store` | `POST /stores/{store_id}/settings/publication` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `upload_menu_image` | `POST /stores/{store_id}/settings/menu-images` | 기존 업무 화면 | — | — | D · AI 직접 실행 비권장 |
| `create_note` | `POST /stores/{store_id}/crm/customers/{customer_id}/notes` | crm.notes.write | 통과 | — | 연결 |
| `update_note` | `PATCH /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id}` | crm.notes.write + crm.notes.read | 통과 | — | 연결 |

기존 5개 API에 27개를 추가해 매장용 32개 API가 연결됐다. 매장 승인 동작은 33종(호출·재호출 분리)이며 공개 문의 답변과 내부 메모는 동일 동작의 공개 범위로 구분한다. 고객 승인 동작은 9종이다. 독립 API 미확인 후보 10건과 D 등급 9개는 기존 인벤토리를 참조한다.

## 매장 설정 범위

기본 정보는 기존 DTO의 이름·주소·시간대를 사용한다. 소개·전화·대표 업종 및 메뉴 분류는 이 저장 DTO에 없다. 메뉴는 이름·설명·가격·통화·판매 상태를 지원한다. 삭제 시 이미지 파일의 물리적 삭제가 필요할 수 있는 메뉴는 기존 화면에서 처리한다. 주간 영업시간·휴무·브레이크타임과 날짜별 예외는 선택한 범위에 적용한다. 예약·웨이팅 활성화, 간격·이용시간·유예는 기존 정책 버전으로 저장한다. 예약된 정책이 이미 있으면 변경 준비를 중단한다. 테이블은 이름·최소/최대 인원·사용 여부를 변경한다. 결제·환불·노쇼 확정·회원 개인정보 정정·매장 및 배치도 공개는 직접 실행 대상에서 제외했다.

## 검수와 재개 지점

개발 서버에서 `npm --prefix apps/web run dev` 실행 후 `/dev/ai-card-gallery`에 접속한다. 대상·업무·READ/WRITE·검색으로 예시를 고르고 너비·상태·대화 유형을 바꾼다. 갤러리에서는 승인 버튼도 로컬 상태만 변경한다. 갤러리 브라우저 검사는 `node tests/ai-gallery-browser.test.mjs`, SSR 검사는 `node tests/ai-gallery.test.mjs`로 실행한다. 브라우저 경로는 CHROME_BIN으로 지정할 수 있다.

재호출 실모델 3회(입력 21,352, 출력 111), 정책 조회→이용시간 변경 실모델 2회(입력 17,827, 출력 46). 실제 업무 실행은 임시 스키마에서 수행했다. Chromium에서 실제 CRM 컴포넌트의 메인·플로팅 전환, 승인 1회, 완료 및 이력 복원을 합성 HTTP 응답으로 확인했다. 실제 직원 계정 로그인과 PostgreSQL이 연결된 브라우저에서의 복수 대상 선택 및 예약된 정책 발행은 직접 검수 대상으로 남는다.


## 검증 환경 및 파일

개발 DB와 호환성 테스트 DB의 migration은 0024, 기존 매장 READ 전용 eatlog_ai4_test는 0020이다. 전용 DB 세 검사는 지정된 DB에서 별도로 실행했다. 개발 DB에서는 버전만 읽었다. OpenAPI에서 매장 경로의 비GET 메서드는 46개였으며 기존 인벤토리 이외의 POST는 회원 조회 /memberships/lookup 한 개다. 이 함수는 회원을 조회하므로 업무 쓰기 집계는 45개다. 새 설정 쓰기 API는 0개다.

갤러리 108개(고객 27개, 매장 81개) 중 READ 65개, WRITE 43개다. WRITE에는 고객·매장 승인 42종과 예약 완료 카드 하나가 포함된다. 공통 ChatMessage·ChatProgress·카드 컴포넌트·배치도·그래프를 사용한다. Chromium에서 모든 항목을 열고 대표 카드의 여섯 너비, 선택/비활성 좌석, 로컬 승인 및 네트워크 차단을 검증했다. 운영 모드 서버는 갤러리 경로와 소스에 404를 반환한다. 실제 CRM 프론트엔드는 합성 직원 HTTP 응답으로 메인→플로팅→승인→결과 복원→메인 복귀를 검증했다. 이 브라우저 검사는 PostgreSQL 커밋의 증거에 포함하지 않는다.

오프라인 AI 회귀는 프로젝트 가상환경에서 `python scripts/test_ai_offline.py`로 실행한다. 기존 EATLOG_TEST_DATABASE_URL을 격리 테스트 DB로 지정한다. 로컬 HTTP 및 지정 PostgreSQL 이외의 네트워크 연결을 검사하고 Responses MockTransport 호출 수를 출력한다. 금액·토큰을 추정하지 않는다.

### 검증 근거와 재개 지점

- 웨이팅 재호출은 매장 복구 목록에서 호출 만료 팀을 조회한다. 재호출 요청과 일치하는 선택 대상 또는 대기번호가 한 개일 때 준비를 계속한다. 대상이 여러 팀이면 실제 대기번호·이용일·인원을 표시한 선택 카드를 반환한다. 승인 시 기존 호출 서비스가 좌석과 유예 정책을 재검증한다. 원래 실패한 단일 팀은 실제 모델로, 복수 후보 분기는 오프라인으로 확인했다.
- 승인 기능 통합 검사는 모델의 Responses HTTP 응답만 대체한다. 업무 테이블 17개의 행을 준비 전후와 승인 재전송 전후에 비교한다. 다른 매장 승인은 403으로 거절되며 각 신규 승인 동작은 기존 매장 업무 서비스의 실제 PostgreSQL 쓰기를 거친다. 기능별 승인 케이스와 고객 회귀 케이스는 `tests/test_ai_customer_decisions_db.py`에 있다.
- 갤러리 SSR 450회, Chromium 108개 항목 순회, 대표 카드 너비 320/375/390/768/1024/1440px 및 승인 상호작용 통과. SSR에서 fetch 0회, Chromium에서 업무 API 0회 및 네트워크 정책에 의한 요청 차단 확인. 매장 앱 HTTP fixture는 갤러리와 분리된 테스트 경로다.
- 실제 모델은 2개 업무에서 총 5회, 입력 39,179토큰·출력 157토큰. 그 외 개별 업무의 자연어 모델 선택 성능은 미검증이다. 오프라인 수치는 Responses HTTP MockTransport 호출 수이며 실모델 토큰에 합산하지 않는다.
- 업무별 수치에는 API와 승인 종류를 별도로 집계한다. 순수 렌더링과 모의 완료는 실제 DB 실행 수에 포함하지 않는다. 차후 실제 사용자 검수에서는 동명이인·동일 메뉴·만료 후보 복수 선택 및 서로 다른 권한의 직원 화면을 우선 확인한다.

### 최종 실행 결과

| 검사 | 결과 |
|---|---|
| 오프라인 AI 회귀 | 278개 통과, Responses MockTransport 요청 100회 |
| 전체 백엔드 | 388개 중 385개 통과, 전용 DB 지정 검사 3개 건너뜀 |
| 매장 READ 전용 DB | 앞의 3개를 eatlog_ai4_test에서 별도 실행해 모두 통과 |
| 별도 고객용 회귀 | 50개 통과 |
| 승인 통합 | 격리 DB 테스트 16개. 신규 매장 동작 27종·기존 매장 6종 및 고객 경로 검사 |
| 프론트엔드 | SSR 두 테스트 파일 통과, 갤러리 Fixture 450회. TypeScript·Vite 및 git diff --check 통과. 기존 청크 크기 경고 |
| 개발 서비스 | API를 기존 실행 옵션으로 재시작. /health 200, 비로그인 /ai/sessions 401, 갤러리 200 |
| Git 및 복구 | jisoo·main·origin/main bb8c2f8, origin/jisoo a7bcded. stash 8개. 두 백업의 파일 43개와 46개를 SHA-256 대조, 불일치 0건 |

검수 예시는 “호출 만료된 팀 중 재호출할 팀을 보여 줘”, “예약 이용시간만 90분으로 변경해 줘”, “선택한 문의에 내부 메모를 남겨 줘”다. 업무 데이터 변경을 확인할 때는 격리 DB 및 테스트 계정을 사용한다. 갤러리에서 볼 수 있는 모의 승인과 운영 모델이 고르는 도구의 정확도는 독립적으로 검증한다.

### 현재 작업 트리 파일

아래 목록은 이전 단계부터 누적된 미커밋 Git 상태다. 기존 미커밋 신규 파일에는 이번 단계의 추가 수정도 포함될 수 있다.

#### 추적 파일 변경

- `apps/api/src/eatlog_api/auth.py`
- `apps/api/src/eatlog_api/domains/ai/agent.py`
- `apps/api/src/eatlog_api/domains/ai/customer/reservation_reads.py`
- `apps/api/src/eatlog_api/domains/ai/customer/store_reads.py`
- `apps/api/src/eatlog_api/domains/ai/harness.py`
- `apps/api/src/eatlog_api/domains/ai/merchant/crm_reads.py`
- `apps/api/src/eatlog_api/domains/ai/merchant/waitlist_reads.py`
- `apps/api/src/eatlog_api/domains/ai/presentation.py`
- `apps/api/src/eatlog_api/domains/ai/read_views.py`
- `apps/api/src/eatlog_api/domains/ai/router.py`
- `apps/api/src/eatlog_api/domains/ai/sessions.py`
- `apps/api/src/eatlog_api/domains/ai/tools.py`
- `apps/api/src/eatlog_api/domains/ai/write_executor.py`
- `apps/api/src/eatlog_api/domains/ai/write_prepare.py`
- `apps/api/src/eatlog_api/domains/ai/write_preview.py`
- `apps/api/src/eatlog_api/domains/ai/write_schemas.py`
- `apps/api/src/eatlog_api/domains/booking/booking_schedule.py`
- `apps/api/src/eatlog_api/domains/booking/booking_storage.py`
- `apps/api/src/eatlog_api/domains/booking/booking_writes.py`
- `apps/api/src/eatlog_api/domains/booking/waitlist_reads.py`
- `apps/api/src/eatlog_api/domains/complaints.py`
- `apps/api/src/eatlog_api/domains/discovery/store_reads.py`
- `apps/api/src/eatlog_api/domains/notifications.py`
- `apps/api/src/eatlog_api/domains/review_replies.py`
- `apps/api/src/eatlog_api/domains/reviews.py`
- `apps/api/src/eatlog_api/domains/store_crm.py`
- `apps/api/src/eatlog_api/domains/store_hours.py`
- `apps/api/src/eatlog_api/domains/store_layout.py`
- `apps/api/src/eatlog_api/domains/store_menu.py`
- `apps/api/src/eatlog_api/domains/store_policies.py`
- `apps/api/src/eatlog_api/domains/store_reservation_writes.py`
- `apps/api/src/eatlog_api/domains/store_settings.py`
- `apps/api/src/eatlog_api/domains/store_visit_writes.py`
- `apps/api/src/eatlog_api/main.py`
- `apps/web/src/ai-chat-client.ts`
- `apps/web/src/ai-chat-parts.tsx`
- `apps/web/src/ai-chat.css`
- `apps/web/src/ai-chat.tsx`
- `apps/web/src/crm-ai-history.tsx`
- `apps/web/src/crm-review-ui.tsx`
- `apps/web/src/customer-booking-flow.tsx`
- `apps/web/src/work-pages.tsx`
- `apps/web/vite.config.ts`
- `docs/requirements/traceability.md`
- `tests/ai-store-results.test.mjs`
- `tests/test_ai_agent.py`
- `tests/test_ai_answer_modes.py`
- `tests/test_ai_merchant_catalog_reads.py`
- `tests/test_ai_sessions_db.py`
- `tests/test_ai_store_isolated_integration.py`
- `tests/test_ai_write_integration.py`

#### 신규 파일

- `apps/api/src/eatlog_api/domains/ai/customer_decisions.py`
- `apps/api/src/eatlog_api/domains/ai/customer_record_actions.py`
- `apps/api/src/eatlog_api/domains/ai/merchant_records.py`
- `apps/api/src/eatlog_api/domains/ai/merchant_settings.py`
- `apps/web/src/dev/card-gallery.tsx`
- `apps/web/src/dev/gallery.css`
- `apps/web/src/dev/merchant-card-titles.ts`
- `apps/web/src/reservation-floor-plan.tsx`
- `docs/architecture/ai-read-cards-and-answer-modes-2026-12-10.md`
- `docs/architecture/stage07-customer-confirmations.md`
- `docs/architecture/stage07-merchant-progress.md`
- `docs/architecture/stage07-write-inventory.md`
- `docs/architecture/stage07-write-readiness.md`
- `scripts/test_ai_offline.py`
- `tests/ai-gallery-browser.test.mjs`
- `tests/ai-gallery.test.mjs`
- `tests/test_ai_customer_decisions_db.py`
