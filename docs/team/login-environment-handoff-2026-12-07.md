# 로그인 개발 환경 인계 (2026-12-07)

범위: A01·A02 소셜 로그인 → `social.py` 콜백·`auth.py` 세션 → 고객/매장 화면. `auth_oauth_flows`, `auth_identities`, `auth_sessions`를 사용하며 이번 수정에 DB 구조 변경은 없다. 기존 [소셜 인증 인계](social-auth-handoff-2026-12-04.md)의 고정 `8000` 예시는 기본 포트일 때만 해당한다.

1. 소스트리에서 `origin/main`을 Fetch한 뒤 자기 브랜치에 Merge한다. 미커밋 작업은 먼저 커밋하거나 스태시한다.
2. 루트 `.env.example`을 참고해 **각자** 루트 `.env`를 유지한다. API를 실행할 포트를 정하고 `EATLOG_API_PUBLIC_URL=http://localhost:<API포트>`, `EATLOG_WEB_AUTH_URL=http://localhost:5173/?page=login`, 로컬 HTTP용 `EATLOG_COOKIE_SECURE=0`을 맞춘다. DB 주소·본인확인 비밀값·Google/Naver/Kakao Client ID와 Secret은 개인 값이다. 이미 사용 중인 `EATLOG_PERSON_KEY_SECRET`은 바꾸지 않는다.
3. API 포트가 기본 `8000`이 아니면 `apps/web/.env.example`을 복사해 `apps/web/.env`의 `EATLOG_API_PROXY_TARGET=http://127.0.0.1:<API포트>`를 설정한다. 웹은 이 파일을 **웹 프로젝트 위치에서** 읽는다. `localhost:5173`의 `/api/health`와 API 직접 `/health`가 모두 200이어야 한다. 포트가 `8000`이면 웹 설정을 생략할 수 있다.
4. 각 제공자 개발자 콘솔에 `http://localhost:<API포트>/auth/google/callback`, `/auth/naver/callback`, `/auth/kakao/callback`을 각각 등록한다. API 키 자체는 주소 변경만으로 재발급할 필요가 없다. `localhost`와 `127.0.0.1`, 포트, 경로를 혼용하지 않는다. `.env`를 바꾼 뒤 API와 웹 개발 서버를 다시 실행한다.
5. 루트에서 `docker compose up -d postgres`를 실행하고, `DATABASE_URL`을 설정한 API 환경에서 `scripts/migrate_auth.py`를 실행해 `0001`~`0013` 적용 또는 이미 적용 상태를 확인한다. 가상 인물 코드가 필요한 새 로컬 DB에만 `scripts/seed_mock_auth.py`를 실행한다. `localhost:5173`에서 소셜 로그인 → 콜백 → `/auth/me` → 고객 화면·매장 전환을 확인한다.

토큰 교환은 API 서버가 제공자 서버에 직접 접속한다. `PROVIDER_AUTH_FAILED`가 나오면 제공자 로그인 화면 도달 여부와 별개로 API 실행 환경의 외부 접속, Client ID·Secret, 콜백 등록 주소를 확인한다. `.env`, `.private`, 실제 코드·키를 Git이나 카톡에 올리지 않는다. 개인 PC의 포트 선택과 제공자 앱 등록은 각자 담당한다.
