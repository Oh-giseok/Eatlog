# EatLog 발표 환경 배포 계획

기록일: 2026-12-14 (Asia/Seoul)

이 문서는 **합의한 배포 방향**을 공유한다. 배포 완료 기록이 아니다. 현재 코드에서 확인된 내용과 발표 환경에서 아직 확인해야 할 내용을 분리한다.

2026-12-14 결정: 기석이 제안한 ECS Fargate·RDS·S3·CloudFront 중심 배포안은 폐기했다. Vercel·Neon 구성을 발표 방향으로 유지하며, **FastAPI 배포 사이트는 미확정**이다. Railway는 검토할 우선 후보일 뿐이다.

## 현재 구현

- 단일 React/Vite 웹 앱과 FastAPI 앱이 있다. 웹 API 클라이언트는 `/api` 상대 경로를 사용한다. 소셜 로그인 시작·연결도 `/api/auth/{provider}/start`, `/api/auth/{provider}/link`로 이동한다.
- Vite **로컬 개발 서버**는 `/api` 접두사를 제거해 FastAPI로 프록시한다. `EATLOG_API_PROXY_TARGET`으로 개발 서버의 대상 주소를 바꿀 수 있다. 이 설정은 Vercel 배포 rewrite를 구성하지 않는다.
- FastAPI에는 `/auth/{provider}/callback`, `/auth/me`, `/health`가 있다. `EATLOG_API_PUBLIC_URL`에서 OAuth 콜백 URI를 만들고, 로그인 후 `EATLOG_WEB_AUTH_URL`로 돌아간다. OAuth 상태 쿠키는 `HttpOnly`, `SameSite=Lax`, `Path=/auth`이며, 세션 쿠키는 `HttpOnly`, `SameSite=Lax`, `Path=/`이다. 두 쿠키의 `Secure` 여부는 `EATLOG_COOKIE_SECURE`로 결정되고 기본값은 `1`이다.
- 개발용 mock 본인확인 엔드포인트는 `EATLOG_AUTH_DEV_MODE=1`일 때만 활성화된다. 기존 로컬 계정 로그인은 `EATLOG_AUTH_DEV_MODE=1`과 `EATLOG_LEGACY_AUTH_ENABLED=1`이 모두 필요하다.
- 루트 `compose.yaml`은 로컬 PostgreSQL 컨테이너만 정의한다. 저장소에서 FastAPI용 Dockerfile과 Vercel rewrite 설정은 확인되지 않았다.

## 합의한 발표 환경 방향

환경변수 예시는 로컬 개발용 [`.env.example`](../../.env.example), 개인 배포용 [`.env.personal.example`](../../.env.personal.example), 팀 발표용 [`.env.team.example`](../../.env.team.example)으로 나눈다. 개인 배포는 각자 프론트 주소·백엔드 호스트·DB·OAuth 앱·AI 키를 사용한다. 발표 환경은 팀 Vercel 주소, 동규가 운영할 FastAPI 호스트와 팀 Neon DB 한 세트를 공유한다. 두 배포용 예시는 **FastAPI 환경변수**이며 실제 자격증명이나 배포 완료 기록이 아니다.

각 Vercel 프로젝트는 `/api/:path*`와 `/auth/:provider/callback` 요청을 자신의 FastAPI 호스트로 rewrite해야 한다. 로컬 Vite의 `EATLOG_API_PROXY_TARGET`은 배포용 rewrite 설정이 아니다. OrcaRouter를 사용할 경우 키는 해당 FastAPI 호스트에만 두고 `ORCAROUTER_BASE_URL`은 제공자 주소로 유지한다. IP 허용 목록에는 그 호스트의 외부 송신 IP를 등록한다.

| 항목 | 방향 |
| --- | --- |
| 발표 주소 | 오기석이 연결한 Vercel 프로젝트의 **고정 HTTPS 주소 하나**를 고객·매장 화면의 공통 진입점으로 사용한다. |
| 웹 | React/Vite 빌드를 Vercel에 배포한다. |
| API | FastAPI를 Docker 이미지로 패키징해 웹과 별도의 호스트에서 실행한다. **Railway가 우선 후보이며 호스트는 최종 미정**이다. Lambda는 별도 실험 후보로 둔다. |
| DB | 발표용 Neon PostgreSQL을 한 세트 사용한다. 마이그레이션과 발표용 가상 데이터 시드를 같은 코드 기준으로 적용한다. |
| 환경 분리 | 발표 환경은 팀이 한 세트만 공유한다. 개인 실습은 각자의 콘솔·테스트 DB·OAuth 설정을 사용할 수 있다. 코드·마이그레이션·가상 데이터 시드는 같게 유지하고, 주소·키·DB 연결값은 환경별로 분리한다. |

