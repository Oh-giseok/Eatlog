# 2026-12-04 소셜 인증·매장 등록·CRM 진입 통합본 인계

범위: A01 가입·로그인, A02 고객/매장 모드와 매장 등록→CRM 진입, M01 매장 등록. 화면 기준은 [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)의 1번 흐름과 2번 배치 참고안이다. 인증은 [인증 계약](../architecture/auth-contract.md), 매장 등록은 [등록·진입 사양](../architecture/store-onboarding-crm-contract.md), 검증은 [V01·V20](../requirements/verification-scenarios.md)을 따른다. CRM 대시보드의 실제 지표·목록과 예약·방문 화면 데이터 연결은 후속 작업이다.

## 소스트리에서 먼저 할 일

1. 자기 브랜치의 수정 파일을 먼저 커밋하거나 소스트리의 **스태시**로 보관한다. 수정 파일을 버리는 초기화·강제 푸시는 사용하지 않는다.
2. **Fetch**로 `origin/main`을 갱신한다. 자기 브랜치를 체크아웃하고 `origin/main`을 **Merge**한다. `main`에서 직접 작업 중이라면 `origin/main`을 Pull한다.
3. 보관한 작업이 있으면 복원하고, 같은 파일을 수정한 충돌만 화면별로 해결한다. 병합 후 API·웹 빌드와 자기 영역 테스트를 다시 실행한다. 이번 통합본은 기석형님의 `e8ca659`을 포함한 `main` 위에서 작성했지만, 각자의 미병합 로컬 변경까지 충돌이 없다고 보장할 수는 없다.

## 각자 로컬 환경 준비

프로젝트 루트에서 PowerShell로 실행한다. Docker Desktop을 먼저 켠다. 저장소의 `.env.example`을 참고해 **자기 로컬 `.env`**를 만들거나 기존 파일의 빠진 항목만 채운다. 이미 있는 `.env`와 `.private` 파일을 다른 사람 것으로 덮어쓰지 않는다.

```powershell
docker compose up -d postgres
Set-Location apps/api
uv sync --locked
Set-Location ../..
Get-Content .env | ForEach-Object { if ($_ -match '^([A-Z][A-Z0-9_]*)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
& apps/api/.venv/Scripts/python.exe scripts/migrate_auth.py
& apps/api/.venv/Scripts/python.exe scripts/seed_mock_auth.py
```

- `DATABASE_URL`은 자기 로컬 PostgreSQL을 가리킨다. `EATLOG_PERSON_KEY_SECRET`은 32자 이상의 안정적인 개인 개발용 값으로 정하고 시드 후 함부로 바꾸지 않는다. `EATLOG_AUTH_DEV_MODE=1`은 가상 인물 코드 확인에 필요하다. 로컬 HTTP에서는 `EATLOG_COOKIE_SECURE=0`을 사용한다.
- 정상 소셜 테스트의 `EATLOG_LEGACY_AUTH_ENABLED=0`이다. **기존 로컬 계정을 이전할 사람만** 임시로 `1`을 지정해 기존 계정에 로그인한 뒤 마이페이지에서 소셜 수단을 명시적으로 연결하고 다시 `0`으로 되돌린다. 이메일이 같다는 이유로 계정을 자동 합치지 않는다.
- 마이그레이션은 버전별로 적용되며 이미 적용한 파일은 건너뛴다. 이번 **매장 등록 변경에는 `0009_store_onboarding.sql`이 추가**됐다. 최신 `main`을 받은 뒤 위의 마이그레이션 명령을 자기 DB에서 실행한다. 새 로컬 DB에는 `0001`~`0009`가 순서대로 적용된다. 시드 명령은 자기 로컬 `.private/mock-auth-fixtures.json`에 가상 인물 코드를 보관한다. 이 파일과 코드·비밀번호를 Git이나 단체 채팅에 올리지 않는다. 시드는 로컬 고객·매장 계정도 만들며, 신규 소셜 가입에는 아직 계정에 연결되지 않은 `newcomer_*` 가상 인물 코드를 사용한다.

