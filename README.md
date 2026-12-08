# EatLog 개발 환경

EatLog는 식당 운영자를 위한 B2B CRM과 고객의 음식점 탐색·예약·웨이팅·혜택 이용을 한 서비스에 묶는 팀 프로젝트입니다. 한 계정에서 고객 모드와 권한이 있는 매장 모드를 전환합니다. Google·Naver·Kakao 인증 경로와 mock 본인확인, 예약·웨이팅·방문·가상 POS의 백엔드 일부가 구현되어 있습니다. 웹은 소셜 시작·첫 가입·계정 연결 흐름을 API에 연결했고, 로컬 개발 DB에서 Kakao 신규 가입 1건을 확인했습니다. Google·Naver 실제 왕복과 기존 로컬 계정 이행은 남아 있습니다. 예약·CRM 데이터 화면은 아직 시안입니다. MVP 범위와 운영 정책은 아직 결정되지 않았습니다.

팀원이 최신 `main`을 받은 뒤 따라 할 Git·DB·제공자 설정·담당별 확인 절차는 [2026-12-04 소셜 인증 인계](docs/team/social-auth-handoff-2026-12-04.md)에 있습니다. 각자 API 포트가 다를 때의 웹 프록시·콜백 설정은 [2026-12-07 로그인 환경 인계](docs/team/login-environment-handoff-2026-12-07.md)를 따릅니다.

## 시작하기 (VS Code / PowerShell)

