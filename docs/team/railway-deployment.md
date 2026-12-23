# Railway 개인 배포 절차 (FastAPI)

기록일: 2026-12-22 (Asia/Seoul) · 적용 브랜치: `giseok`

[개인 배포 사양서](individual-deployment-spec.md)의 FastAPI 호스트를 **개인 실습 환경에서 Railway로** 구성하는 절차다. 팀 발표 환경의 호스트 결정(미정)을 대신하지 않는다. 실제 주소·키·DB 암호는 이 문서와 Git에 적지 않는다.

## 저장소에 추가된 파일

| 파일 | 역할 |
| --- | --- |
| [`apps/api/Dockerfile`](../../apps/api/Dockerfile) | uv 잠금 파일 기준으로 API 이미지를 만든다. 빌드 컨텍스트는 저장소 루트이며 `database/migrations`와 `scripts/migrate_auth.py`를 포함한다. |
| [`.dockerignore`](../../.dockerignore) | `.env*`, `var/`, `.private/`, `apps/web` 등을 이미지에서 제외한다. |
| [`railway.json`](../../railway.json) | Dockerfile 경로, 배포 전 마이그레이션(`python scripts/migrate_auth.py`), `/health` 헬스체크, 단일 인스턴스를 지정한다. |

- 예약 만료·탈퇴 처리 작업이 API 프로세스 안에서 주기적으로 돈다. 인스턴스나 uvicorn 워커를 늘리면 작업이 중복 실행되므로 **1개로 유지**한다. 늘리려면 작업 분리나 DB 잠금 설계가 먼저 필요하다.
- 이미지의 `EATLOG_MEDIA_ROOT` 기본값은 `/data/media`다. Railway 볼륨을 이 경로에 연결하지 않으면 재배포 때 리뷰 사진·영수증이 사라진다.
- 배포 전 마이그레이션은 `schema_migrations`에 없는 파일만 적용한다. 개발용 시드 자동 등록은 `localhost` DB에서만 동작하므로 Neon에는 실행되지 않는다.

## 순서

주소끼리 서로 참조하므로 아래 순서를 지킨다.

1. **Neon**: 개인 프로젝트를 만들고(지역은 Railway와 같은 싱가포르 권장) 연결 문자열을 확보한다. `sslmode=require`를 유지한다.
2. **Vercel**: 개인 프로젝트에 `Oh-giseok/Eatlog`를 연결한다. Root Directory는 `apps/web`, Production Branch는 `giseok`. 배포 후 고정 주소(`https://<개인>.vercel.app`)를 확인한다.
3. **Railway**: New Project → GitHub 저장소 `Oh-giseok/Eatlog` → 브랜치 `giseok`. Root Directory는 비워 둔다(저장소 루트, `railway.json` 자동 인식).
   - Settings → Region: 싱가포르(Neon과 동일 권장)
   - Volume 추가 → Mount path `/data/media`
   - Variables: 아래 표를 입력
   - Networking → Generate Domain으로 백엔드 HTTPS 주소를 만든다.
4. **Vercel rewrite**: `giseok` 브랜치의 [`apps/web/vercel.json`](../../apps/web/vercel.json)에 Railway 주소로 `/api/:path*` → `/:path*`, `/auth/:provider/callback` → 같은 경로 rewrite를 추가한다. 이 rewrite 대상은 개인 백엔드이므로 **`main`에 병합하지 않는다**(팀 발표 Vercel이 같은 파일을 사용).
   - Railway는 콘솔의 Pre-deploy Command가 비어 있으면 `railway.json`의 값이 반영되지 않은 경우가 있었다(2026-12-22). 콘솔에 `python scripts/migrate_auth.py`를 직접 입력했다.
