# AI WRITE 승인 및 실행 계약 협의안

상태: 팀장 검토 전. 이 문서는 Migration 파일이 아니며 DB에 적용하지 않는다.

## 현재 구현

- 기존 예약/웨이팅 서비스 9개 매핑은 `write_executor.py`의 내부 어댑터에만 존재한다.
- `execute_approved_write`는 모든 요청을 403 `AI_WRITE_DISABLED`로 차단한다. 라우터 또는 모델 도구가 내부 어댑터를 호출하지 않는다.
- `prepare_write_preview`는 인증된 `/ai/sessions/{session_id}/messages` 및 `/messages/stream`에서만 활성화된다. 기존 `write_prepare.py`로 검증하며 DB 업무 데이터는 변경하지 않는다.
- `confirmations`는 실행 불가능한 스냅샷이다. `confirmation_id=null`, `execution_available=false`를 유지한다. 현행 프론트는 아직 이 필드를 렌더링하지 않는다.
- 매장 고객 이름은 저장/응답하는 확인 스냅샷에서 제외한다. 매장 권한이 취소된 경우 기존 확인 데이터를 재조회하지 못하도록 한다. 고객용 본인 이름은 기존 prepare 결과에 한해 유지한다.
- 기존 Migration 0019, 0020과 기존 READ 등록 목록은 변경하지 않는다.

## 협의할 핵심 사항

현재 예약/웨이팅 서비스는 호출 내부에서 DB 연결과 트랜잭션을 직접 생성한다. 승인 소비와 업무 변경을 하나의 트랜잭션으로 묶을 수 없으며, 별도 트랜잭션으로 검증한 스냅샷은 실제 변경 전까지 바뀔 수 있다. 이 상태로 자동 실행을 활성화하면 실행 직후 응답 저장 실패 또는 충돌 시 중복 실행/잘못된 대상 변경 가능성이 있다.

권장 계약: 기존 서비스의 핵심 작업을 호출자가 제공한 동일한 연결/트랜잭션에서 실행하는 내부 함수로 분리한다. 기존 HTTP 라우터는 기존 방식으로 자체 트랜잭션을 열어 이 함수를 호출한다. AI 실행은 승인 행과 업무 대상 행을 잠그고 동일 연결에서 권한, 버전, 정책, 좌석 상태를 재검증한 후 동일 작업 함수를 호출한다. 공통 잠금 순서와 예약 지각 만료 처리의 별도 커밋 계약은 팀장과 추가 합의한다. 기존 서비스 직접 호출 어댑터는 이 계약을 충족하지 않으므로 지금은 연결 검증용으로만 사용한다.

## 제안 테이블 (검토용 SQL, 실행 금지)

```sql
CREATE TABLE ai_action_confirmations (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES ai_sessions(id) ON DELETE CASCADE,
    account_id uuid NOT NULL REFERENCES accounts(id),
    mode varchar(12) NOT NULL CHECK (mode IN ('customer', 'merchant')),
    store_id uuid REFERENCES stores(id),
    action varchar(40) NOT NULL CHECK (action IN (
        'create_reservation','change_reservation','cancel_reservation',
        'submit_waitlist','cancel_waitlist','call_waitlist','recall_waitlist',
        'admit_waitlist','admit_reservation'
    )),
    prepare_request_key uuid NOT NULL,
    decision_request_key uuid,
    payload jsonb NOT NULL,
    snapshot_digest char(64) NOT NULL,
    status varchar(12) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','cancelled','completed','rejected','expired')),
    result_json jsonb,
    error_code varchar(80),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT (now() + interval '5 minutes'),
    decided_at timestamptz,
    CHECK ((mode='merchant') = (store_id IS NOT NULL)),
    CHECK ((mode='customer') = (action IN ('create_reservation','change_reservation','cancel_reservation','submit_waitlist','cancel_waitlist'))),
    CHECK (expires_at > created_at AND expires_at <= created_at + interval '5 minutes'),
    CHECK ((status='pending' AND decided_at IS NULL AND decision_request_key IS NULL AND result_json IS NULL AND error_code IS NULL)
        OR (status='completed' AND decided_at IS NOT NULL AND decision_request_key IS NOT NULL AND result_json IS NOT NULL AND error_code IS NULL)
        OR (status IN ('cancelled','rejected','expired') AND decided_at IS NOT NULL AND result_json IS NULL)),
    UNIQUE (session_id, prepare_request_key),
    UNIQUE (session_id, decision_request_key)
);
CREATE UNIQUE INDEX ai_write_one_pending_per_session
    ON ai_action_confirmations(session_id) WHERE status='pending';
CREATE INDEX ai_write_confirmation_expiry_idx ON ai_action_confirmations(expires_at);
```