### 동규 작업본과 같은 기능 상태 만들기

1. 소스트리에서 최신 `origin/main`을 받은 뒤 병합된 커밋 `180b0f6`이 자신의 브랜치 이력에 포함됐는지 확인한다. 자기 미병합 변경이 있으면 먼저 보관하고 충돌을 해결한다.
2. `.env.example`을 기준으로 자기 PC의 `.env`에 `DATABASE_URL`, 안정적인 `EATLOG_PERSON_KEY_SECRET`(32자 이상), `EATLOG_AUTH_DEV_MODE=1`, 로컬 HTTP용 `EATLOG_COOKIE_SECURE=0`, `EATLOG_LEGACY_AUTH_ENABLED=0`, `EATLOG_API_PUBLIC_URL=http://localhost:8000`, `EATLOG_WEB_AUTH_URL=http://localhost:5173/?page=login`을 설정한다. 이 값은 **API를 실행하는 터미널에도** 로드해야 한다. 이미 사용 중인 DB의 개인 키를 바꾸면 기존 가상 인물의 연결 검증이 달라질 수 있으므로 보존한다.
3. 자기 소셜 개발 앱의 키·Secret과 **같은 앱에 등록한** `http://localhost:8000/auth/{provider}/callback`을 확인한다. 세 제공자를 모두 시험하려면 Google·Naver·Kakao 각각 설정이 필요하다. 키가 없는 제공자의 버튼은 정상 왕복을 검증할 수 없다. `5173`은 화면 주소이고 제공자 콜백 주소는 `8000`이다.
4. 마이그레이션 명령을 실행해 출력에 `applied: 0009_store_onboarding.sql` 또는 `already applied: 0009_store_onboarding.sql`이 있는지 확인한다. 그다음 시드를 실행한다. 시드의 `merchant`는 **기존 매장 소속 계정**이며 새 매장 등록 흐름을 검증하는 계정이 아니다.
5. API와 웹을 각각 실행하고 `http://localhost:5173/`에서 소셜 로그인한다. **신규 등록 흐름**은 자기 `.private/mock-auth-fixtures.json`의 아직 가입에 쓰지 않은 `newcomer_1` 또는 `newcomer_2` 가상 인물 코드를 사용한다. 가입 후 고객 화면 → 매장 CRM 전환 → 매장 등록 화면 → 매장명·주소 제출 → CRM 진입을 확인한다. 새로고침 후에도 같은 매장에 들어가야 하며, 고객 모드로 돌아갈 수 있어야 한다.
6. 새 매장은 매장 검색·상세에서 보이지 않는 것이 정상이다. CRM 대시보드의 예약·방문·매출 숫자는 아직 예시값이다. 다른 계정으로 해당 매장 URL에 직접 들어가거나 로그아웃 후 다시 열면 거부되어야 한다. 같은 등록 요청의 중복 방지는 `tests.test_store_onboarding`으로 검증한다.

각자의 DB·소셜 개발 앱·가상 인물 코드는 별개이므로 **계정 ID와 데이터가 동규 PC와 같아지는 것은 아니다**. 위 1~6단계를 통과하면 로그인→매장 등록→CRM 진입의 기능 상태가 같다. 이미 사용한 `newcomer_*` 코드로는 다시 신규 가입할 수 없으며, 기존 로컬 계정의 소셜 연결은 위의 `EATLOG_LEGACY_AUTH_ENABLED` 설명에 따른다.

## 소셜 제공자 설정과 실행 확인

각자 테스트할 제공자의 개발 앱에서 Client ID·Secret을 발급받아 자기 `.env`의 `EATLOG_GOOGLE_*`, `EATLOG_NAVER_*`, `EATLOG_KAKAO_*`에 넣는다. 카카오의 Client ID는 **REST API 키**다. 다른 팀원의 키를 저장소에 복사하지 않는다. 아래 콜백 URI를 **같은 앱/클라이언트**에 정확히 등록한다. `localhost`, 포트, 경로와 끝 슬래시 유무가 요청값과 같아야 한다.

