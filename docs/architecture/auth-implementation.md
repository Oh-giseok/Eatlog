# A01~A02 인증 구현 현황과 프론트 연동

## 2026-12-18 소셜 첫 가입 계약 변경

Google·Naver·Kakao OAuth 콜백이 처음 확인한 제공자 ID는 `auth_pending_social`의 짧은 가입 대기로 저장한다. 회원가입 화면(`apps/web/src/customer-pages.tsx`)은 이름·첫 이용 유형·필수 동의만 받고, 상단에 기존 EatLog 로고를 표시한다. `POST /auth/social/complete`(`apps/api/src/eatlog_api/social.py`)는 대기 쿠키를 재검증해 `accounts`, `account_profiles`, `auth_identities`, `auth_sessions`를 한 트랜잭션으로 생성한다. mock 코드와 검증 티켓은 이 경로에서 사용하지 않으며 새 마이그레이션은 필요 없다. 기존 계정의 명시적 제공자 연결은 유지한다. 같은 제공자의 ID는 DB 유일 제약으로 중복 가입할 수 없으나, 서로 다른 제공자 ID가 동일인인지 확인할 수 없어 자동 병합·중복 차단은 **미구현**이다. 아래 2026-12-04 설명과 mock 테스트 절차는 당시 구현 기록이다. [검증 V01](../requirements/verification-scenarios.md).

## 2026-12-04 소셜 전환 진행 상황

- **A01 화면/흐름:** 공통 시작 화면의 Google·Naver·Kakao 버튼을 `GET /auth/{provider}/start`에 연결했다. 콜백의 `authenticated`, `signup_required`, `linked`, `cancelled` 상태를 고객 화면에 반영했다. 첫 가입은 mock 코드로 `POST /auth/identity/mock`의 티켓을 받은 뒤 `POST /auth/social/complete`로 계정과 세션을 만든다. 기존 계정은 로그인 후 계정 화면에서 `GET /auth/{provider}/link`를 선택한다.
- **A02 권한:** 로그인 세션으로 `GET /auth/me`의 매장 목록을 받고, CRM 진입 전 `GET /auth/stores/{store_id}/access`를 다시 확인한다. 매장 소속은 `store_staff`에 유지한다.
- **데이터:** `accounts`, `auth_identities`, `account_person_keys`, `auth_oauth_flows`, `auth_pending_social`, `auth_sessions`, `store_staff`의 기존 테이블과 제약을 사용한다. 스키마 변경은 없어 신규 마이그레이션이 필요하지 않다. 현재 운영 개발 DB의 기존 로컬 전용 계정 3개는 그대로 보존한다. 소셜 ID는 이메일 일치로 자동 연결하지 않는다.
- **이행 경로:** `POST /auth/local/signup`, `/login`, `/link`는 `EATLOG_AUTH_DEV_MODE=1`과 `EATLOG_LEGACY_AUTH_ENABLED=1`을 모두 지정한 경우에만 허용한다. mock 확인은 전자만 요구한다. 기존 로컬 계정은 개발 빌드의 이전 로그인으로 접속한 뒤 계정 화면에서 소셜 수단을 명시적으로 연결할 수 있다. 기존 3개 계정의 실제 연결과 로컬 개발 경로 제거는 완료 전이다.
- **V01 검증:** 웹 빌드 성공, 인증 계약 단위 테스트 5건, 별도 테스트 DB의 소셜 신규 가입·재로그인·로그아웃 및 기존 계정 명시적 연결·매장 소속 보존 통합 테스트 2건, 기존 인증 통합 테스트 5건 통과. 소셜 통합 테스트는 제공자 코드 교환만 가짜 응답으로 대체하고 실제 DB·API·쿠키를 사용했다. 로컬 API·웹은 HTTP 200, 웹 경유 세 제공자 시작 요청은 각각 HTTP 307과 예상 제공자 호스트·콜백 URL을 확인했다. 기석형님 `e8ca659` 병합 후 웹 빌드, 고객 DB 조회 테스트 5건, Edge headless 로그인 화면 렌더링을 확인했다. 실제 Google·Naver 계정 로그인·콜백 왕복과 기존 로컬 계정 이행은 미완료다.
- **실제 제공자 초기 오류(2026-12-04):** 카카오 로그인 화면에서 `http://localhost:8000/auth/kakao/callback`이 등록되지 않은 리다이렉트 URI라는 오류가 확인됐다. 이후 이 주소로 신규 가입이 완료됐다. 로컬 API 프로세스의 제공자 토큰 서버 네트워크 차단도 확인해 접속 가능한 환경으로 재실행했다. 인증 코드·state·비밀 키는 문서에 기록하지 않는다.
- **카카오 가입 확인(2026-12-04):** 개발 DB를 읽기 전용 집계한 결과 `accounts` 4건 중 소셜 전용 1건, `auth_identities`의 Kakao 1건과 기존 로컬 3건을 확인했다. 실제 Kakao 콜백을 통한 신규 가입 결과가 저장된 상태다. 기존 로컬 계정 3건의 소셜 연결은 아직 없다. 세션 재로그인과 다른 제공자 검증은 별도로 남는다.

