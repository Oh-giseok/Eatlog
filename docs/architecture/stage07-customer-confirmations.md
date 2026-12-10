# STAGE 07-1 고객 AI 업무 승인

## 실행 계약

고객 AI 세션에서 모델은 `prepare_write_preview`로 한 건의 실행 내용을 제안한다. 시간 선택은 빈 좌석 조회, 좌석 선택은 새 예약 미리보기로 이어진다. 기존 예약 인원 등 일부 조건만 바꿀 때는 본인의 현재 예약과 좌석 배정에서 생략한 조건을 채운다. 모델과 화면 모두 예약 생성·변경·취소 자체를 도구로 호출할 수 없다.

완료된 대화 턴의 `ai_turns.response_json`이 원본 요청, 매장 범위, 확인 당시의 상태를 보관한다. 내부 요청은 응답과 기록 조회에서 제외한다. 고객은 카드에서 표시된 조건을 확인한 뒤 승인하거나 철회한다. 결정 API는 다음 두 입력만 허용한다.

```http
POST /ai/sessions/{session_id}/confirmations/{turn_id}
Content-Type: application/json

{"decision":"confirm"}
```

철회 시 `cancel`을 보낸다. 서버는 쿠키로 확인한 계정과 대화 소유권, 세션 역할, 실행 대상, 만료 시각을 검사한다. 승인 시간은 발급 후 5분이다. 같은 세션에 더 최근 턴이 있으면 이전 요청은 조건을 다시 확인해야 한다. 이미 처리한 카드의 재전송에는 저장한 결과를 돌려준다.

승인 처리 시 세션과 턴을 잠근다. 예약·웨이팅은 기존 업무 서비스와 동일한 매장 잠금을 획득하고 정책과 좌석·업무 상태를 다시 조회한다. 기존 업무 서비스의 트랜잭션은 동일 PostgreSQL 연결의 세이브포인트에 참여한다. 업무 데이터, 승인 결과, 대화 내용이 함께 커밋되므로 장애 시 함께 롤백되거나 같은 영수증이 복원된다. 내 리뷰 수정·삭제, 일반 문의는 턴 ID를 업무 요청 키로도 사용한다.

## 연결한 업무

| 업무 | 기존 업무 서비스 | 승인 대상 |
|---|---|---|
| 예약 생성·변경·취소 | booking_writes의 등록된 create/change/cancel 계약 | 등록 매장의 좌석과 시간, 인원 또는 본인의 기존 예약 |
| 웨이팅 신청·취소 | booking_writes의 submit/cancel 계약 | 정책상 접수 가능한 인원 또는 본인의 대기 기록 |
| 일반 문의 | complaints.create_complaint | 공개 매장, 제목, 본문 |
| 리뷰 수정 | reviews.edit_review | 본인 리뷰의 별점·본문 변경 전후. 기존 증빙 유지 |
| 리뷰 삭제 | reviews.delete_review | 본인 리뷰의 별점과 본문. 기존 삭제·이력 정책 적용 |
| 알림 읽음 | notifications.mark_notification_read | 본인의 미확인 알림 |

리뷰 최초 등록은 방문 소유권 외에 영수증 한 장과 방문 사진 한 장 이상이 필요하다. 이번 챗봇에는 제출할 증빙을 고객이 선택해 승인하는 입력이 없다. 기존 리뷰 작성 화면을 사용한다. AI가 사진이나 영수증을 선택하거나 업로드하는 경로는 열지 않았다. 매장용 실행과 카카오 장소의 예약·웨이팅도 계속 차단한다.

## 구현과 검증 위치

