# 2026-12-04 소셜 인증 통합본 인계

범위: A01 가입·로그인, A02 고객/매장 모드. 화면 기준은 [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)의 1번 흐름과 2번 배치 참고안이다. API·데이터·오류는 [인증 계약](../architecture/auth-contract.md), 검증 기준은 [V01](../requirements/verification-scenarios.md)을 따른다. 예약·CRM 데이터 화면과 매장 등록 저장 API는 이 인계로 완성되지 않는다.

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
- 마이그레이션은 버전별로 적용되며 이미 적용한 파일은 건너뛴다. 이번 소셜 전환에는 신규 SQL 마이그레이션이 없다. 새 로컬 DB에는 기존 `0001`~`0008`을 순서대로 적용한다. 시드 명령은 자기 로컬 `.private/mock-auth-fixtures.json`에 가상 인물 코드를 보관한다. 이 파일과 코드·비밀번호를 Git이나 단체 채팅에 올리지 않는다. 시드는 로컬 고객·매장 계정도 만들며, 신규 소셜 가입에는 아직 계정에 연결되지 않은 `newcomer_*` 가상 인물 코드를 사용한다.

## 소셜 제공자 설정과 실행 확인

각자 테스트할 제공자의 개발 앱에서 Client ID·Secret을 발급받아 자기 `.env`의 `EATLOG_GOOGLE_*`, `EATLOG_NAVER_*`, `EATLOG_KAKAO_*`에 넣는다. 카카오의 Client ID는 **REST API 키**다. 다른 팀원의 키를 저장소에 복사하지 않는다. 아래 콜백 URI를 **같은 앱/클라이언트**에 정확히 등록한다. `localhost`, 포트, 경로와 끝 슬래시 유무가 요청값과 같아야 한다.

| 제공자 | 등록할 콜백 URI | 공식 안내 |
| --- | --- | --- |
| Google | `http://localhost:8000/auth/google/callback` | [웹 서버 OAuth](https://developers.google.com/identity/protocols/oauth2/web-server) |
| Naver | `http://localhost:8000/auth/naver/callback` | [네이버 로그인 개발가이드](https://developers.naver.com/docs/login/devguide) |
| Kakao | `http://localhost:8000/auth/kakao/callback` | [카카오 로그인 설정](https://developers.kakao.com/docs/ko/kakaologin/prerequisite) |

`EATLOG_API_PUBLIC_URL=http://localhost:8000`, `EATLOG_WEB_AUTH_URL=http://localhost:5173/?page=login`으로 둔다. **8000은 제공자가 인증 결과를 보내는 API 콜백, 5173은 브라우저의 EatLog 화면**이다. 같은 PC의 브라우저에서 `http://localhost:5173/`으로 접속한다. 휴대전화나 다른 PC의 `localhost`는 개발 PC를 가리키지 않는다.

```powershell
# API 터미널: 루트 .env를 읽은 터미널에서 실행
& apps/api/.venv/Scripts/python.exe -m uvicorn eatlog_api.main:app --app-dir apps/api/src --host 127.0.0.1 --port 8000

# 별도 웹 터미널
Set-Location apps/web
npm.cmd ci
npm.cmd run dev
```

로그인 버튼 → 제공자 로그인/동의 → `localhost:8000` 콜백 → `localhost:5173` 복귀를 확인한다. 첫 가입은 `.private`의 미사용 가상 인물 코드로 완료한다. 재접속 시 같은 계정인지, `GET /auth/me`가 로그인 상태를 반환하는지, 로그아웃 후 보호 화면이 차단되는지도 확인한다. 매장 모드는 `store_staff` 소속과 `GET /auth/stores/{store_id}/access` 권한이 있는 계정에서만 열린다. 매장 소속이 없으면 **매장 등록 화면만 표시**되며 아직 DB에 매장을 생성하지 않는다.

## 담당자별 확인

| 담당 | 통합본을 받은 뒤 할 일 |
| --- | --- |
| 동규 — 인증·DB | `0001`~`0008` 적용, 가상 인물 시드, 소셜 가입·세션·동일인 중복·기존 계정 명시적 연결 검증. Google·Naver 실제 왕복과 기존 로컬 3개 계정 이행 결과를 기록 |
| 오기석 — 프론트엔드 | 세로형 카카오·네이버·구글 시작 화면, 첫 가입 mock 확인, 로그인 후 고객 홈·매장 선택·무소속 등록 UI·로그아웃을 화면에서 확인. 매장 등록 저장은 API가 준비될 때 연결 |
| 권문정 — 고객용 백엔드 | 자기 로컬 DB 마이그레이션 후 기존 고객 API가 `/auth/me`의 `account.id`를 사용하고 다른 계정 예약·방문을 노출하지 않는지 검증. 화면의 예약·웨이팅 데이터 연결은 별도 단계 |
| 홍지수 — 매장용 백엔드 | 자기 로컬 DB 마이그레이션 후 CRM API의 `store_id`와 유효한 `store_staff` 소속·역할 재검증, 예약·웨이팅·입장·POS 흐름을 확인. 매장 등록 저장 API 범위는 별도 협의 |

현재 개발 DB에서는 Kakao 신규 소셜 가입 1건을 확인했다. Google·Naver 실제 계정 왕복과 기존 로컬 계정 3건의 소셜 연결은 아직 미검증이다. 키, 실제 개인정보, `.env`, `.private`는 커밋하지 않는다.