5. **OAuth**: 시험할 제공자에 `https://<개인 Vercel 주소>/auth/{provider}/callback`을 등록한다.
6. **데이터**: 스키마는 배포 전 마이그레이션으로 적용된다. 가상 매장·이미지 데이터는 사양서의 [이미지 준비 절차](individual-deployment-spec.md#개인-배포용-이미지-준비)에 따라 `media_assets.id`·`storage_key`를 보존해 옮긴다. (미검증)
7. **검증**: 사양서의 [기능 확인](individual-deployment-spec.md#개인-배포-순서) 6단계를 따른다. `/health`만으로 완료 처리하지 않는다.

## Railway 변수

변수 이름은 [`.env.personal.example`](../../.env.personal.example)과 같다. 값은 Railway Variables에만 넣는다.

| 변수 | 값 |
| --- | --- |
| `DATABASE_URL` | 개인 Neon 연결 문자열 |
| `EATLOG_PERSON_KEY_SECRET` | 개인 환경 전용 무작위 값 (팀·로컬 값 재사용 금지) |
| `EATLOG_AUTH_DEV_MODE` / `EATLOG_LEGACY_AUTH_ENABLED` | `0` / `0` |
| `EATLOG_COOKIE_SECURE` | `1` |
| `EATLOG_WEB_ORIGINS` | `https://<개인 Vercel 주소>` |
| `EATLOG_WEB_AUTH_URL` | `https://<개인 Vercel 주소>/?page=login` |
| `EATLOG_API_PUBLIC_URL` | `https://<개인 Vercel 주소>` (`/api` 없이, Railway 주소 아님) |
| `EATLOG_MEDIA_STORAGE` | `local` 또는 `hybrid`(개인 R2 준비 시) |
| `EATLOG_GOOGLE_*`, `EATLOG_NAVER_*`, `EATLOG_KAKAO_*` | 시험할 제공자만 |
| `OPENAI_API_KEY` 등 AI 키 | 시험할 기능만 |

`PORT`는 Railway가 주입하므로 넣지 않는다. OrcaRouter IP 허용 목록을 쓰려면 Railway의 고정 송신 IP 지원 여부와 요금제를 먼저 확인한다.

## 검증 기록

| 날짜 | 내용 | 결과 |
| --- | --- | --- |
| 2026-12-22 | 로컬 가상환경에서 Dockerfile과 같은 uvicorn 명령(`--proxy-headers`, `DATABASE_URL` 없음)으로 기동 후 `GET /health` | 200 `{"status":"ok"}` |
| 2026-12-22 | `docker build -f apps/api/Dockerfile .` | 미실행 (로컬 Docker 데몬 꺼짐) |
| 2026-12-22 | Railway `giseok` 배포 (Dockerfile 빌드, 변수 입력 후 배포 전 마이그레이션) | ACTIVE |
| 2026-12-22 | Railway 주소로 `GET /health`, `GET /auth/me`, 존재하지 않는 매장의 `GET /customer/stores/{id}/booking-policy` | 200, 401 `AUTH_REQUIRED`, 404 (DB 조회 응답) |
| 2026-12-22 | Vercel Production(`giseok` 커밋 Promote) 경유 `GET /api/health`, `/api/auth/me`, `/api/customer/stores/{없는 id}/booking-policy`, `/` | 200, 401, 404, 200 |
| 2026-12-22 | 로컬 DB를 `pg_dump -Fc --no-owner --no-privileges`로 덤프(`auth_sessions`·`auth_oauth_flows`·`auth_pending_social`·`auth_verification_tickets` 데이터 제외) 후 개인 Neon(direct 연결)에 `pg_restore --clean --if-exists --single-transaction` | 성공. 계정 4·매장 113·메뉴 1,386·이미지 기록 1,478·마이그레이션 50건이 로컬과 일치, 세션 0 |
| 2026-12-22 | `EATLOG_PERSON_KEY_SECRET`을 로컬과 같은 값으로 설정 (복사한 인물 키 해시와 맞추기 위함) | 값 비교로 일치 확인 |
| 2026-12-22 | `var/media`(menu·review, 2,956파일)를 `tar | railway ssh -- tar -x`로 볼륨 `/data/media`에 복사 | 파일별 SHA-256 2,956건 일치, Vercel 경유 대표 이미지 200 `image/webp` |
| 2026-12-22 | Google·Naver `/api/auth/{provider}/start` | 307로 제공자 인증 화면 이동. 제공자 콘솔의 콜백 URI 등록 전이라 `redirect_uri_mismatch`(Google)·설정 오류(Naver) |
| 2026-12-23 | 사용자가 배포 주소에서 Google·Naver 로그인 시도 (콜백 URI 등록 후) | 로그인 성공 (사용자 확인) |
| 2026-12-23 | Kakao 키 등록·카카오 로그인 활성화 후 로그인 (`/api/auth/kakao/start` 307 확인 포함) | 로그인 성공 (사용자 확인) |
| — | 세션 유지·고객 예약→CRM 연속 시나리오 | 미검증 |

## 참고

- Railway CLI 5.91 기준 `railway.json`(Config as Code)은 사용 중단 예정이며 2027-01-01까지 동작한다고 안내된다. 이번 배포에서 Dockerfile 경로는 반영됐지만 `preDeployCommand`는 콘솔에 반영되지 않아 직접 입력했다. 전환 여부는 미정.
- `railway ssh`는 Railway 계정에 등록한 SSH 공개 키가 필요하다(`railway ssh keys add`).
- 로그인은 로컬 DB에서 이미 소셜 연결된 가상 계정만 가능하다. 공개 배포는 개발용 mock 본인확인이 꺼져 있어 신규 소셜 가입을 완료할 수 없다.
