# EatLog 발표 환경 배포 계획

최초 작성 2026-12-14 · 이미지 저장소 운영 기준 갱신 2026-12-16 (Asia/Seoul)

이 문서는 **합의한 배포 방향**을 공유한다. 배포 완료 기록이 아니다. 현재 코드에서 확인된 내용과 발표 환경에서 아직 확인해야 할 내용을 분리한다.

2026-12-14 결정: 기석이 제안한 ECS Fargate·RDS·S3·CloudFront 중심 배포안은 폐기했다. Vercel·Neon 구성을 발표 방향으로 유지하며, **FastAPI 배포 사이트는 미확정**이다. Railway는 검토할 우선 후보일 뿐이다.

## 최신본을 받는 팀원 안내

1. 오기석·권문정·홍지수는 기존 작업 폴더에서 최신 `main`을 반영한다. **루트 `.env`, `apps/web/.env.local`, PostgreSQL 데이터 볼륨, `var/media`를 그대로 유지한다.** 별도 `EATLOG_MEDIA_ROOT`를 사용한다면 해당 경로와 파일도 유지한다. Git에는 생성된 이미지와 실제 환경변수가 포함되지 않는다.
2. `EATLOG_MEDIA_STORAGE`는 생략하거나 `local`을 사용한다. 팀 R2 키가 필요 없다. 동규의 개발 환경만 매장·메뉴에 팀 R2를 쓰는 `hybrid`로 설정했다.
3. 저장소 루트에서 `uv sync --project apps/api --locked --inexact`를 실행한 뒤 기존 방식으로 API와 웹을 다시 시작한다. 이번 이미지 변경만으로는 신규 DB 마이그레이션, 시드 재생성, 이미지 이관이 필요 없다.
4. 고객 홈·검색 썸네일, 상세 확대 이미지, CRM 메뉴 사진과 기존 리뷰를 확인한다. 사진이 누락되면 DB 연결 대상, 미디어 루트와 파일을 먼저 확인한다. 새 PC로 옮길 때는 같은 시점의 DB와 미디어 폴더를 함께 복원한다. 신규 설치는 [로컬 시드 안내](../../scripts/demo_reservation_stores.md)를 따른다.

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
| 2 | 김동규 | FastAPI 호스트·Docker 실행 환경을 준비하고 팀 Neon에 스키마와 발표용 데이터를 이관한다. 팀 R2에 복사한 사진의 `media_assets.id`, `storage_key`, `store_images.asset_id`, `menu_items.image_asset_id`를 보존한다. 호스트에 팀 전용 키, `hybrid`, 리뷰용 영구 디스크 경로를 설정한다. | 팀 Neon의 이미지 키가 R2 파일과 일치하며 대표 사진과 메뉴가 표시된다. 재시작 후 리뷰 사진과 영수증의 권한·보존을 확인한다. |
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

## 이미지 저장소 준비 단계 (2026-12-16)

로컬·팀·개인 예시 모두 `EATLOG_MEDIA_STORAGE=local`이다. 기존 환경에서는 생략해도 같다. `EATLOG_MEDIA_ROOT`가 비어 있으면 저장소의 `var/media`를 사용한다. 배포 호스트의 디스크가 초기화되면 로컬 파일이 유실될 수 있다.

| 용도 | media_assets.storage_key | 권한 확인 |
|---|---|---|
| 대표 사진·메뉴 | `menu/{UUID}` | 매장 설정·POS 권한 또는 공개 매장과 이미지 연결 여부 |
| 리뷰 사진·영수증 | `review/{UUID}` | 공개 매장의 게시된 방문 사진만 공개. 영수증은 소유자 또는 해당 리뷰 조회 권한을 가진 직원만 접근 |

