# A01~A02 소셜 전환 0·1단계 실행 기록

> 후속 확인(2026-12-04): 아래 표는 최초 점검 시점의 기록이다. 이후 개발 DB에서 Kakao 소셜 전용 계정 1건이 확인됐다. 최신 상태는 [인증 구현 현황](auth-implementation.md)을 따른다.

점검일: 2026-12-04 (Asia/Seoul). 범위: [전환 사양서](social-only-auth-transition.md)의 0. 계약·기준선, 1. 개발용 제공자 설정. **코드·설정·기존 DB 기준선 확인 완료, 제공자 실제 왕복은 대기**. 이 문서는 현재 상태의 증거이며 새 인증 기능 완료 보고가 아니다.

## 0. 계약·기준선

| 항목 | 확인된 구현 | 전환 시 처리 |
| --- | --- | --- |
| A01 공통 화면 | `customer-pages.tsx`의 Google·Naver·Kakao 버튼은 안내 문구만 표시. 이메일/비밀번호 로그인·가입과 mock 입력은 동작 | 세 소셜 버튼을 실제 시작 경로에 연결하고 로컬 입력 제거. callback의 `status` 처리와 첫 소셜 가입 화면은 4단계 작업 |
| 비로그인 진입·A02 모드 | `main.tsx`는 `/auth/me`를 조회해 비로그인을 로그인 화면으로 이동. 매장 진입은 `/auth/stores/{store_id}/access`로 확인 | 소셜 복귀 뒤 같은 세션 조회 사용. `preferred_mode`만으로 매장 접근 허용하지 않음 |
| 로컬 API | `POST /auth/local/signup`, `/login`, `/link`가 현재 활성. `POST /auth/identity/mock`은 `EATLOG_AUTH_DEV_MODE=1`일 때만 사용 | 기존 계정 연결·이행 후 로컬 세 경로 중단. mock은 유지 |
| 소셜 API | `GET /auth/{provider}/start`, `/callback`, `/link`, `POST /auth/social/complete`가 등록됨. callback은 `authenticated`, `signup_required`, `linked`, `cancelled`로 웹에 복귀 | 실제 제공자 왕복과 가입·연결 UI 연결 전까지 부분 구현. 다른 제공자의 ID를 이메일·이름으로 자동 연결하지 않음 |
| 오류·쿠키 | API 오류는 `{ "error": { "code", "message" } }`. 미설정 제공자는 503 `PROVIDER_NOT_CONFIGURED`, 가입 중복은 409 `PERSON_ALREADY_REGISTERED`. OAuth state·가입 대기는 각 10분, 서버 세션은 `EATLOG_SESSION_SECONDS`(현재 기본 604800초)와 HttpOnly 쿠키. 로컬 HTTP에서는 `EATLOG_COOKIE_SECURE=0` | 프론트에 취소·만료·중복 상태 표시. 실제 세 제공자의 응답·쿠키 왕복 검증 필요 |
| 물리 DB | `auth_identities`는 `local/google/naver/kakao`와 `(provider, provider_subject)` 유일 제약을 지원. `account_person_keys.mock_person_id` 유일 제약 존재. `auth_oauth_flows`·`auth_pending_social`·`auth_sessions` 존재 | 2단계에서 기존 계정의 **같은 `account_id`**에 소셜 수단 연결. 신규 테이블 선행 불필요. 로컬 행·계정 삭제 금지 |
| mock 시드 | `.private`에 가상 인물 4명과 고객·매장 계정용 로컬 자격증명 2건을 생성하는 시드 구조. 원본 코드는 추적 대상에서 제외 | 2·5단계에서 로컬 비밀번호 없이 테스트 가능한 시드/인계 방식으로 변경. 실제 DB 행 수로 오인하지 않음 |

처음 점검할 때는 Docker 데몬이 꺼져 DB 수를 읽지 못했다. 사용자의 2026-12-04 요청에 따라 Docker Desktop과 프로젝트 PostgreSQL 컨테이너를 시작했고, 컨테이너 `healthy` 및 `localhost:5432` 연결을 확인했다. `scripts/migrate_auth.py`를 실행한 결과 **0001~0008이 모두 이미 적용**되어 신규 적용은 없었다. [읽기 전용 집계 스크립트](../../scripts/audit_social_auth.py)의 실제 DB 결과는 아래와 같다. 계정 ID·이메일·코드·비밀값은 조회 결과로 출력하지 않는다.

| 집계 | 실제 값 |
| --- | ---: |
| 서비스 계정 전체 | 3 |
| 로컬 로그인만 있는 계정 | 3 |
| 로컬+소셜 연결 계정 / 소셜 전용 계정 / 로그인 수단 없는 계정 | 0 / 0 / 0 |
| mock 인물 키가 없는 로컬 전용 계정 | 0 |
| 매장 직원 소속이 있는 로컬 전용 계정 | 1 |
| 예약 / 웨이팅 / 방문이 연결된 로컬 전용 계정 | 0 / 0 / 0 |

같은 집계를 재실행하려면 저장소 루트에서 아래를 실행한다.

```powershell
Get-Content .env | ForEach-Object { if ($_ -match '^([A-Z][A-Z0-9_]*)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
& apps/api/.venv/Scripts/python.exe scripts/audit_social_auth.py
```

현재 이행 대상은 **로컬 전용 3계정**이며, 그중 **1계정은 매장 소속**이 있어 같은 `account_id`를 유지해야 한다. 계정별 실제 소셜 연결 방식은 [결정 목록](../decisions/open-questions.md)에 남긴다. 소셜 연결 전 로컬 로그인을 중단하지 않는다.