아래 2026-12-03 로컬 가입·로그인 설명은 당시 구현 기록이다. 현재 목표와 단계별 완료 조건은 [소셜 전환 사양서](social-only-auth-transition.md)를 따른다.

> 2026-12-04 소셜 전환의 0·1단계 점검 결과와 현재 제한은 [실행 기록](social-auth-baseline-2026-12-04.md)을 따른다. 아래 로컬 가입·로그인 내용은 기존 구현 현황이며 현재 목표가 아니다.

갱신일: 2026-12-03. 기준: [공통 인증 계약](auth-contract.md), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [논리 ERD](data-model.md). A01~A02의 DB·모의 신분·가입·로그인·모드 분기를 로컬 PostgreSQL에서 검증했다. 웹의 로컬 가입·로그인·세션·매장 분기를 연결하고 Chrome headless로 주요 화면 흐름을 검증했다. Google·Naver·Kakao 실제 제공자 왕복과 복수 매장 선택은 남아 있으므로 전체 기능은 **부분 구현**이다. 실제 본인확인 API는 이 학원 프로젝트에서 사용하지 않는다.

## 구현한 DB 경계

`database/migrations/0001_auth.sql`은 논리 ERD의 `accounts`, `auth_identities`, `account_profiles`, `identity_verifications`, `stores`, `store_staff` 중 A01~A02에 필요한 열을 담는다. `auth_sessions`, `auth_verification_tickets`, `account_person_keys`, `auth_oauth_flows`, `auth_pending_social`은 인증 흐름에 필요한 물리 확장이다. `0002_mock_people.sql`은 서버가 관리하는 가상 인물 명부를, `0003_mock_person_uniqueness.sql`은 티켓과 계정 키의 가상 인물 FK·유일성을 추가한다. `store_customers`와 익명 방문은 서비스 계정으로 만들지 않는다.

`account_person_keys.mock_person_id`와 `(key_scope, key_digest)`에 DB 유일성 제약을 둔다. `auth_mock_people.id`는 시드에서 만들고 가입 요청으로 생성하지 않는다. 가상 인물 ID 자체를 계정에 연결하고 HMAC 조회 키도 저장하므로 로컬 비밀값이 바뀌어도 중복 생성이 막힌다. 원본 증명 코드는 `.private/mock-auth-fixtures.json`에만, DB에는 해시만 저장한다. 따라서 같은 가상 인물의 다른 이메일·로그인 수단 가입은 막지만 실제 사람의 신분 확인을 주장하지 않는다.

## 실행 순서