저장소에는 환경변수 **이름과 예시값만** 남긴다. 실제 OAuth 키, DB 비밀번호, 세션·본인확인 비밀값은 저장소에 넣지 않고 각 환경의 비밀값 설정에 보관한다. 현재 `compose.yaml`을 FastAPI·프론트까지 확장하는 것은 별도 아이디어이며 이번 발표 구성의 완료 조건이 아니다.

## 추가사항: 팀원별 배포 계정 구성

| 팀 | 동규 | 기석 | 문정 | 지수 |
|---|---|---|---|---|
| 버셀(기석) | 개인 | 팀 | 개인 | 개인 |
| 네온(동규) | 팀 | 개인 | 개인 | 개인 |
| 레일웨이(백로직) | 개인 | 개인 | 개인 | 개인 |

‘팀’은 발표용 공용 프로젝트를 해당 팀원이 관리한다는 뜻이고, ‘개인’은 각자 계정을 사용한다는 뜻이다.

표의 레일웨이 행은 후보 서비스의 계정 구성 계획이며, Railway 사용 확정을 뜻하지 않는다.

발표용 연결의 확정 범위는 **기석의 Vercel → 동규가 배포할 FastAPI(호스트 미정) → 동규가 관리하는 팀 Neon DB**다. Railway를 채택할 경우에만 가운데 호스트가 Railway가 된다. 최종 선택과 실제 배포는 미완료다.

[팀원별 배포 계정 구성 참조 이미지](deployment-account-reference.png)는 이 배포 계정 구성을 설명하는 참고 자료이며, 실제 배포 완료를 나타내지 않는다.

### 발표 주소에서의 인증 경로

Vercel에서 다음 두 경로를 **rewrite**해 브라우저 주소가 발표용 HTTPS 호스트에 남도록 구성한다. 백엔드 호스트로 브라우저를 redirect하지 않는다.

| 브라우저 요청 | 백엔드 전달 경로 |
| --- | --- |
| `/api/:path*` | `/:path*` (`/api/auth/me` → `/auth/me`) |
| `/auth/:provider/callback` | `/auth/:provider/callback` |

`EATLOG_API_PUBLIC_URL=https://<발표 주소>`처럼 **`/api`가 없는** Vercel HTTPS 기본 주소를 사용한다. `EATLOG_WEB_AUTH_URL`도 발표 주소의 로그인 화면으로 설정한다. 카카오 개발자 설정에는 `https://<발표 주소>/auth/kakao/callback`을 등록한다. Google·Naver를 시험할 경우에도 해당 제공자의 콜백 URI를 동일한 발표 주소 기준으로 별도 등록한다. 배포 환경의 `EATLOG_COOKIE_SECURE=1`을 유지한다.

이 경로 설계는 현재 OAuth 상태 쿠키의 `Path=/auth`와 콜백 경로를 맞추기 위한 것이다. Vercel rewrite를 통과한 `Set-Cookie`, OAuth 왕복, 브라우저의 세션 유지 동작은 **배포 후 검증이 필요하다**.

## 담당 및 순서

1. **오기석:** Vercel 저장소 연결, 발표용 고정 HTTPS 주소 확정, 프론트 배포, 위 API·콜백 rewrite 경로 설정.
2. **오기석 → 김동규:** 확정한 발표 주소 전달. 주소가 정해진 뒤 인증 설정을 진행한다.
3. **김동규:** FastAPI Docker 배포, 발표용 Neon 연결과 마이그레이션·가상 데이터 적용, OAuth 콜백 설정·검증, 팀 배포 안내 작성.
4. **오기석·김동규:** 같은 발표 주소에서 최종 리허설.

### 발표 배포 실행 명세

