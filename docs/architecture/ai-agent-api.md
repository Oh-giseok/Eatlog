# AI 챗봇 API — AI-1~AI-8 현재 구현 및 보류 계약 (C13/M16)

2026-12-07 공통 DB·인증·업무 조회 대조 결과는 [AI·DB 0단계 문서](ai-db-stage-0-reconciliation-2026-12-07.md)에 기록했다. 서버 소유 대화 저장·복원은 [1~2단계 계약](ai-conversations-stage-1-2-contract.md)의 `/ai/sessions` 경로로 추가했다. 고객·매장 읽기 도구와 실행 기록은 [3~4단계 계약](ai-read-tools-and-audit-stage-3-4.md)에 기록했다.

고객·매장 챗봇의 1차 백엔드 계약이다. 기존 `/ai/chat`은 대화를 저장하지 않는다. 서버 소유 대화의 저장·복원은 별도 `/ai/sessions`에서 제공한다. 업무 데이터는 읽기 도구로 조회하며 실제 변경은 제공하지 않는다. 팀장님 인계 사양은 [통합 사양서](../team/ai-chatbot-specification-2026-12-07.md)를 참조한다.

## `origin/main` 병합 후 계약 (최신)

기존 `/ai/chat`은 요청별 단발 대화이며 클라이언트 `history`를 사용하지 않고 `history_used:false`를 반환한다. 신규 서버 소유 `/ai/sessions`는 대화 ID 발급·목록·메시지 저장·조회와 권한을 재검사한 문맥 전달을 제공한다. 이 기능은 Migration 0019·0020 및 최신 공통 DB 적용 후 검증해야 하며, `/ai/chat`의 응답 계약과 혼동하지 않는다. 실행 감사는 대화 본문이나 비밀값 대신 모델·도구 호출의 제한된 메타데이터를 기록한다. 자동 재시도와 실제 WRITE 실행은 여전히 없다.

`jisoo`의 기존 READ **19개(고객 9개·매장 10개)**를 보존하고, 최신 main의 `search_stores`, `store_detail`(공개 조회 별칭), `my_complaints`(본인 불편 상태), `store_sales_summary`(공통 보고서), `store_customer_overview`(매장 고객 건수), `store_complaint_summary`(매장 불편 상태 건수)를 추가 통합했다. 현재 Registry는 고객 12개·매장 13개의 READ를 등록한다. 새 매장 보고서는 공통 `reports.read`, 고객 건수는 `crm.customers.read`, 불편 건수는 `complaints.read`를 재검사한다. 불편 응대 **초안·저장·발송 기능은 여전히 미구현**이다. 아래의 19개 목록 및 73개 테스트 결과는 `b1a5969` 당시 검증 기록이며 병합 후 전체 검증 결과가 아니다.

## 현재 API

`POST /ai/chat`은 서버 세션 쿠키로 현재 계정을 확인한다. 매장 모드는 매 요청마다 기존 매장 소속 검사를 한다. 고객은 `store_id`를 넣지 않고 매장은 넣는다. `answer_mode`는 매장 `auto`/`realistic`/`balanced`/`creative`, 고객은 `auto`만 허용한다.

```json
{"mode":"customer","message":"안녕하세요"}
```

```json
{"mode":"merchant","store_id":"11111111-1111-4111-8111-111111111111","message":"안녕하세요","answer_mode":"realistic"}
```

응답에는 `answer`, `tools_used`, `reservation_execution_available:false`, `history_used:false`, `ui_actions`, `confirmations`, `mode_settings`가 있다. 이력 필드는 기존 요청 호환을 위해 받지만 소유권을 확인할 수 없어 모델과 질문 분류에 전달하지 않는다. 이전 대화에 의존하는 질문은 제한된다. 화면 컨텍스트는 비신뢰 입력이며 페이지·기간·허용 필터만 모델에 전달한다. 현재 메시지에 직접 입력된 민감정보를 완전히 차단하는 것은 아니다.

