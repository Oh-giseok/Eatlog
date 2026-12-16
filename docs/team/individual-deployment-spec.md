# EatLog 팀원별 개인 배포 사양서

기록일: 2026-12-16 (Asia/Seoul)

이 문서는 **각자의 실습 배포 절차**다. [발표 환경 배포 계획](deployment-plan.md)의 공용 Vercel·Neon 프로젝트와 주소·DB·키를 공유하지 않는다. 현재 코드는 개인 배포 완료 상태가 아니며, FastAPI 호스트는 Railway를 우선 검토하되 최종 미정이다.

## 환경과 담당

| 팀원 | 개인 배포에서 할 일 | 발표 환경과의 관계 |
| --- | --- | --- |
| 김동규 | 개인 Vercel·FastAPI 호스트·테스트 Neon DB와 OAuth 앱을 준비하고, 같은 코드·마이그레이션·시드를 개인 환경에서 검증한다. | 별도로 발표용 FastAPI·팀 Neon·OAuth 설정을 담당한다. |
| 오기석 | 개인 Vercel 프로젝트의 고정 HTTPS 주소, API·콜백 rewrite, 개인 백엔드·DB·OAuth 설정을 검증한다. | 별도로 팀 Vercel 프로젝트와 발표 주소·프론트 배포를 담당한다. |
| 권문정 | 개인 Vercel·FastAPI 호스트·테스트 Neon DB·OAuth 앱으로 CRM/POS 화면의 API 연동을 검증한다. | 발표 환경 설정을 변경하지 않고 검증 결과를 공유한다. |
| 홍지수 | 개인 Vercel·FastAPI 호스트·테스트 Neon DB·OAuth 앱으로 AI와 고객·매장 API를 검증한다. AI 제공자 키는 개인 백엔드에만 등록한다. | 발표 환경 설정을 변경하지 않고 검증 결과를 공유한다. |

각자 자신의 계정과 테스트 DB를 사용한다. 개인 FastAPI 호스트는 Railway를 사용할 수 있으나 이를 팀 공통 선택으로 간주하지 않는다. 개인 실습에서 같은 코드와 마이그레이션·가상 데이터 시드를 사용하며, 발표 환경의 데이터나 자격증명을 복사하지 않는다.

## 개인 배포 순서

1. **주소·DB 준비:** 개인 Vercel 프로젝트의 고정 HTTPS 주소, 개인 FastAPI HTTPS 호스트, 개인 Neon PostgreSQL 테스트 DB를 준비한다. 배포 호스트와 DB는 자신의 계정 또는 격리된 개인 프로젝트를 사용한다.
2. **백엔드 준비:** FastAPI를 Docker로 실행할 방법을 정하고 개인 호스트의 비공개 환경변수에 [`.env.personal.example`](../../.env.personal.example)의 변수 이름을 설정한다. `DATABASE_URL`은 개인 DB를 가리키고 `EATLOG_PERSON_KEY_SECRET`은 개인 환경의 별도 무작위 값으로 둔다. 저장소의 마이그레이션을 적용하고 필요한 가상 데이터 시드를 같은 버전으로 넣는다. 현재 루트 `compose.yaml`은 로컬 PostgreSQL만 실행하므로 배포용 Dockerfile·기동 설정은 별도 준비가 필요하다.
3. **프론트 경로 연결:** 개인 Vercel에서 `/api/:path*`를 개인 백엔드의 `/:path*`로, `/auth/:provider/callback`을 개인 백엔드의 같은 경로로 **rewrite**한다. 브라우저를 백엔드 호스트로 redirect하지 않는다. Vite의 `EATLOG_API_PROXY_TARGET`은 로컬 개발 서버 전용이며 Vercel rewrite를 대신하지 않는다.
4. **인증 연결:** `EATLOG_API_PUBLIC_URL`에는 개인 Vercel HTTPS 기본 주소를 `/api` 없이 넣고, `EATLOG_WEB_AUTH_URL`과 `EATLOG_WEB_ORIGINS`도 해당 주소에 맞춘다. Google·Naver·Kakao를 실제로 시험할 제공자마다 자신의 OAuth 앱과 테스트 계정을 준비하고 `https://<개인 Vercel 주소>/auth/{provider}/callback`을 등록한다. 키와 시크릿은 개인 백엔드의 비공개 환경변수에만 넣는다. `EATLOG_COOKIE_SECURE=1`, `EATLOG_AUTH_DEV_MODE=0`, `EATLOG_LEGACY_AUTH_ENABLED=0`을 유지한다.
5. **선택 기능 연결:** AI를 시험할 사람만 해당 모델·검색 제공자의 키를 자신의 백엔드에 설정한다. OrcaRouter의 IP 허용 목록을 사용한다면 **자신의 백엔드 송신 IP**를 등록하고 `ORCAROUTER_BASE_URL`은 제공자 주소로 둔다. OAuth 콜백 주소와 AI 제공자의 API 주소는 서로 다른 설정이다.
6. **기능 확인:** 먼저 로컬 개발 환경의 로그인 회귀를 확인한다. 개인 배포에서는 이미 연결된 가상 계정으로 소셜 로그인 → `/api/auth/me` → 고객 예약 또는 웨이팅 → 같은 건의 CRM 조회를 확인한다. 시드 매장 전용 예약과 CRM 등록 매장 예약이 서로의 기록을 오염시키지 않는지도 확인한다. `/health` 응답 하나만으로 완료 처리하지 않는다.

## 공유 기준과 현재 제한

- 개인 배포에서 얻은 주소·키·DB 암호는 Git, 카톡, 공개 문서에 넣지 않는다. 저장소에는 변수 이름과 예시값만 남긴다.
- 개인 배포 문제는 사용한 코드 커밋, 환경 종류, 실패 단계와 **비밀값을 제거한** 오류 코드로 공유한다. 발표 환경의 설정 변경은 김동규·오기석의 담당 범위에 따른다.
- 현재 저장소에서 Vercel rewrite 설정, 배포용 FastAPI Dockerfile, 개인·발표 환경의 실제 OAuth 왕복과 세션 유지 검증은 완료되지 않았다.
- 공개 배포에서 개발용 mock 본인확인을 켜지 않는다. 실제 본인확인 수단 없이 신규 소셜 가입을 시연하는 방법은 별도 결정이 필요하며, 위 기능 확인은 이미 연결된 가상 계정 로그인 기준이다.