| 순서 | 담당 | 수행·인계할 내용 | 확인 기준 |
| --- | --- | --- | --- |
| 1 | 오기석 | 팀 Vercel 프로젝트에 React/Vite 저장소를 연결하고 발표용 고정 HTTPS 주소를 확정해 김동규에게 전달한다. `/api/:path*`와 `/auth/:provider/callback`의 rewrite 대상을 김동규의 백엔드 주소로 설정한다. | 발표 주소에서 웹 화면이 열리고 API·콜백 요청의 브라우저 주소가 발표 주소로 유지된다. |
| 2 | 김동규 | FastAPI 실행 호스트를 결정하고 Docker 이미지·실행 설정을 준비한다. 팀 Neon DB를 연결한 뒤 저장소의 마이그레이션과 동일한 가상 데이터 시드를 적용한다. `.env.team.example`의 변수 이름을 기준으로 호스트의 비공개 환경변수를 설정한다. | API가 팀 Neon DB를 사용하고 최신 스키마와 시드 매장이 조회된다. 실제 키·DB 암호는 저장소에 남지 않는다. |
| 3 | 김동규 | 전달받은 Vercel 주소를 `EATLOG_API_PUBLIC_URL`(기본 주소, `/api` 제외), `EATLOG_WEB_AUTH_URL`, `EATLOG_WEB_ORIGINS`에 반영하고 소셜 제공자의 콜백 URI를 등록한다. 배포 환경에서 Secure 세션 쿠키를 유지한다. | 카카오 로그인 왕복과 `/api/auth/me`의 동일 계정 조회가 된다. |
| 4 | 오기석·김동규 | 발표 주소 하나로 고객 예약·웨이팅부터 CRM 조회까지 함께 시연한다. 시드 매장 예약은 전용 API, CRM 등록 매장 예약은 기존 API로 각각 확인한다. | 고객 기록과 CRM 기록이 매장 유형에 맞게 표시되고 배포 후 새로고침에도 로그인 상태가 유지된다. |

위 표는 **앞으로 수행할 작업**이다. FastAPI 호스트 선정, Dockerfile, Vercel rewrite, 실제 OAuth 콜백 등록과 발표 환경의 연속 검증은 아직 완료되지 않았다. 팀원별 개인 배포 절차는 [개인 배포 사양서](individual-deployment-spec.md)를 따른다.

## 완료 검증

1. 기존 로컬 로그인 동작을 먼저 확인한다. 로컬 전용 계정 로그인을 쓰는 경우 개발 설정에서만 확인한다.
2. 발표 환경에서는 이미 연결된 가상 계정으로 **카카오 로그인 → `/api/auth/me`에서 동일 계정 확인 → 고객 웨이팅 등록 → 매장 CRM에서 같은 건 확인**을 연속 검증한다.
3. 발표 환경에서 `EATLOG_AUTH_DEV_MODE`를 켜지 않고 개발용 mock 본인확인이 노출되지 않는지 확인한다. `/health` 응답만으로 배포 완료로 처리하지 않는다.

## 미확정·미검증

- FastAPI 호스트의 최종 선택, Docker 이미지 빌드·기동 방식, Vercel rewrite 설정 및 실제 배포는 미완료다.
- 오기석의 고정 발표 주소 전달 전까지 제공자별 최종 콜백 URI와 배포 환경의 `EATLOG_API_PUBLIC_URL` 값을 확정할 수 없다.
- Neon 발표 DB 연결, 전체 마이그레이션·가상 데이터 적용, 로컬 로그인 회귀 확인, 카카오 OAuth 왕복, 세션 쿠키, 고객 웨이팅과 CRM의 동일 건 확인은 발표 환경에서 검증하지 않았다.
- 개발용 mock 본인확인을 공개 환경에서 끈 상태로 **신규 소셜 가입**을 시연하는 방법은 별도 결정이 필요하다. 위 완료 검증은 이미 연결된 가상 계정의 로그인에 한정한다.

확인 근거: 저장소 `README.md`, `compose.yaml`, `apps/web/vite.config.ts`, `apps/web/src/auth-client.ts`, `apps/api/src/eatlog_api/social.py`, `apps/api/src/eatlog_api/auth.py`, `.env.example` (2026-12-14 읽기 전용 확인).