401 `AUTH_REQUIRED`, 403 `STORE_ACCESS_DENIED`, 422 `INVALID_REQUEST`, 502 `AI_UNAVAILABLE`, 503 `AI_NOT_CONFIGURED`, 504 `AI_TIMEOUT`을 사용한다. 응답 본문은 `{"error":{"code":"...","message":"..."}}`. 만료·로그아웃도 유효하지 않은 세션이면 401이다. 모델 도구 호출 오류는 모델에 일반 오류로 전달되며 HTTP 403으로 보장되지 않는다. 자동 재시도는 없고 사용자 재시도는 새 인증 요청이다.

## 허용 도구 및 보안

`b1a5969` 기준 Registry는 고객용 READ 9개와 매장용 READ 10개, 총 READ 19개를 역할별로 분리했다. 병합 후 main의 추가 도구는 위 최신 계약을 따른다. `ui_action`은 양쪽에 별도로 제공되는 UI_ACTION 제안 도구이며 READ 수에 포함하지 않는다. READ 도구는 검증된 공통 조회 서비스를 재사용하고, WRITE 도구는 등록하거나 실행하지 않는다.

| 역할 | 등록된 READ 도구와 조회 대상 |
|---|---|
| 고객 (9) | `search_public_stores` 공개 매장 검색; `get_public_store_detail` 공개 매장·메뉴·영업정보 상세; `my_reservations` 본인 예약 목록; `my_reservation` 본인 예약 단건; `my_waitlist` 본인 웨이팅 목록; `my_waitlist_entry` 본인 웨이팅 단건; `reservation_floor_plan` 공개 예약 가능 좌석; `my_visits` 본인 확인 방문 목록; `my_visit` 본인 확인 방문 단건·명시적 개인 귀속 결제 |
| 매장 (10) | `get_own_store_operations` 자기 매장 설정·영업정보; `store_reservations` 매장 예약 목록; `store_reservation` 예약 단건; `store_waitlist` 매장 웨이팅 목록; `store_waitlist_entry` 웨이팅 단건; `store_visits` 방문 목록; `store_visit` 방문 단건; `store_customers` CRM 고객 목록; `store_customer` CRM 고객 단건; `store_customer_attributed_payments` 별도 권한 확인 후 고객별 명시적 귀속 결제 통화별 합계 |

병합 전 `b1a5969`의 누적 AI 테스트 기록은 **73개 통과, 실패 0개, 건너뜀 0개**다. 아래 53·59·60·62·66·70개 결과는 각 개발 단계에서 기록한 과거 스냅샷이며 병합 후 전체 결과가 아니다. 대체 모델과 가상 데이터를 사용했고, 격리 테스트 DB 검증을 포함한다. 실제 OpenAI 호출과 프론트엔드 통합 테스트는 수행하지 않았다.

모델은 환경변수 `OPENAI_API_KEY`, `EATLOG_OPENAI_MODEL`을 사용한다. Responses API와 기존 매장 답변 모드 설정을 유지하나 팀의 최종 모델·비용 정책은 미결정이다. API key는 코드나 로그에 넣지 않는다. 전화·이메일·일부 인증값은 정규식 등으로 최소화하지만 개인정보를 완전히 탐지하는 방식은 아니다. 최대 도구 호출 8회와 45초 처리 예산을 사용한다. 기존 `/ai/chat`의 대화 저장·멱등성은 제공하지 않으며 `/ai/sessions`는 별도 계약을 따른다. 승인 실행 기록은 구현하지 않았다.

## 후속 계약