필요 도구: Python 3.12 이상, [uv](https://docs.astral.sh/uv/), Node.js 20.19 이상 또는 22.12 이상, npm. PostgreSQL 개발 컨테이너를 쓰려면 Docker Desktop이 필요합니다. Windows PowerShell에서 `npm` 스크립트 실행이 막히면 아래처럼 `npm.cmd`를 사용합니다.

1. VS Code에서 이 폴더 `D:\eatlog_project`를 엽니다. 권장 확장을 설치합니다.
2. API 터미널:

   ```powershell
   Set-Location apps/api
   uv sync --locked
   Get-Content ../../.env | ForEach-Object { if ($_ -match '^([A-Z][A-Z0-9_]*)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
   uv run uvicorn eatlog_api.main:app --reload --port 8000
   ```

   로컬 `.env`에는 `DATABASE_URL`, 32자 이상 무작위 `EATLOG_PERSON_KEY_SECRET`, mock 가입 시 `EATLOG_AUTH_DEV_MODE=1`, HTTP 테스트용 `EATLOG_COOKIE_SECURE=0`을 설정합니다. AI 채팅의 실제 모델 응답을 시험하려면 서버 전용 `OPENAI_API_KEY`와 개발용 `EATLOG_OPENAI_MODEL`도 설정하고 API를 다시 시작합니다. 모델 선정은 아직 팀 확정 사항이 아닙니다. 기존 로컬 계정의 소셜 이전이 필요할 때만 `EATLOG_LEGACY_AUTH_ENABLED=1`을 추가합니다. 실제 값과 `.private/mock-auth-fixtures.json`은 커밋하지 않습니다. `http://127.0.0.1:8000/health`에서 프로세스 상태를 확인합니다. `/docs`는 현재 정의된 API만 보여 줍니다.

3. 별도 웹 터미널:

   ```powershell
   Set-Location apps/web
   npm.cmd ci
   npm.cmd run dev
   ```

   `http://localhost:5173`에서 로그인 화면을 봅니다. 소셜 로그인 테스트 중에는 브라우저 주소와 OAuth 콜백 모두 `localhost`를 사용해야 세션 쿠키가 같은 호스트에 남습니다. 웹 개발 서버는 `/api` 요청을 기본 8000번 포트로 전달하고, 다른 포트를 쓰는 경우 개인 `apps/web/.env`의 `EATLOG_API_PROXY_TARGET`을 읽습니다. 비로그인 상태에서는 고객·CRM 화면을 열지 않습니다.

4. 인증 API와 DB를 실행할 때 루트의 `docker compose up -d postgres`를 실행하고 `.env.example`을 참고해 환경 변수를 설정합니다. 인증 마이그레이션·가상 계정 시드 실행 순서는 [인증 구현 현황](docs/architecture/auth-implementation.md)에 있습니다. 예시 DB 비밀번호는 로컬 개발용입니다.

## 폴더 책임

| 경로 | 책임 |
| --- | --- |
| `apps/web/` | 단일 React·TypeScript·MUI 웹 앱. 고객·매장 영역과 공통 모드 전환·테마 |
| `apps/api/` | 단일 FastAPI 앱. 업무 도메인별 모듈은 [모듈 지도](docs/architecture/module-map.md)에 정의 |
| `packages/contracts/` | OpenAPI 원본과 파생 TypeScript 타입의 관리 위치 |
| `database/reference/` | Notion 논리 ERD와 확보한 원본 자료 |
| `database/migrations/`, `database/seeds/` | 물리 스키마 변경과 가상 데이터. 현재 계획만 있음 |
| `docs/sources/` | Notion 출처·확인 상태 |
| `docs/requirements/`, `docs/flows/`, `docs/architecture/`, `docs/decisions/`, `docs/team/` | 요구사항 추적, 흐름, 설계, 미결정 사항, 협업 규칙 |
| `tests/`, `scripts/` | 구현에 따라 추가할 검증과 개발 보조 도구 |

## 현재 상태

- 구현: FastAPI 진입점과 `/health`, A01~A02의 로컬 가입·로그인·세션·현재 매장 접근 API, Google·Naver·Kakao OAuth 경로, 서버 시드 가상 인물 기반 mock 확인과 계정 중복 차단, 가상 고객·매장 계정 시드 및 인증 DB 마이그레이션. 고객·매장 정적 화면 미리보기와 PostgreSQL 개발 컨테이너 정의. 로컬 DB 검증 통과, 외부 소셜 제공자 왕복과 프론트 연동은 미완료.
- 설계·계획: [기능 추적표](docs/requirements/traceability.md), [데이터 모델](docs/architecture/data-model.md), [권한 원칙](docs/architecture/access-control.md), [디자인 시스템](docs/architecture/design-system.md), [결정 목록](docs/decisions/open-questions.md).
- 가상 데이터 계획: [Notion 페르소나 기반 매장 유형](database/seeds/persona-scenarios.md). 시드 생성기는 아직 없습니다.
- 미구현: 고객·매장 업무 API, 예약·웨이팅, CRM, AI, 계약 타입 생성 및 해당 업무 데이터 시드. 실제 본인확인 API는 프로젝트 범위에서 사용하지 않는다.

Notion 원문을 로컬에서 재해석한 기준과 확인 상태는 [출처 목록](docs/sources/index.md)을 참조합니다. 화면 틀과 폴더는 기능 완료로 간주하지 않습니다.

네 명의 [담당 업무](docs/team/roles.md)와 **가입·로그인 → 고객/매장 모드·권한 → 매장 화면·API·DB → 고객/매장 업무 확장** 순서의 [개발 작업 파이프라인](docs/team/development-pipeline.md)을 정리했습니다. 고객/매장 챗봇은 가입·로그인 이후부터 설계·구현하고 준비된 업무 API와 순차 연결합니다. 단계는 MVP·일정을 확정하지 않습니다.

업무 기능의 범위·정책은 진행 중인 와이어프레임을 [유즈케이스·유저플로우·ERD 대조표](docs/requirements/wireframe-reconciliation.md)로 검토하고 차이의 처리 방향을 팀이 정한 뒤 확정합니다.

와이어프레임 적용 기준은 **1번의 화면 순서·행동·상태 분기 + 2번의 배경 디자인·화면 배치**입니다. 고객 메인은 플랫·미니멀 모바일 UI, 매장 CRM은 머티리얼 대시보드 UI 방향을 따릅니다. 자세한 근거는 [와이어프레임 대조표](docs/requirements/wireframe-reconciliation.md)와 [디자인 시스템](docs/architecture/design-system.md)에 있습니다.

## 기술 선택 기록

확정 스택은 Python·FastAPI·PostgreSQL·React·TypeScript·MUI입니다. 개발 보조로 Vite, uv, Docker Compose를 채택했습니다. 이유와 범위는 [개발 도구 선택](docs/decisions/tooling.md)에 있습니다. [공통 인증 계약](docs/architecture/auth-contract.md)에 회원가입·로그인 동시 진입 화면, 로컬 테스트용 이메일/비밀번호와 Google·Naver·Kakao 로그인, 가상 인물별 계정 1개를 위한 mock 확인, 서버 세션+HttpOnly 쿠키, 기존 계정에서 명시적으로 소셜 수단을 연결하는 기준을 기록했습니다. 인증 초기 구현은 psycopg와 버전별 SQL 마이그레이션을 사용합니다. 세션 만료·쿠키 배포 세부 설정, 팀 전체 DB 접근 표준, AI 모델과 구현 프레임워크는 미정입니다.

인증 API의 현재 경로, 개발용 실행 방법과 제공자 연동의 미완료 범위는 [인증 구현 현황](docs/architecture/auth-implementation.md)을 참고합니다.