| 제공자 | 등록할 콜백 URI | 공식 안내 |
| --- | --- | --- |
| Google | `http://localhost:8000/auth/google/callback` | [웹 서버 OAuth](https://developers.google.com/identity/protocols/oauth2/web-server) |
| Naver | `http://localhost:8000/auth/naver/callback` | [네이버 로그인 개발가이드](https://developers.naver.com/docs/login/devguide) |
| Kakao | `http://localhost:8000/auth/kakao/callback` | [카카오 로그인 설정](https://developers.kakao.com/docs/ko/kakaologin/prerequisite) |

### Google 설정

1. [Google Cloud의 웹 서버 OAuth 안내](https://developers.google.com/identity/protocols/oauth2/web-server)에 따라 프로젝트의 **Google Auth Platform → Clients**에서 유형이 **웹 애플리케이션**인 OAuth 클라이언트를 만든다. 동의 화면의 앱 정보도 설정한다.
2. **승인된 리디렉션 URI**에 `http://localhost:8000/auth/google/callback`을 등록한다. 이 프로젝트는 서버가 인가 코드를 교환하므로 브라우저 화면 주소 `5173`을 콜백으로 등록하지 않는다. 콘솔에서 테스트 사용자 설정을 요구한다면 시험할 Google 계정을 등록한다.
3. 발급된 **Client ID**를 `EATLOG_GOOGLE_CLIENT_ID`, **Client Secret**을 `EATLOG_GOOGLE_CLIENT_SECRET`에 넣는다. Secret이 다시 보이지 않으면 해당 클라이언트의 공식 콘솔에서 새 자격증명을 발급받는다. `.env`만 수정하고 API 서버를 다시 실행한다.

### Naver 설정

1. [네이버 로그인 개발가이드](https://developers.naver.com/docs/login/devguide)에 따라 네이버 개발자센터에서 **애플리케이션을 등록**하고 네이버 로그인 API를 사용하도록 설정한다.
2. 웹 서비스 설정의 **Callback URL**에 `http://localhost:8000/auth/naver/callback`을 등록한다. 서비스 URL은 팀원의 로컬 웹 주소와 일치하도록 콘솔 안내에 따라 설정한다. Client ID·Secret과 Callback URL은 **같은 애플리케이션**의 값이어야 한다.
3. **내 애플리케이션**에서 확인한 Client ID를 `EATLOG_NAVER_CLIENT_ID`, Client Secret을 `EATLOG_NAVER_CLIENT_SECRET`에 넣는다. `.env` 수정 후 API 서버를 다시 실행한다.

### Kakao 설정

1. [카카오 로그인 설정 안내](https://developers.kakao.com/docs/ko/kakaologin/prerequisite)에 따라 카카오디벨로퍼스 앱을 만들고 **카카오 로그인 사용 설정을 ON**으로 둔다.
2. **앱 → 플랫폼 키 → REST API 키**에서 REST API 키를 확인하고, 그 키의 **리다이렉트 URI**에 `http://localhost:8000/auth/kakao/callback`을 등록한다. 같은 REST API 키의 **클라이언트 시크릿** 설정값도 확인한다. 카카오는 REST API 키에 시크릿 기능이 기본 활성화되어 토큰 교환에 시크릿이 필요할 수 있다.
3. REST API 키를 `EATLOG_KAKAO_CLIENT_ID`, 클라이언트 시크릿을 `EATLOG_KAKAO_CLIENT_SECRET`에 넣는다. EatLog 백엔드는 세 제공자 모두 두 값이 있어야 시작하므로, 카카오 콘솔에서 시크릿 기능을 끄더라도 현재 코드에는 빈 Secret을 사용할 수 없다. `.env` 수정 후 API 서버를 다시 실행한다.

세 제공자의 Client ID는 개인 로그인 아이디가 아니라 **개발 앱 식별자**다. 각자 자기 개발 앱의 자격증명만 로컬 `.env`에 넣고 Git·카톡에 실제 값을 올리지 않는다. 설정을 마치면 `http://localhost:5173/`에서 해당 버튼을 누르고, 제공자 로그인/동의 → `8000` 콜백 → EatLog 화면 복귀를 확인한다. 리다이렉트 오류가 나면 주소의 `http`, `localhost`, `8000`, 경로, 끝 슬래시가 등록값과 정확히 같은지 확인한다.

`EATLOG_API_PUBLIC_URL=http://localhost:8000`, `EATLOG_WEB_AUTH_URL=http://localhost:5173/?page=login`으로 둔다. **8000은 제공자가 인증 결과를 보내는 API 콜백, 5173은 브라우저의 EatLog 화면**이다. 같은 PC의 브라우저에서 `http://localhost:5173/`으로 접속한다. 휴대전화나 다른 PC의 `localhost`는 개발 PC를 가리키지 않는다.

```powershell
# API 터미널: 루트 .env를 읽은 터미널에서 실행
& apps/api/.venv/Scripts/python.exe -m uvicorn eatlog_api.main:app --app-dir apps/api/src --host 127.0.0.1 --port 8000

# 별도 웹 터미널
Set-Location apps/web
npm.cmd ci
npm.cmd run dev
```

로그인 버튼 → 제공자 로그인/동의 → `localhost:8000` 콜백 → `localhost:5173` 복귀를 확인한다. 첫 가입은 `.private`의 미사용 가상 인물 코드로 완료한다. 재접속 시 같은 계정인지, `GET /auth/me`가 로그인 상태를 반환하는지, 로그아웃 후 보호 화면이 차단되는지도 확인한다. 매장 소속이 없으면 매장 등록 화면에서 매장명·주소를 제출한다. 성공하면 `POST /stores`가 `stores`와 `store_staff(owner)`를 한 트랜잭션에 만들고, 화면은 `/auth/me` 재조회·`GET /auth/stores/{store_id}/access` 확인 후 CRM으로 이동한다. 같은 요청의 재시도는 매장을 중복 생성하지 않는다. 신규 매장은 고객 검색·상세에서 **비공개**이며, 기존 매장의 고객 노출은 유지된다.

## 담당자별 확인

| 담당 | 통합본을 받은 뒤 할 일 |
| --- | --- |
| 동규 — 인증·DB | `0009` 적용과 매장 등록·owner 소속·재시도·비공개 경계 검증을 완료했다. 팀원에게 이 계약을 인계하고 Google·Naver 실제 왕복 및 기존 로컬 계정 이행 결과를 별도 기록 |
| 오기석 — 프론트엔드 | 최신 화면에서 소셜 로그인→신규 매장 등록→CRM 진입과 새로고침·로그아웃을 실제 브라우저로 확인. 대시보드 지표·목록은 아직 시안이므로 완료 데이터로 표시하지 않음 |
| 권문정 — 고객용 백엔드 | `0009` 적용 후 비공개 신규 매장이 고객 검색·탐색·상세·예약 경계에 노출되지 않는지 확인. 고객 화면의 예약·웨이팅 실데이터 연결은 별도 단계 |
| 홍지수 — 매장용 백엔드 | `0009` 적용 후 신규 매장 owner가 매장 API에 접근하고 다른 계정·매장은 거부되는지 확인. CRM 지표·목록과 예약·방문·POS 후속 작업은 별도 사양·병합으로 진행 |

2026-12-04 `kdk`와 `main`의 매장 등록 병합 커밋은 `180b0f6`이다. 기존 개발·테스트 DB에 `0009`를 적용했고, API 통합 테스트 2건과 새 스키마 적용, 웹 빌드를 확인했다. 실제 브라우저의 소셜 가입→CRM 진입은 팀원 로컬에서 추가 확인해야 한다. Google·Naver 실제 계정 왕복과 기존 로컬 계정의 소셜 연결도 미검증이다. 키, 실제 개인정보, `.env`, `.private`는 커밋하지 않는다.