대화 ID, 대화 저장·조회·복원과 계정·매장별 소유권은 공통 DB·세션 담당자와 협의하는 제안이다. AI-4~AI-6은 검증된 공통 조회 범위에서 연결했으며, AI-7 의견·응대 초안은 정책과 공통 서비스 확정 전까지 **전체 보류**한다. AI-8은 현재 READ 범위의 격리 DB·대체 모델 통합 검증만 수행했으며 실제 OpenAI·프론트엔드 통합 및 재접속 복원은 미검증이다. 실제 예약·매장 변경 등 WRITE는 사용자 확인·권한/가용성 재검증·멱등성·감사 계약 전까지 비활성화한다. `/ai/store-customer/*` 개별 고객 분석 API는 현재 라우터에 노출하지 않는다.

## AI-4 공개 매장 및 자기 매장 설정 조회 (격리 DB 검증)

고객 READ 도구:
- `search_public_stores({query})`: 로그인한 고객만 사용합니다. 공개·활성 매장의 이름 또는 활성 메뉴 이름 검색 결과를 최대 5건 반환합니다. `stores[{id,name,address}]`, `shown`, `more_results`, `status`를 제공합니다. 공통 `search_stores`의 SQL 자체에는 LIMIT가 없어 서버 조회 상한은 공통 서비스 담당자와 협의가 필요합니다.
- `get_public_store_detail({store_id})`: 공통 `load_store_detail`의 공개·활성 매장 및 활성 메뉴 조건을 재사용합니다. `store{id,name,address,introduction}`, 공개 메뉴 최대 10건의 `name,description,price,currency`, 주간 영업 구간 최대 70건, 매장 시간대 기준 향후 30일의 날짜별 예외 최대 14건을 반환합니다. 더 많은 결과 여부를 별도 필드로 반환합니다. 메뉴 ID, 내부 메모, 매장 연락처, 이미지 메타데이터는 전달하지 않습니다. 메뉴 또는 영업시간이 없으면 빈 배열이며 실제 영업 중이라는 판단은 제공하지 않습니다. 비공개·비활성·없는 매장은 `not_found`입니다.

매장 READ 도구:
- `get_own_store_operations({})`: 현재 인증 계정과 요청에서 검증한 매장 ID만 사용합니다. 공통 `store_settings.get_settings`와 `store_hours.get_hours`가 각각 유효한 직원 소속 및 `stores.settings.read`를 재검사합니다. 매장 이름·주소·시간대·공개 여부·설정 준비 상태와 주간 구간 최대 70건, 향후 30일의 영업 예외 최대 14건을 반환합니다. 예외의 내부 `note`는 제외합니다. 타 매장, 비활성 계정·직원, 소속 철회, 세부 권한 없는 직원은 403입니다. 고객 Registry에는 이 도구가 없습니다.

검증: 별도 `eatlog_ai4_test` DB에 기존 Migration 0001~0013을 적용하고 가상 매장·메뉴·영업시간·직원만 트랜잭션 내 삽입한 뒤 롤백했습니다. 공통 검색·상세 HTTP와 공통 매장 설정·시간 조회, AI Dispatcher 및 대체 모델을 통한 `/ai/chat` 조회를 검증했습니다. AI 모의·격리 DB 테스트 전체 53건 통과, 실패·건너뜀 0건(`EATLOG_TEST_DATABASE_URL` 지정 시). 실제 OpenAI·브라우저 UI 검증은 하지 않았습니다. Docker 엔진 API는 이 실행 환경에서 접근이 거부되었지만 기존 로컬 PostgreSQL 연결은 성공했습니다. 개발 DB 데이터는 변경하지 않았습니다.

테스트 재사용: 전용 DB 이름이 `*_test`이고 루프백 호스트이며 Migration 0013까지 적용된 경우에만 `EATLOG_TEST_DATABASE_URL`을 명시하여 `tests/test_ai_store_isolated_integration.py`를 실행합니다. 테스트는 `DATABASE_URL`을 fixture 대상으로 사용하지 않으며 각 테스트를 롤백합니다. 기존 개발 DB 데이터는 복제하지 않습니다. AI-5~AI-6은 별도 fixture와 권한 검증을 추가한 뒤 같은 격리 원칙을 사용할 수 있습니다.