1. PostgreSQL을 실행하고 `DATABASE_URL`과 `EATLOG_PERSON_KEY_SECRET`(임의의 32자 이상 비밀값)을 환경 변수로 지정한다.
2. `apps/api`에서 `uv sync`를 실행한다. 저장소 루트에서 `uv run --project apps/api python scripts/migrate_auth.py`로 마이그레이션을 적용한다.
3. 로컬 가상 인물 테스트에 `EATLOG_AUTH_DEV_MODE=1`, `EATLOG_COOKIE_SECURE=0`을 지정하고 `uv run --project apps/api python scripts/seed_mock_auth.py`를 실행한다. 이때 생성된 증명 코드·계정 비밀번호는 무시된 `.private/mock-auth-fixtures.json`에만 저장한다. 스크립트를 다시 실행해도 고객/매장 계정이 늘어나지 않는다.
4. `uv run --project apps/api uvicorn eatlog_api.main:app --reload`로 API를 실행한다. `/auth/identity/mock`에 시드 파일의 `{ "proof_code": "..." }`를 보내 받은 티켓으로 `/auth/local/signup`을 호출한다. 요청자가 적은 임의 별명은 확인값으로 사용하지 않는다.

`.env.example`은 변수 목록일 뿐 자동 로드되지 않는다. 실제 자격증명·본인확인 원문 값은 저장소에 넣지 않는다. Docker 데몬이나 PostgreSQL이 없는 환경에서는 마이그레이션을 검증할 수 없다.

## 실제 실행 검증

- `uv run --project apps/api python scripts/migrate_auth.py`: 개발용 `eatlog` DB와 별도 `eatlog_auth_test` DB에 `0001_auth.sql`·`0002_mock_people.sql`·`0003_mock_person_uniqueness.sql` 적용 성공. 재실행 시 적용 이력 재사용.
- `uv run --project apps/api python scripts/seed_mock_auth.py`: 가상 고객 계정은 소속 매장 0개, 매장 계정은 유효한 소속 1개로 조회. 재실행도 동일 결과.
- `uv run --project apps/api python -m unittest discover -s tests -p test_auth_contract.py -v`: 인증 필요·미설정 업체·개발용 검증 차단·출처 거부 4건 통과.
- `uv run --project apps/api python tests/integration_auth.py -v` (`EATLOG_TEST_DATABASE_URL` 지정): 미등록 코드 거부, 로컬 가상 회원 가입·동일인 재가입 차단·세션·매장 접근/소속 철회, 소셜 첫 가입의 다른 제공자 동일인 중복 차단·모의 제공자 응답 후 명시적 연결, 같은 인물의 동시 가입 두 요청 중 한 건만 성공, 로컬 비밀값 변경 후에도 같은 가상 인물 중복 차단, 총 5개 통합 시나리오 통과.
- `uv run --project apps/api python tests/smoke_seed_auth.py`: 시드된 고객/매장 계정의 로그인·조회·허용 매장/타 매장 거부·로그아웃·기존 가상 인물 재가입 차단 통과.
- Google·Naver·Kakao OAuth의 실제 제공자 왕복은 앱 자격증명이 없어 실행하지 않았다. 프론트 화면도 다른 담당자의 작업으로 남아 있다.

## 오기석 프론트 연동 계약

공통 시작 화면에서 회원가입과 로그인을 함께 제공한다. 다음 경로는 현 구현 기준이며 `fetch`에 `credentials: 'include'`를 사용한다.