각 키 아래에 `full.webp`, `thumb.webp`를 둔다. API 경로와 DB 스키마는 유지한다. 로컬 시드 도구는 기존 파일과 지문을 관리한다. 시드의 `byte_size`는 full 크기이고 API 업로드는 두 파일 크기의 합이다. 이관 시 각 파일의 크기와 해시를 따로 대조한다.

### R2 저장소 구현 및 전환 조건

- 동규가 팀 발표용과 개인용 버킷을 각각 준비한다. 예시 이름은 `eatlog-team-media`, `eatlog-personal-media`다. 다른 팀원의 개인 환경은 각자 설정한다.
- FastAPI 호스트에 환경별 `R2_ACCOUNT_ID`, `R2_ENDPOINT_URL`, `R2_BUCKET_NAME`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`를 설정할 예정이다. 키는 해당 버킷 범위로 제한하고 프론트에 전달하지 않는다.
- `R2_PUBLIC_URL`은 향후 공개 이미지 전용 주소 예시다. 영수증과 비공개 이미지가 섞인 버킷 전체를 공개하지 않는다.
- API 패키지는 저장소 루트에서 `uv sync --project apps/api --locked --inexact`로 동기화한다. `EATLOG_MEDIA_STORAGE=r2`는 모든 이미지 읽기·쓰기·삭제를 해당 버킷으로 전환한다. 로컬 파일로 자동 전환하지 않는다. 로컬 시드 등록 도구는 `local`에서만 실행한다.
- R2는 비공개로 두고 서버가 권한 확인 후 이미지를 전달한다. 현재 `R2_PUBLIC_URL`은 사용하지 않는다. S3 호환 기본 주소는 `https://<account-id>.r2.cloudflarestorage.com`이다. 팀 버킷 범위의 Object Read & Write 권한으로 테스트 이미지 두 크기의 등록·조회·중복 거부·삭제를 검증한다.
- 2026-12-16 팀 버킷 권한 갱신 후 임시 WebP 두 크기로 업로드·조회·중복 거부·삭제 및 삭제 후 미존재를 확인했다. 홈 배너 4장은 `apps/web/public/images`에서 웹과 함께 배포한다.

### 매장 대표·메뉴 이미지 복사

2026-12-16 팀 버킷에 매장 대표·메뉴 1,670건의 WebP 파일 3,340개(120,190,262바이트)를 복사했다. 전체 파일을 다시 읽어 원본과 일치함을 확인했다. 충돌·실패는 0건이다. 동규 개발 환경은 복사 검증 후 `hybrid`로 전환했다. 팀 발표 환경의 배포는 아직 남아 있다.

시드 등록 시 이미지마다 새 UUID가 생성된다. 같은 시드 원본을 Neon에서 다시 등록하면 팀 버킷과 경로가 달라질 수 있다. 김동규는 발표용 가상 데이터와 이미지 참조를 함께 옮기고, 기존 개발 세션이나 비공개 영수증은 발표 데이터에서 제외한다. 이후 추가된 사진까지 대조하고, 오기석과 발표 주소에서 캐시 및 화면을 검증한다. Redis는 현재 이미지 조회에 필요하지 않으며 도입 여부는 미정이다.

로컬 DB와 저장소를 기준으로 영구 등록된 `menu/{UUID}` WebP만 복사한다. `review/` 아래의 방문 사진과 영수증은 모두 제외한다. 기존 로컬 파일과 DB는 변경하지 않는다. **리뷰를 로컬에 유지하는 동안에는 전체 저장소 설정을 `r2`로 전환하지 않는다.**

### 매장·메뉴 R2 연결과 캐시 운영

| EATLOG_MEDIA_STORAGE | 매장 대표·메뉴 | 리뷰 사진·영수증 |
|---|---|---|
| `local` (예시 기본값) | 로컬 | 로컬 |
| `hybrid` (동규 개발 환경 적용) | 팀 또는 개인 R2 | 로컬 |
| `r2` | R2 | R2 (현재 사용하지 않음) |