AI-6~AI-8과 WRITE 실행은 계속 차단됩니다. 모델의 자연어 답변이 사실과 일치하는지는 실제 모델·UI 통합 평가가 남아 있습니다.

## AI-5 예약·웨이팅 조회 (2026-12-07)

고객 READ: `my_reservations({})`, `my_reservation({record_id})`, `my_waitlist({})`, `my_waitlist_entry({record_id})`, `reservation_floor_plan({store_id,scheduled_start,party_size})`. 현재 로그인 계정으로 `booking.reservation_reads.list_customer_reservations/get_own_reservation/load_reservation_floor_plan`, `booking.waitlist_reads.list_own_waitlist/load_waitlist_status`를 호출한다. 다른 고객의 ID는 `not_found`; 목록은 최대 20건과 `more_results`를 반환한다. 예약 반환은 ID·매장명·일정·인원·저장된 상태, 웨이팅은 ID·상태·현재 순번·호출 여부·대기 팀 수만 포함한다. 좌석 조회는 시간대 포함 시작 시각 및 1~50명 입력, 최대 30개 좌석의 ID·표시 이름·정원·현재 가용 여부를 제공한다. 이는 예약 확정이 아닌 조회 시점 스냅샷이다. 고객 목록 공통 조회에는 DB 측 LIMIT가 없다.

매장 READ: `store_reservations({})`, `store_waitlist({})`. 모델 인자로 계정·매장 ID를 받지 않고 서버 인증 계정 및 선택 매장을 공통 `store_reservation_writes.list_store_reservations`, `store_waitlist_calls.list_store_waitlist` GET 함수에 전달한다. 둘 다 활성 소속과 `reservations.manage`를 재검사하며 조회 중 DB 상태를 변경하지 않는다. 결과에서 고객 이름·연락처·계정 ID·내부 메모는 제거한다. 매장 예약 목록은 예약 시작이 최근 7일 이후인 최대 200건, 매장 웨이팅 목록은 DB 서버 기준 전일 이후 최대 200건이다. AI 반환은 각각 최대 20건이고 원본 목록이 200건일 때 `source_may_be_truncated`를 표시한다. 전체 기간 건수나 평균으로 해석하지 않는다.

예약 상태 `confirmed`, `grace_expired`, `cancelled`, `admitted`, `no_show`; 웨이팅 상태 `waiting`, `called`, `call_expired`, `cancelled`, `admitted`, `no_show`는 DB 저장 상태 그대로 사용한다. 호출 여부 `is_called=false`만으로 `call_expired`라고 판단하지 않는다. 등록되지 않은 `store_operations`의 단건 예약·웨이팅 라우터는 연결하지 않았다. 매장 단건 상세, 평균 호출 시간, 평균 웨이팅, 예상 대기시간과 기간 비교는 검증된 공통 조회·집계 서비스가 없어 보류한다. WRITE·AI-6~AI-7 도구는 차단한다.

격리 `eatlog_ai4_test` DB에서 Migration 0001~0013을 확인하고 가상 예약·웨이팅·좌석·정책·직원·세션 데이터를 테스트 트랜잭션 안에서 생성 후 롤백했다. 공통 HTTP, 고객 소유권, 매장 직원 권한, 저장 상태별 조회, 공개 좌석 가용성의 변화와 대체 모델의 연속 예약·웨이팅 도구 호출을 검증했다. AI 회귀 테스트 전체 59건 통과(`EATLOG_TEST_DATABASE_URL` 지정 시), 실패 0건·건너뜀 0건. 실제 OpenAI 및 프론트엔드 UI 검증은 수행하지 않았다.
## AI-4/AI-5 재검증 (2026-12-07, main 06ba3ec)