| 사용자 동작 | API/화면 처리 |
| --- | --- |
| 로컬 가입 | 시드된 가상 인물의 `proof_code`를 `/auth/identity/mock`에 전송 → `POST /auth/local/signup`; 입력: 이메일·비밀번호·표시 이름·`customer`/`store` 선호 모드·검증 티켓. 성공 시 서버 세션 쿠키와 `account_id` |
| 로컬 로그인 | `POST /auth/local/login` → 서버 세션 쿠키와 `account_id` |
| Google/Naver/Kakao | 브라우저를 `GET /auth/{provider}/start`로 이동. 기존 수단이면 `/auth?status=authenticated`로, 첫 사용이면 `/auth?status=signup_required`로 복귀 |
| 소셜 첫 가입 완료 | 본인확인 티켓과 표시 이름·선호 모드를 `POST /auth/social/complete`로 전송. 대기 토큰은 HttpOnly 쿠키로 자동 전달 |
| 기존 계정에 로그인 수단 추가 | 로그인 상태에서 `GET /auth/{provider}/link`; 로컬 수단은 `POST /auth/local/link` |
| 로그인 상태·매장 접근 | `GET /auth/me`로 계정·현재 접근 가능한 매장 목록 조회. `GET /auth/stores/{store_id}/access`로 선택 매장 재확인 |
| 로그아웃 | `POST /auth/logout`; 쿠키가 폐기되고 이후 보호 API는 401 |

가입 시 `PERSON_ALREADY_REGISTERED`가 오면 다른 계정을 만들거나 자동 병합하지 않는다. 기존 계정 로그인과 수단 연결을 안내한다. `LOCAL_IDENTITY_EXISTS`, `INVALID_VERIFICATION_TICKET`, `INVALID_CREDENTIALS`, `AUTH_REQUIRED`, `STORE_ACCESS_DENIED`, `PROVIDER_NOT_CONFIGURED`도 별도 상태로 표시한다. 오류 본문은 `{ "error": { "code": "...", "message": "..." } }`이다.

이 프로젝트의 본인확인 화면은 mock 증명 코드 입력/선택 상태와 실패·기가입 안내를 표시한다. PASS·토스인증·인증서 API 버튼은 배치하지 않는다. 소셜 로그인은 본인확인과 별개의 로그인 수단이며 앱 등록·Client ID/Secret이 있어야 외부 인증을 완료할 수 있다.

## 남은 통합 작업

- 웹 `apps/web/src/auth-client.ts`는 Vite의 `/api` 프록시로 현재 인증 API를 호출한다. 시작·새로고침 때 `/auth/me`를 확인하고 비로그인은 로그인/가입 화면으로 이동한다. CRM은 `/auth/me`의 `available_stores`와 `/auth/stores/{store_id}/access`를 확인한 뒤 연다. Chrome headless에서 고객/매장 로그인 버튼·재접속·로그아웃·비로그인 CRM 주소 차단·중복 가입 안내를 검증했다.
- 로컬 가입 화면은 기존 배치를 유지하며 가입 버튼을 누를 때 브라우저 입력창으로 서버 시드 가상 인물의 증명 코드를 받는다. PASS·토스·인증서 API는 호출하지 않는다. 로컬 `.env`의 `EATLOG_AUTH_DEV_MODE=1`, 32자 이상 `EATLOG_PERSON_KEY_SECRET`, `EATLOG_COOKIE_SECURE=0`이 필요하다. 원본 증명 코드는 무시된 `.private/mock-auth-fixtures.json`에만 둔다.

- 서버가 시드한 가상 인물 명부와 팀의 테스트 코드 배포 방식을 맞춘다. `.private` 원본 코드는 커밋하지 않는다.
- 프론트에는 `/auth/me` 세션 확인, 로컬 로그인·mock 티켓 가입, 현재 매장 목록 기반 모드 분기와 매장 권한 재확인 화면을 연결했다. 현재 브랜치에서 별도 실행 검증은 하지 않았다.
- 매장 등록·소속 생성 API가 없으므로 매장 등록 화면은 매장명·주소 입력 확인만 제공한다. 제출해도 DB의 매장이나 `store_staff` 소속은 생성하지 않으며, 실제 등록 후 CRM 진입은 API 계약·구현 뒤 연결해야 한다.
- 팀과 세션 만료·배포 도메인·CSRF 세부 설정을 확정한다. 현재 값은 로컬 구현 기본값이다.
- Google·Naver·Kakao 앱 자격증명이 준비되면 OAuth 제공자 왕복을 추가 검증한다. 실제 본인확인 API 검증은 이 프로젝트 범위에 없다.