대상 DB와 같은 이미지 키를 복사한 뒤 `hybrid`를 지정하고 API를 재시작한다. 매장·메뉴는 업로드, 조회, 삭제 모두 해당 버킷을 사용한다. 누락 시 404, 저장소 오류 시 503을 반환한다. 복사 이후 새로 올린 사진은 로컬에 없으므로 다시 로컬로 변경하기 전에 신규 파일을 대조한다. 시드 등록과 이관 도구는 별도의 `local` 프로세스에서만 실행한다. 리뷰를 유지하려면 배포 호스트에 지속 디스크를 연결한다.

- 공개 매장 대표 사진과 메뉴의 큰 이미지·썸네일에 `Cache-Control: public, max-age=86400, s-maxage=300`과 `CDN-Cache-Control: public, max-age=300`을 보낸다. 브라우저는 24시간, 공유 캐시는 5분 동안 재사용한다. FastAPI의 프로세스별 R2 캐시는 16 MiB·5분을 유지한다. 재검증 시 공개 조건을 먼저 검사하고 ETag가 같으면 304를 반환한다.
- 사진을 교체하면 새 UUID로 URL이 바뀐다. 공개 해제 후 새 목록에는 사진이 빠지지만 이미 본 사진의 이전 URL은 브라우저 캐시에 최대 24시간 남을 수 있다.
- 카카오 검색 카드용 공통 WebP 37장은 Vite가 내용 해시를 붙여 빌드한다. 오기석은 Vercel 프로젝트 루트가 `apps/web`인지 확인하고 [vercel.json](../../apps/web/vercel.json)의 `/assets/food-examples/:path*` 헤더를 API rewrite 설정과 함께 유지한다. 배포 후 실제 해당 파일 응답에서 `max-age=2592000, immutable`(30일)을 확인한다. 개발 서버에는 이 30일 정책이 적용되지 않는다. 일반 배너와 HTML은 대상에서 제외한다.
- CRM, POS, 리뷰 및 영수증 응답은 `private, no-store`와 `CDN-Cache-Control: no-store`를 사용한다. 버킷 공개 주소와 R2 키는 웹에 전달하지 않는다.
- 배포 후 [Vercel 외부 rewrite 캐싱](https://vercel.com/docs/rewrites#caching-rewrites-to-external-origins) 설정을 확인한다. 공개 이미지 경로에 한해 원본의 `CDN-Cache-Control`을 적용하고, 같은 주소를 반복 요청해 `x-vercel-cache`의 HIT 여부를 확인한다. [Cloudflare 캐시 헤더](https://developers.cloudflare.com/cache/concepts/cdn-cache-control/)도 같은 응답 정책을 사용한다. 현재 검증 범위는 로컬 웹과 실제 R2까지이며 외부 CDN HIT는 미검증이다.

### 재실행 방법

저장소 루트에서 API 가상환경과 로컬용 환경변수를 준비한다. `DATABASE_URL`은 로컬 PostgreSQL, `EATLOG_MEDIA_STORAGE`는 `local`, R2 인증정보와 대상 버킷은 프로세스 환경에 설정한다. 스크립트는 `.env`를 직접 읽지 않는다.

```powershell
apps/api/.venv/Scripts/python.exe scripts/copy_catalog_media.py --bucket eatlog-team-media
apps/api/.venv/Scripts/python.exe scripts/copy_catalog_media.py --bucket eatlog-team-media --apply
```

첫 명령은 대상 수와 기존 파일 일치 여부만 확인한다. 두 번째 명령은 누락분만 조건부 생성하고 R2에서 다시 읽어 크기와 SHA-256을 대조한다. 중단 시 같은 명령을 재실행한다. `conflict`는 기존 객체와 원본이 다른 경우다. `changed`는 복사 전에 로컬 내용이 바뀐 경우이며 `failed`는 읽기·쓰기 오류다. 이 세 상태는 원인 확인 전까지 완료로 집계하지 않는다.