- 개발 DB와 격리 DB `eatlog_ai4_test`에서 Migration 0001~0015 적용을 확인했다. 격리 DB의 0014·0015만 기존 `migrate_auth.py`로 적용했다. 개발 DB 데이터는 변경하지 않았다.
- 0014는 운영 정책 발행 키와 정책 기간 중복 제약, 0015는 최초 매장 공개 이력을 추가한다. 고객용 검색·상세의 공개 조건은 기존 공통 `discovery.store_reads`의 `status='active' AND is_published`를 따른다. 매장 운영 설정 읽기는 기존 `stores.settings.read`를 따른다.
- 격리 DB의 가상 매장에서 공개 플래그 변경 직후 AI 검색·상세 결과가 바뀌는 READ 경계를 트랜잭션 롤백으로 검증했다. 실제 소유자 공개 POST 흐름을 AI가 수행하거나 검증한 것으로 보지 않는다.
- `store_operations.create_store_operations_router(permission_check)`는 앱 미등록 상태다. `reservations.read`/`waitlist.read` 권한 정책이 주입되어야 하나 등록된 목록 GET의 계약은 `reservations.manage`다. 방문 단건 GET은 이미 등록된 `/stores/{store_id}/visits/{visit_id}`와 중복된다. 팀 공통 권한 정책 및 중복 경로 해결 전에는 이 라우터나 매장 단건 AI 도구를 등록하지 않는다. 기존 목록을 ID로 검색하는 방식도 7일·200건 및 날짜·200건 제한 때문에 단건 전체 조회를 대체하지 않는다.
- 평균 웨이팅·최초 호출 소요시간·실시간 예상시간·기간 비교에 대해 검증된 공통 집계 서비스를 확인하지 못했다. 제한된 목록으로 전 기간 지표를 계산하지 않는다.
- 검증: AI 도메인 60개(기존 59개와 공개 플래그 READ 회귀 1개), 공통 단건 라우터 모의 5개, 기존 격리 DB 통합 2개. 실제 OpenAI 호출 및 운영 데이터 변경 없음.
## AI-5 매장 단건 READ 활성화 (2026-12-07 최신 상태)

앞 절의 단건 조회 보류 설명은 활성화 이전의 검토 기록이다. 현재 Registry에는 매장 전용 `store_reservation({record_id})`와 `store_waitlist_entry({record_id})`가 추가되었다. `record_id`는 UUID만 허용하며 `store_id`와 계정 ID는 모델 인자를 받지 않고 현재 인증 및 서버 선택 매장 범위를 사용한다. 두 도구 모두 기존 매장 예약·웨이팅 목록 GET과 동일한 `store_reservation_writes.transaction`의 활성 계정·매장·직원 소속 및 `reservations.manage` 검사를 매 호출마다 재사용한다.

`store_operations.read_booking_record`는 기존 단건 SELECT의 필드 투영을 공통으로 재사용하는 비HTTP READ 함수다. `create_store_operations_router`의 별도 `*.read` 권한 정책이나 경로는 변경·등록하지 않았다. 따라서 기존 방문 단건 GET, 예약 `/tables`, 웨이팅 `/recovery`의 라우팅에 영향이 없다. 이 읽기 함수는 예약·웨이팅만 허용하며 조회 중 예약·웨이팅 상태를 변경하지 않는다.

예약 응답: `status`, `source`, `reservation`의 예약 ID·상태·인원·시작/종료 시각. 웨이팅 응답: `status`, `source`, `entry`의 엔트리 ID·상태·인원·순번·서비스 날짜·등록/호출/입장 시각. 고객 이름·연락처·계정 ID·정책 ID·내부 메모는 모델 결과에 포함하지 않는다. 모델 경계에서 UUID는 요청별 임시 참조로 변환한다. 자기 매장에 없거나 존재하지 않는 ID는 `not_found`, 권한 부족·비활성·소속 철회·타 매장은 403, 잘못된 입력은 422 계약이다. 실제 WRITE는 계속 비활성화한다.

