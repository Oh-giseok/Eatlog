# AI 3~4단계: 읽기 도구와 실행 기록

2026-12-07. C13/M16, 고객 검색·예약·웨이팅·방문·불편 접수 화면과 매장 CRM·불편 접수 화면의 AI 조회 계약. 화면 디자인과 실제 OpenAI 왕복은 이 단계의 검증 범위 밖이다.

## 3단계 읽기 도구

`/ai/chat`과 `/ai/sessions/{session_id}/messages`는 같은 역할별 도구 목록을 제공한다. 고객 기본 도구는 `search_stores`(공개 매장명·메뉴명 검색), `store_detail`(공개 상세), `my_reservations`, `my_waitlist`, `my_visits`, `my_complaints`다. 매장 기본 도구는 `store_sales_summary`(오늘·7일·30일), `store_customer_overview`(고객 수), `store_complaint_summary`(상태별 건수)다. 불편 접수 본문·제목과 CRM 개인 이름·연락처·메모는 모델에 제공하지 않는다.

지수님 통합 도구는 고객의 `search_public_stores`, `get_public_store_detail`, `my_reservation`, `my_waitlist_entry`, `reservation_floor_plan`, `my_visit`와 매장의 `get_own_store_operations`, `store_reservations`, `store_waitlist`, `store_reservation`, `store_waitlist_entry`, `store_visits`, `store_visit`, `store_customers`, `store_customer`, `store_customer_attributed_payments`다. 공개 매장 검색은 5건, 본인 예약·웨이팅·방문과 CRM 목록은 최대 20건으로 잘라 반환하고 결과가 더 있는지 표시한다. 단건은 매번 소유권 또는 매장 일치를 확인한다. `reservation_floor_plan`은 예약 완료가 아닌 가용성 스냅샷이다. 매장 개인 귀속 결제 조회는 `crm.customers.read`와 `pos.manage`를 모두 요구하며, 단체 결제를 개인 결제로 추정하지 않는다. 목록 상한은 공통 조회 서비스의 DB 조회 상한과 다를 수 있어 전체 기간 총계로 사용하지 않는다.

모델 인자에 계정 ID와 매장 CRM 대상 ID를 받지 않는다. 고객 조회는 서버 인증 계정 ID로 기존 본인 범위 쿼리를 실행한다. 매장 조회는 인증 요청의 매장 ID와 계정 ID를 사용해 도구 실행 때마다 `reports.read`, `crm.customers.read`, `complaints.read` 중 해당 권한과 매장 소속을 다시 검사한다. 검색·상세는 공개된 활성 매장만 조회한다. `WRITE` 도구는 비활성이다. UI 명령은 제안일 뿐이다.

## 4단계 실행 기록

`0020_ai_execution_audit.sql`의 `ai_execution_runs`, `ai_tool_events`에 호출 상태, 도구명, 시작·종료 시각, 모델 호출 횟수, 공급자가 제공한 입출력 토큰 수, 안전한 오류 코드만 저장한다. 계정·매장 범위와 내부 실행 ID를 연결해 추적하며 프롬프트·대화 원문·도구 인자·결과·공급자 응답 본문은 저장하지 않는다. 모델이 임의 도구명을 보낼 때 기록명은 `unknown`으로 정규화한다. 30일 만료 후 `scripts/purge_ai_sessions.py`가 대화와 함께 실행 기록을 삭제한다. 배포 환경에서 매일 실행해야 한다.

한 응답 내 같은 이름·인자의 반복 도구 호출은 `Budget`이 실행하지 않고 `duplicate` 이벤트로 기록한다. 세션 메시지 요청은 기존 `request_key`와 `ai_turns`로 재시도 때 모델·도구를 재실행하지 않는다. 기존 무상태 `/ai/chat`의 서로 다른 HTTP 요청 간 중복 방지는 제공하지 않는다. 읽기 도구만 제공하므로 데이터 변경 실행은 없다.

## 검증

전용 로컬 `_test` DB에 `0020` 적용 후 AI 관련 48개 테스트 통과. 계정 범위와 역할별 허용 목록, 매장 권한 거부·소속 철회·다른 매장 거부, 모델의 계정 ID 주입 거부, 요청 키 재시도, 메타데이터와 30일 보관을 확인했다. 임시 스키마의 전체 마이그레이션 검증 통과. 로컬 개발 DB에도 `0020` 적용. 실제 외부 모델·브라우저 화면 통합 검증은 후속 단계다.