5분은 제안값이다. 신규 준비 전 만료된 pending 기록을 expired로 정리해야 한다. 세션 삭제에 따른 CASCADE와 별도 감사 메타데이터 보존 기간은 팀 정책에 맞춰 확정해야 한다. payload에는 검증된 action/UUID/시간/인원만 저장하고 이름, 전화번호, 이메일, 토큰, 대화 원문은 넣지 않는다. snapshot_digest에는 실제 대상 ID, 상태, 테이블 ID, 예약 시간, 인원, 정책 및 변경 감지에 필요한 버전 정보를 정규화해 포함한다. 사람이 볼 표시값만으로 지문을 구성하지 않는다.

## 제안 API

- 채팅 메시지: 서버가 새 pending 승인 레코드를 발급하고 확인 카드에 승인 ID/만료 시각을 제공한다. 동일 턴 재시도는 같은 승인 ID를 반환한다.
- `POST /ai/sessions/{session_id}/confirmations/{confirmation_id}/decision`: `{decision: "approve" | "cancel", request_key: UUID}`. 사용자 UI 클릭 전용. 모델 도구에 등록하지 않는다. 승인 대상 및 payload는 서버 DB에서만 읽는다.
- `GET /ai/sessions/{session_id}/confirmations/{confirmation_id}`: 인증된 소유자 및 현재 매장 권한 확인 후 처리 결과 조회. 타임아웃 후에는 상태 조회를 우선하고 임의로 새 승인을 만들어 실행하지 않는다.

## 승인 실행 계약

1. 세션 소유권 및 현재 유효기간 검사, 승인 행 잠금, 계정/모드/매장 동일성 검사.
2. 이미 처리된 동일 request_key에는 기존 결과만 반환. 다른 요청 키의 재실행은 차단.
3. 만료/취소/권한 철회/대상 변경은 실행하지 않는다. 확인 카드 생성 당시의 필드와 실제 실행 직전 데이터가 다르면 새 확인이 필요하다.
4. 승인 행 잠금과 업무 변경을 동일 DB 트랜잭션에 유지하고 결과 저장까지 원자적으로 커밋한다. 공통 서비스가 동일 트랜잭션을 지원하지 않으면 실행 경로를 계속 차단한다.
5. 도메인 오류 및 트랜잭션 실패 후 재시도/종료 정책을 구분한다. 확정 결과가 없는 경우 성공을 반환하지 않는다.
6. 승인 레코드에는 최소 결과 식별자와 상태만 저장하고, 감사 기록에는 실행 유형/상태/시각/오류 코드만 남긴다.

## 활성화 전 필수 검증

- 두 개 동시 승인 요청, 승인 응답 유실, 프로세스 종료, DB 롤백, 타 계정/매장 승인 ID 위조
- 직원 권한 철회, 세션 삭제/만료, 승인 만료, 승인 후 예약 조건 변경, 호출 후 좌석 변경
- 고객 5종 및 매장 4종의 실제 PostgreSQL 트랜잭션 테스트
- 지각 유예 만료 예약 입장의 새 테이블 지정 계약 및 별도 커밋 처리
- 프론트의 승인 버튼은 execution_available=true인 서버 확인 데이터에서만 활성화

## 승인 명칭 및 불확실한 실행 결과 (제안, 미구현)

논리 ERD의 테이블명에 맞춰 위 SQL 제안은 `ai_action_confirmations`로 표기한다. 이 테이블은 생성되지 않았으며 승인 상태 저장 API와 실제 WRITE 실행은 계속 비활성 상태다.

현재 서비스 어댑터가 별도 트랜잭션을 호출하는 구조에서는 연결 끊김이나 시간 초과 후 결과를 알 수 없는 요청을 자동 재실행하지 않는다. 먼저 서버의 실제 작업 상태를 확인하고, 확정할 수 없으면 불확실 상태를 유지하며 운영자가 확인하도록 한다. 향후 승인·실행을 연결하기 전에 서비스 트랜잭션과 멱등 키를 함께 설계해야 한다.