격리 DB `eatlog_ai4_test` (Migration 0015)에서 신규 단건 권한·데이터 최소화 검사 및 대체 모델 Function Calling 검사를 추가했다. 기존 60개를 포함해 AI 테스트 62개 통과, 실패 0개·건너뜀 0개. 실제 OpenAI, 운영 DB 쓰기 및 매장 단건 HTTP 경로 활성화는 수행하지 않았다. 평균 웨이팅과 기간별 비교는 검증된 공통 집계 서비스가 없어 계속 보류한다.
## AI-6 방문·CRM 읽기 도구 (2026-12-07)

고객 READ `my_visits({})`, `my_visit({record_id})`는 등록된 `GET /customer/me/visits`의 `customer_crm.visit_reads.load_visit_history`를 재사용한다. 현재 인증 계정의 `visit_customers.account_id_at_confirmation`과 매장 고객 계정 연결이 함께 일치하는 확정 방문만 반환한다. 개인 결제액은 `payment_customer_attributions`로 연결된 `paid` 결제에 한하며 통화별 금액 문자열을 유지한다. 미귀속 결제는 0원으로 주장하지 않는다. 목록은 최근 순 20건과 `more_results`, 단건은 소유 이력 중 ID 일치만 반환한다. 공통 방문 이력에는 방문 `status`/`completed_at`이 없어 고객 도구도 이를 생성하지 않는다.

매장 READ `store_visits({})`, `store_visit({record_id})`, `store_customers({})`, `store_customer({record_id})`는 등록된 `store_crm.list_visits/get_visit/list_customers/get_customer`의 서버 계정·매장 범위와 활성 직원 권한 검사를 재사용한다. 실제 경로는 `/stores/{store_id}/crm/visits[/{visit_id}]`, `/stores/{store_id}/crm/customers[/{customer_id}]`이다. 목록은 공통 LIMIT 100 중 최대 20건을 반환하고 전체 매장·전체 기간 지표로 표현하지 않는다. 방문 목록은 `visits.read`, 방문 상세는 `visits.read`와 `crm.customers.read`, 고객 목록·상세는 `crm.customers.read`가 필요하다. 타 매장/비활성/소속 철회 직원은 403, 현재 매장에 없는 ID는 `not_found`다.

모델에는 방문 ID·방문 경로·인원·상태·도착/종료 시각, 확인 고객 수, 임시 고객 참조·방문 횟수·최근 방문 시각만 전달한다. 고객 이름·연락처·계정 ID·메모·매장 방문의 팀 결제액·고객별 결제액은 전달하지 않는다. 공통 고객 상세의 개인 결제 조회 권한은 현재 `crm.customers.read`로 구현돼 있으므로, 기존 AI 개인 결제 분석에서 합의한 `pos.manage` 추가 요구와의 차이를 팀과 협의하기 전까지 매장 AI 개인 결제 분석은 활성화하지 않는다. 고객명 자연어 검색·고객 선택 UI도 제공하지 않는다. 모델 경계에서 실제 UUID는 요청별 임시 참조로 최소화한다.

기간별 방문 비교·매출·재방문율·인기 메뉴 등 공통 집계 서비스가 확인되지 않은 도구는 미등록이다. 익명 방문을 개인으로 추정하지 않고, 단체 주문/결제를 개인 귀속액으로 전환하지 않는다. 신규 테스트 4개는 격리 DB의 트랜잭션 롤백 가상 데이터와 대체 모델만 사용한다. 기존 62개를 포함한 AI 테스트 66개 통과(실패 0, 건너뜀 0). 실제 OpenAI 호출 및 WRITE 연결 없음.

### AI-6 매장 고객 귀속 결제 합계 보완

매장 전용 READ `store_customer_attributed_payments({record_id: UUID})`를 `store_customer`와 별도로 제공한다. 서버가 인증한 계정·선택 매장으로 공통 `authorize`의 `crm.customers.read`와 `pos.manage`를 **실행 시 모두 검사**한다. 같은 트랜잭션에서 활성 직원·계정·매장 행의 `FOR SHARE` 잠금을 유지하는 동안 기존 `store_crm.get_customer`를 호출한다. 공통 서비스도 `crm.customers.read`를 재검사한다. 동시 권한 철회는 잠금 해제 후 반영되며 다음 호출부터 거부된다. 조회 직전 소속 철회 모의 검증도 별도로 수행한다. 모델 인자에서 계정·매장 ID는 받지 않으며 다른 매장 또는 없는 고객 ID는 `not_found`다.

