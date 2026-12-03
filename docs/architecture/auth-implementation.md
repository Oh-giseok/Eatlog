# A01~A02 인증 구현 현황과 프론트 연동

갱신일: 2026-12-03. 기준: [공통 인증 계약](auth-contract.md), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [논리 ERD](data-model.md). A01은 **부분 구현**이다. 로컬 PostgreSQL 컨테이너에서 인증 마이그레이션과 가입·로그인 검증을 실행했다. 실제 본인확인 제공자 연동·외부 OAuth 자격증명 검증은 완료되지 않았다.

## 구현한 DB 경계

`database/migrations/0001_auth.sql`은 논리 ERD의 `accounts`, `auth_identities`, `account_profiles`, `identity_verifications`, `stores`, `store_staff` 중 A01~A02에 필요한 열을 담는다. `auth_sessions`, `auth_verification_tickets`, `account_person_keys`, `auth_oauth_flows`, `auth_pending_social`은 인증 흐름에 필요한 물리 확장이다. `store_customers`와 익명 방문은 서비스 계정으로 만들지 않는다.

`account_person_keys(key_scope, key_digest)`에 DB 유일성 제약을 둔다. 검증된 사람 키는 서버의 HMAC 비밀값으로 보호해 저장한다. 같은 실인물이 PASS·토스인증·인증서 중 어느 방식을 사용해도 동일 키로 수렴하려면 업체가 반환하는 식별값과 사용 범위를 확인해야 한다. **현재는 실제 업체의 결과를 신뢰하는 경로가 없다.** 개발용 `eatlog-dev-person` 범위는 가상 인물 검증용이며 실명 확인을 보증하지 않는다.

## 실행 순서

1. PostgreSQL을 실행하고 `DATABASE_URL`과 `EATLOG_PERSON_KEY_SECRET`(임의의 32자 이상 비밀값)을 환경 변수로 지정한다.
2. `apps/api`에서 `uv sync`를 실행한다. 저장소 루트에서 `uv run --project apps/api python scripts/migrate_auth.py`로 마이그레이션을 적용한다.
3. 로컬 가상 인물 테스트에 한해 `EATLOG_AUTH_DEV_MODE=1`, `EATLOG_COOKIE_SECURE=0`을 지정한다. `uv run --project apps/api uvicorn eatlog_api.main:app --reload`로 API를 실행한다.
4. `/auth/identity/mock`에 `{ "person_alias": "fictional-person-1" }`을 보내 받은 티켓으로 `/auth/local/signup`을 호출한다. 이 경로는 개발 환경에서만 켜며, 실서비스 인증으로 해석하지 않는다.

`.env.example`은 변수 목록일 뿐 자동 로드되지 않는다. 실제 자격증명·본인확인 원문 값은 저장소에 넣지 않는다. Docker 데몬이나 PostgreSQL이 없는 환경에서는 마이그레이션을 검증할 수 없다.

## 실제 실행 검증

- `uv run --project apps/api python scripts/migrate_auth.py`: 개발용 `eatlog` DB와 별도 `eatlog_auth_test` DB에 `0001_auth.sql` 적용 성공. 테스트 DB 재실행 시 `already applied` 확인.
- `uv run --project apps/api python -m unittest discover -s tests -p test_auth_contract.py -v`: 인증 필요·미설정 업체·개발용 검증 차단·출처 거부 4건 통과.
- `uv run --project apps/api python tests/integration_auth.py -v` (`EATLOG_TEST_DATABASE_URL` 지정): 로컬 가상 회원 가입·동일인 재가입 차단·세션·매장 접근/소속 철회, 소셜 첫 가입의 다른 제공자 동일인 중복 차단·모의 제공자 응답 후 명시적 연결, 같은 인물의 동시 가입 두 요청 중 한 건만 성공, 총 3개 통합 시나리오 통과.
- Google·Naver·Kakao OAuth의 실제 제공자 왕복과 PASS/NICE·토스인증·인증서 검증은 자격증명이 없어 실행하지 않았다. 프론트 화면도 다른 담당자의 작업으로 남아 있다.

## 오기석 프론트 연동 계약

공통 시작 화면에서 회원가입과 로그인을 함께 제공한다. 다음 경로는 현 구현 기준이며 `fetch`에 `credentials: 'include'`를 사용한다.

| 사용자 동작 | API/화면 처리 |
| --- | --- |
| 로컬 가입 | 개발 시 `/auth/identity/mock` → `POST /auth/local/signup`; 입력: 이메일·비밀번호·표시 이름·`customer`/`store` 선호 모드·검증 티켓. 성공 시 서버 세션 쿠키와 `account_id` |
| 로컬 로그인 | `POST /auth/local/login` → 서버 세션 쿠키와 `account_id` |
| Google/Naver/Kakao | 브라우저를 `GET /auth/{provider}/start`로 이동. 기존 수단이면 `/auth?status=authenticated`로, 첫 사용이면 `/auth?status=signup_required`로 복귀 |
| 소셜 첫 가입 완료 | 본인확인 티켓과 표시 이름·선호 모드를 `POST /auth/social/complete`로 전송. 대기 토큰은 HttpOnly 쿠키로 자동 전달 |
| 기존 계정에 로그인 수단 추가 | 로그인 상태에서 `GET /auth/{provider}/link`; 로컬 수단은 `POST /auth/local/link` |
| 로그인 상태·매장 접근 | `GET /auth/me`로 계정·현재 접근 가능한 매장 목록 조회. `GET /auth/stores/{store_id}/access`로 선택 매장 재확인 |
| 로그아웃 | `POST /auth/logout`; 쿠키가 폐기되고 이후 보호 API는 401 |

가입 시 `PERSON_ALREADY_REGISTERED`가 오면 다른 계정을 만들거나 자동 병합하지 않는다. 기존 계정 로그인과 수단 연결을 안내한다. `LOCAL_IDENTITY_EXISTS`, `INVALID_VERIFICATION_TICKET`, `INVALID_CREDENTIALS`, `AUTH_REQUIRED`, `STORE_ACCESS_DENIED`, `PROVIDER_NOT_CONFIGURED`도 별도 상태로 표시한다. 오류 본문은 `{ "error": { "code": "...", "message": "..." } }`이다.

현재 실서비스 본인확인 버튼은 정상 완료로 연결하면 안 된다. PASS·토스인증·인증서 방식은 제공 업체별 SDK·API 계약 및 서버 결과 검증 후 `auth_verification_tickets` 발급 경로에 접속해야 한다. [토스 본인확인 공식 문서](https://auth-docs.toss.im/auth/integration_user.html)는 최종 결과 API 확인을 요구하고, [NICE 신청 안내](https://b2b.niceid.co.kr/inquiry)는 PASS 연동을 별도 서비스 계약으로 안내한다. 소셜 로그인도 앱 등록·Client ID/Secret이 있어야 외부 인증을 완료할 수 있다.

## 남은 통합 작업

- PASS/NICE·토스·인증서 중 사용할 업체/상품의 계약, 테스트 자격증명, 콜백 주소, 반환 CI/DI의 동일인 비교 가능성과 저장 허용 범위를 확인한다. 결과는 브라우저 제출값을 믿지 않고 서버에서 검증한다.
- 팀과 가입 직후 화면·세션 만료·배포 도메인·CSRF 세부 설정을 확정한다. 현재 값은 로컬 구현 기본값이다.
- 실제 OAuth 제공자 왕복과 PASS/NICE·토스인증·인증서 결과 검증을 추가 검증한다.
