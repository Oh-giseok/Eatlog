# AI 챗봇 API — AI-1~AI-3 (C13/M16)

고객·매장 챗봇의 1차 백엔드 계약이다. 대화 영구 저장·복원, 업무 데이터 조회 및 실제 변경은 아직 제공하지 않는다. 팀장님 인계 사양은 [통합 사양서](../team/ai-chatbot-specification-2026-12-07.md)를 참조한다.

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

Registry는 고객과 매장별 허용 `ui_action`만 제공한다. `open_page`, `set_filter`는 화면 명령 제안이며 실제 이동·업무 실행 완료가 아니다. 범위 밖 페이지, 임의 JavaScript, 매장 ID가 포함된 이동은 거부한다. 데이터 조회 도구와 실제 WRITE는 등록되어 있지 않다. `tools.py`는 후속 공통 서비스 검증 후 도구를 추가하기 위한 빈 자리다.

모델은 환경변수 `OPENAI_API_KEY`, `EATLOG_OPENAI_MODEL`을 사용한다. Responses API와 기존 매장 답변 모드 설정을 유지하나 팀의 최종 모델·비용·보존 정책은 미결정이다. API key는 코드나 로그에 넣지 않는다. 전화·이메일·일부 인증값은 정규식 등으로 최소화하지만 개인정보를 완전히 탐지하는 방식은 아니다. 최대 도구 호출 8회와 45초 처리 예산을 사용한다. 저장된 대화·승인 기록과 원자적 멱등성은 구현하지 않는다.

## 후속 계약

대화 ID, 대화 저장·조회·복원과 계정·매장별 소유권은 공통 DB·세션 담당자와 협의하는 제안이다. AI-4~AI-7 조회 도구는 공통 매장·고객 API 및 권한 계약 준비·검증 후 순차 연결한다. AI-8은 실제 DB·권한 변경·프론트 연동 후 검증한다. 실제 예약·매장 변경 등 WRITE는 사용자 확인·권한/가용성 재검증·멱등성·감사 계약 전까지 비활성화한다. `/ai/store-customer/*` 개별 고객 분석 API는 현재 라우터에 노출하지 않는다.