| 경로 | 담당 내용 |
|---|---|
| apps/api/src/eatlog_api/domains/ai/agent.py, write_preview.py | 승인 준비 도구, 화면에서 선택한 시간·좌석과 대상 기록, 현재 예약 조건 보완 |
| apps/api/src/eatlog_api/domains/ai/sessions.py, presentation.py | 완료된 턴에 승인 저장, 기록 복원, 내부 요청의 응답 제외 |
| apps/api/src/eatlog_api/domains/ai/customer_decisions.py, customer_record_actions.py | 결정 엔드포인트, 잠금·재검증·결과 재사용, 추가 고객 업무 연결 |
| apps/api/src/eatlog_api/auth.py, main.py | 업무 트랜잭션의 연결 공유, 라우터 등록 |
| apps/api/src/eatlog_api/domains/booking/booking_storage.py, booking_writes.py, waitlist_reads.py 및 domains/ai/write_prepare.py | 승인 시 기존 연결로 조회·실행 |
| apps/api/src/eatlog_api/domains/complaints.py, notifications.py, reviews.py | 고객 업무 함수에서 승인 트랜잭션 참여 |
| apps/web/src/ai-chat.tsx, ai-chat-client.ts, ai-chat-parts.tsx, ai-chat.css | 시간·좌석·취소 대상 선택, 승인 카드, 철회·진행·결과·복원 표시 |
| tests/test_ai_customer_decisions_db.py | 격리 PostgreSQL에서 실제 업무 실행, 이중 승인, 실패 롤백, 만료, 계정 격리, 새 서버 프로세스 재전송 |
| tests/ai-store-results.test.mjs | 기존 READ 카드와 고객 승인·완료·매장 역할 렌더링 |
| docs/requirements/traceability.md | 고객 AI 흐름과 API·테스트 연결 |

## 화면 검수

격리 계정으로 매장을 선택한 뒤 “내일 2명이 예약할 수 있는 시간을 보여 주세요”라고 요청한다. 시간을 누르면 해당 시간의 좌석이 표시된다. 좌석을 고르면 매장·예약자·시간·인원·테이블이 표시된다. 철회 후 예약 목록과 확정 후 예약 목록을 각각 확인한다. 새로고침 뒤 완료 카드에는 확정 버튼이 없어야 한다.

“내 예약 인원만 3명으로 바꿔 주세요”, “이 매장에 2명 웨이팅 등록을 요청합니다”로 변경·신청을 검수한다. 접수할 수 있는 매장 상태에서만 신청 카드를 확인할 수 있다. 본인 예약과 웨이팅 목록에 여러 건이 있으면 대상 행의 취소 내용 확인 버튼을 사용한다.

## 2026-12-10 검증 기록

- 팀원 커밋 `7b6fd9a`로 로컬 main과 jisoo를 fast-forward했다. 19개 파일의 병합 전 복사본을 SHA-256으로 확인했다. 기존 stash 6개와 이번 복구용 stash를 보존했다.
- 병합 직후 백엔드 371건 중 368건 통과·전용 DB 대상 3건 건너뜀. 구현 후 378건 중 375건 통과·같은 3건 건너뜀. 별도로 `eatlog_ai4_test`에서 해당 3건 모두 통과했다. AI 268건은 기존 261건과 신규 7건이다. 별도 고객 백엔드 50건도 통과했다.
- 실제 gpt-6-luna가 예약 생성·변경·취소, 웨이팅 신청·취소, 일반 문의, 본인 리뷰 수정·삭제, 알림 읽음 처리 제안을 생성했다. 각 업무를 격리 DB에서 승인한 뒤 결과를 확인했다. 리뷰 수정은 기존 두 증빙을 보존했고 삭제 재요청은 기존 완료 상태를 반환했다.
- Chrome에서 실제 고객 화면의 시간 → 좌석 → 승인 → 완료와 새로고침 복원을 확인했다. 320px 시험 화면의 철회 후 예약은 0건이었다. 모바일 검수에서 좌석 카드가 시험 매장의 UTC 시간을 한국 시간으로 표시하는 문제를 확인해 매장 시간대를 전달하고 렌더링 회귀 검사를 추가했다.
- TypeScript, Vite 빌드, React 카드 렌더링 및 `git diff --check` 통과. Vite의 500kB 초과 청크 경고가 남는다. 실물 휴대폰과 모든 업무별 브라우저 클릭 조합은 별도로 검증하지 않았다.