## 1. 개발용 제공자 설정

로컬 기준 호스트는 **`localhost`**로 통일한다. 웹은 `http://localhost:5173`, API는 `http://localhost:8000`, 웹 복귀 주소는 `http://localhost:5173/?page=login`이다. `127.0.0.1`과 `localhost`를 섞으면 브라우저 쿠키 호스트가 달라져 재로그인 상태를 잃을 수 있다. `.env.example`, 현재 무시된 로컬 `.env`, 백엔드 기본 웹 복귀 주소, README의 브라우저 주소를 이 기준에 맞췄다. Vite의 `/api` 프록시는 API의 8000번 포트를 사용한다.

| 제공자 | 앱에 등록할 정확한 Redirect URI | 현재 로컬 자격증명 | 외부 설정 |
| --- | --- | --- | --- |
| Google | `http://localhost:8000/auth/google/callback` | ID·secret 입력 확인 | 사용자 앱 설정 완료 보고. 백엔드 시작→Google 로그인 화면 확인; 실제 계정 로그인·콜백은 미검증 |
| Naver | `http://localhost:8000/auth/naver/callback` | ID·secret 입력 확인 | 사용자 앱 설정 완료 보고. 백엔드 시작→네이버 로그인 화면 확인; 실제 계정 로그인·콜백은 미검증 |
| Kakao | `http://localhost:8000/auth/kakao/callback` | REST API 키·secret 입력 확인 | Kakao Login 활성화·REST API Redirect URI 등록은 사용자 완료 보고. 백엔드 시작→카카오 로그인 화면 이동 확인; 실제 계정 동의·콜백은 미검증 |

각 앱에서 발급한 ID·secret은 개인 `.env`의 `EATLOG_{GOOGLE|NAVER|KAKAO}_CLIENT_ID`와 `..._CLIENT_SECRET`에 입력한다. 이 파일과 `.private`는 Git에서 무시된다. 키를 문서·채팅·커밋에 붙이지 않는다. `EATLOG_API_PUBLIC_URL`을 바꾸면 제공자에 등록한 콜백도 **정확히 같은 주소**로 바꿔야 한다. 앱 생성과 키 발급은 각 제공자 계정의 소유자가 한다.

**배포 없이 로컬 테스트 가능:** Google은 localhost HTTP redirect를 개발 예외로 허용한다. Kakao 문서는 localhost 콜백 예시를 제공한다. Naver는 사전 검수 전에도 등록된 관리자·테스터 계정의 개발 테스트를 허용한다. 실제 동작은 해당 앱 설정·키를 갖춘 뒤 확인한다. 공식 근거: [Google OAuth](https://developers.google.com/identity/protocols/oauth2/web-server), [Naver 사전 검수](https://developers.naver.com/docs/login/verify/verify.md), [Kakao Login FAQ](https://developers.kakao.com/docs/en/kakaologin/faq), [Kakao 설정](https://developers.kakao.com/docs/en/kakaologin/prerequisite).

## 실행 결과와 다음 관문

- 초기 점검 때 세 제공자 ID·secret 6개가 모두 비어 있었다. 이후 사용자가 Kakao·Naver·Google 값을 로컬 `.env`에 입력했고, 세 제공자의 ID·secret 설정 여부와 Git 무시 상태를 값 노출 없이 확인했다. `/auth/google/start`의 미설정 503을 포함한 인증 계약 테스트 4건은 당시 통과했다.
- `GET /auth/kakao/start`는 307과 `kauth.kakao.com` 대상 주소, 등록 예정 콜백 `http://localhost:8000/auth/kakao/callback`, state 쿠키를 반환했다. 실제 카카오 인증 서버는 302로 `accounts.kakao.com/login`에 보냈다. **로그인·동의 후 콜백과 EatLog 세션 발급은 아직 확인하지 않았다.**
- `GET /auth/naver/start`는 307과 `nid.naver.com` 대상 주소, 콜백 `http://localhost:8000/auth/naver/callback`, state 쿠키를 반환했다. 네이버 서버는 HTTP 200의 `NAVER 로그인` 페이지를 반환했고 알려진 클라이언트·콜백 오류 표시는 없었다. **로그인·동의 후 콜백과 EatLog 세션 발급은 아직 확인하지 않았다.**
- `GET /auth/google/start`는 307과 `accounts.google.com` 대상 주소, 콜백 `http://localhost:8000/auth/google/callback`, state 쿠키를 반환했다. Google 서버는 HTTP 200의 `Sign in - Google Accounts` 페이지를 반환했고 `redirect_uri_mismatch`·`invalid_client` 표시는 없었다. **로그인·동의 후 콜백과 EatLog 세션 발급은 아직 확인하지 않았다.**
- 임시 **가짜 설정값**으로 백엔드가 만드는 세 콜백 주소와 `signup_required` 웹 복귀 주소를 확인했다. 이는 외부 인증 성공 시험이 아니다.
- 처음에는 DB 집계가 연결 실패로 종료됐으나 Docker 시작 후 재실행하여 위의 실제 집계를 확보했다. **0단계 기준선은 완료**, **1단계 세 제공자 자격증명·시작 경로 확인 완료, 실제 계정 로그인·콜백 왕복 대기**다.
- 제공자별 키 설정 후 시작→동의→callback→기존 계정 로그인/첫 가입 대기→mock 가입→재로그인까지 각각 확인한다. 소셜 수단을 기존 로컬 계정에 연결하기 전에는 3단계의 로컬 로그인 중단을 실행하지 않는다.