공통 응답의 `personal_payment_totals_by_currency` 중 `currency`, `amount`만 문자열로 반환한다. 개인에게 명시적으로 귀속된 `paid` 가상 POS 결제만 합산하며, `no_records`는 소비 0원을 뜻하지 않는다. 고객명·연락처·계정 ID·메모·결제별 원본은 모델에 전달하지 않는다. 기존 공통 `get_customer` GET은 그대로 `crm.customers.read`만 요구하므로 AI의 강화된 권한을 공통 API 권한 변경으로 해석하지 않는다. 고객 방문 상태·종료 시각은 고객 공통 API 담당자 협의 전까지 보류한다.

보완 테스트 4개와 기존 66개를 격리 DB/대체 모델로 재검증하여 AI 테스트 70개 통과(실패 0, 건너뜀 0). 두 DB 연결 사이의 실제 동시 철회 레이스는 별도 통합 테스트로 검증하지 않았고, 공통 `FOR SHARE` 잠금 유지와 공통 서비스 재검사 및 조회 직전 철회 모의 테스트로 계약을 확인했다.

## AI-8 현재 구현 범위 최종 통합 검증 (2026-12-07)

AI-1~AI-6만 검증한다. AI-7 의견·응대 초안은 정책 및 공통 서비스 확정 이후로 보류한다. 기존 70개에 격리 DB 신규 테스트 3개(실제 세션 쿠키의 계정·매장 전환과 소속 철회, 다중 Function Calling 및 갱신 후 재조회, 실제 두 DB 연결의 결제 조회 중 동시 권한 철회)를 추가해 총 **73개 통과, 실패 0, 건너뜀 0**. 권한 경합 테스트는 `*_test` DB에 가상 계정·매장·고객을 일시적으로 커밋한 뒤 `finally`에서 제거한다. 철회 UPDATE가 조회 중 행 잠금으로 거부된 후 조회 종료 시 반영되고, 다음 호출이 403이 되는 것을 확인했다. 대체 모델만 사용하고 실제 OpenAI 및 프론트엔드는 연결하지 않았다.

현재 API는 인증된 `POST /ai/chat` 한 건 단위로 동작하며 고객/매장 모드, 각 요청의 세션·매장 권한, 개별 도구의 소속·권한을 재검사한다. 서버가 소유권을 확인할 수 없는 클라이언트 `history`는 모델에 보내지 않고 `history_used: false`로 반환한다. 따라서 서버 대화 ID·영구 저장·기록 조회·재접속 복원 및 이전 질문의 맥락 재사용은 **미구현**이다. `ui_actions`는 화면 실행 결과가 아닌 제안이다. WRITE 도구는 미등록이며 예약·매장 변경을 실행하지 않는다. 모델 오류는 502, 시간 초과는 504, 미설정은 503으로 응답하고 현재 자동 재시도는 없다. 프론트엔드는 401 재로그인, 403 매장 권한 안내, 502/504 수동 재시도, 로그아웃·계정·매장 전환 시 문맥 폐기를 처리해야 한다. 프론트엔드 초기화만으로 서버 대화 소유권을 증명할 수는 없다.

공통 DB·서비스 협의: 계정·매장·모드별 대화 소유권과 저장·복원을 위한 세션/메시지 계약, 고객 본인 방문 상태·종료 시각 공개, 매장 고객 결제 GET의 `crm.customers.read` 단독 접근과 AI의 `pos.manage` 추가 요구 차이. AI-5 평균/예상 웨이팅과 AI-6 기간 집계는 기존 보류 상태다.
