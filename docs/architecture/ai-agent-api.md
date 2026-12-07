# AI 챗봇 API — AI-1~AI-3 (C13/M16)

2026-12-07 공통 DB·인증·업무 조회 대조 결과는 [AI·DB 0단계 문서](ai-db-stage-0-reconciliation-2026-12-07.md)에 기록했다. 서버 소유 대화 저장·복원은 [1~2단계 계약](ai-conversations-stage-1-2-contract.md)의 `/ai/sessions` 경로로 추가했다. 고객·매장 읽기 도구와 실행 기록은 [3~4단계 계약](ai-read-tools-and-audit-stage-3-4.md)에 기록했다.

고객·매장 챗봇의 1차 백엔드 계약이다. 기존 `/ai/chat`은 대화를 저장하지 않는다. 서버 소유 대화의 저장·복원은 별도 `/ai/sessions`에서 제공한다. 업무 데이터는 읽기 도구로 조회하며 실제 변경은 제공하지 않는다. 팀장님 인계 사양은 [통합 사양서](../team/ai-chatbot-specification-2026-12-07.md)를 참조한다.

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

Registry는 고객/매장별 읽기 도구와 `ui_action`을 제공한다. 읽기 도구는 인증 계정과 해당 매장의 세부 권한을 매번 검사한다. `open_page`, `set_filter`는 화면 명령 제안이며 실제 이동·업무 실행 완료가 아니다. 범위 밖 페이지, 임의 JavaScript, 매장 ID가 포함된 이동은 거부한다. 실제 WRITE는 등록되어 있지 않다. 자세한 목록은 [3~4단계 계약](ai-read-tools-and-audit-stage-3-4.md)을 따른다.

2026-12-07 지수님 작업본 통합: 기존 공개 매장·본인 기록·매장 집계 도구에 공개 상세의 메뉴·영업정보 제한 조회, 본인 예약·웨이팅·방문 단건, 예약 가능 좌석 스냅샷, 매장 예약·웨이팅·방문·CRM 고객의 제한된 목록/단건, 별도 `crm.customers.read`와 `pos.manage`가 필요한 명시적 개인 귀속 결제 조회를 추가했다. 매장 도구의 계정·매장 범위는 인증 요청에서만 받고 각 공통 서비스가 소속·권한을 다시 확인한다. AI-7의 불편 접수는 본인 상태/매장 건수만 제공하며 의견 답변 초안·발송은 구현하지 않았다. `/ai/sessions`의 저장·재시도 보호와 30일 실행 기록도 유지한다. [통합 읽기 도구 계약](ai-read-tools-and-audit-stage-3-4.md)을 참조한다.

모델은 환경변수 `OPENAI_API_KEY`, `EATLOG_OPENAI_MODEL`을 사용한다. Responses API와 기존 매장 답변 모드 설정을 유지하나 팀의 최종 모델·비용 정책은 미결정이다. API key는 코드나 로그에 넣지 않는다. 전화·이메일·일부 인증값은 정규식 등으로 최소화하지만 개인정보를 완전히 탐지하는 방식은 아니다. 최대 도구 호출 8회와 45초 처리 예산을 사용한다. 기존 `/ai/chat`의 대화 저장·멱등성은 제공하지 않으며 `/ai/sessions`는 별도 계약을 따른다. 승인 실행 기록은 구현하지 않았다.

## 후속 계약

서버 소유 대화 ID, 저장·조회·복원과 계정·매장별 소유권은 [1~2단계 계약](ai-conversations-stage-1-2-contract.md)에 구현했다. AI-4~AI-7의 읽기 도구는 [3~4단계 계약](ai-read-tools-and-audit-stage-3-4.md) 범위로 연결했다. AI-8의 프론트 연동은 후속 검증이다. 실제 예약·매장 변경 등 WRITE는 사용자 확인·권한/가용성 재검증·멱등성·감사 계약 전까지 비활성화한다. `/ai/store-customer/*` 개별 고객 분석 API는 현재 라우터에 노출하지 않는다.
