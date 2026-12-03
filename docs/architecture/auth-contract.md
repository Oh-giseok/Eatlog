# A01~A02 공통 인증·계정 계약

작성·결정일: 2026-12-03 (Asia/Seoul). **0단계 산출물:** 백엔드·DB·프론트엔드가 공유할 데이터와 상태 계약이다. 업무 API와 물리 테이블은 아직 미구현이다. API 경로·세부 필드명은 오기석의 화면 연동 전에 함께 확인할 초안이다.

## 확정된 기준

- 로그인 수단은 로컬 개발·테스트용 이메일/비밀번호, Google, Naver, Kakao다. 로그인 백엔드 전체와 공통 권한 검사는 사용자 담당자가 구현한다.
- 로그인 상태는 **서버 저장 세션과 HttpOnly 쿠키**로 유지한다. 로그아웃·만료는 서버에서 세션을 무효화한다.
- 기존 EatLog 계정에 다른 소셜 로그인 수단을 붙이려면 **기존 계정으로 로그인한 상태에서 명시적으로 연결**한다. 이메일·이름·전화번호 일치만으로 계정을 합치지 않는다.
- 한 `accounts` 행에 여러 `auth_identities`가 속할 수 있다. 매장 모드 선택은 선호값일 뿐이며, 매장 접근은 요청 시점의 유효한 `store_staff` 소속·역할로 판단한다.
- 서비스 계정과 `store_customers`·매장 멤버십은 별개다. 익명 방문을 위해 가짜 계정을 생성하지 않는다.

## ERD에서 사용할 식별자

| 데이터 | 0단계 계약 | DB 구현 시 필요한 조건 |
| --- | --- | --- |
| `accounts` | 서비스 계정 UUID, 상태, `preferred_mode`, 표시 이름 | 비활성 계정 로그인·보호 API 접근 거부. 선호 모드는 권한이 아님 |
| `auth_identities` | `provider` + `provider_subject`가 로그인 수단별 고유 키. `account_id`가 서비스 계정을 가리킴 | `(provider, provider_subject)` 유일성·FK. 로컬 비밀번호는 `credential_hash`에 단방향 해시만 저장 |
| `store_staff` | `account_id`·`store_id`·`role_code`·상태·시작/종료 시점으로 현재 소속 확인 | 한 계정의 복수 매장 소속 허용. 매장 API는 대상 `store_id`와 소속의 매장 ID를 다시 비교 |
| `stores` | 현재 접근 가능한 매장 목록의 ID·표시 이름·상태 | 비활성 매장은 매장 진입 대상에서 제외 |
| `auth_sessions` | **확정된 세션 방식에 필요한 물리 확장 제안.** 논리 ERD v1.0에는 없음 | 계정 FK, 서버 저장 세션 식별자 해시, 생성·만료·폐기 시각. 원본 세션 비밀은 DB에 저장하지 않음 |

`auth_identities.provider` 값은 `local`, `google`, `naver`, `kakao`로 통일한다. `provider_subject`는 로컬에서는 정규화한 로그인 이메일, Google은 검증한 ID 토큰의 `sub`, Naver는 프로필 API의 `response.id`, Kakao는 해당 앱의 서비스 사용자 ID를 사용한다. 제공자 이메일은 변경되거나 제공되지 않을 수 있으므로 소셜 로그인 식별자나 자동 연결 근거로 사용하지 않는다. [Google](https://developers.google.com/identity/openid-connect/openid-connect), [Naver](https://developers.naver.com/docs/login/profile/profile.md), [Kakao](https://developers.kakao.com/docs/en/kakaologin/common)의 공식 문서를 참고한다.

## 계정 생성·로그인·연결 흐름

1. **로컬 가입:** 이메일·비밀번호·표시 이름·첫 사용 모드(고객/매장)를 받는다. 중복 로컬 식별자를 거부하고 계정과 `local` 인증 수단을 한 트랜잭션에서 생성한다. `preferred_mode=store`여도 `store_staff`는 만들지 않는다.
2. **로컬 로그인:** 로컬 인증 수단과 비밀번호 해시를 확인한 뒤 서버 세션을 발급한다. 실패 응답은 계정 존재 여부를 드러내지 않는 공통 오류로 처리한다.
3. **소셜 재로그인:** 제공자 응답을 백엔드에서 검증하고 `(provider, provider_subject)`가 이미 있으면 연결된 서비스 계정으로 세션을 발급한다.
4. **소셜 첫 사용:** 해당 인증 수단이 없으면 화면에서 표시 이름과 첫 사용 모드를 확인한 뒤 계정과 인증 수단을 한 트랜잭션에서 생성한다. 가입 완료 전에 중단하면 서비스 계정을 남기지 않는다. 제공자 이메일이 기존 계정과 같아도 자동 합치지 않는다.
5. **기존 계정에 소셜 수단 연결:** 사용자가 기존 EatLog 계정으로 로그인한 뒤 연결을 시작한다. 소셜 제공자 인증을 완료하면 그 제공자 고유 ID를 현재 계정의 `auth_identities`에 추가한다. 이미 다른 계정에 연결된 ID는 거부하고 두 계정의 데이터는 자동 병합하지 않는다.
6. **로그아웃·만료:** 현재 서버 세션을 무효화하고 브라우저 쿠키를 제거한다. 이후 `GET /auth/me`와 보호 API는 인증 실패를 반환한다. 매장 소속이 철회되면 세션이 살아 있어도 다음 매장 요청에서 접근을 거부한다.

## 웹 ↔ 인증 API 계약 초안

경로와 필드명은 구현 전에 오기석과 맞춘다. 모든 로그인 수단은 성공 후 같은 `GET /auth/me` 응답을 사용한다. 소셜 제공자 토큰과 세션 비밀은 웹 응답 본문이나 브라우저 저장소에 노출하지 않는다.

| 동작 | 경로 초안 | 입력·성공 상태 |
| --- | --- | --- |
| 로컬 가입 | `POST /auth/local/signup` | 이메일·비밀번호·표시 이름·첫 사용 모드 → 계정 생성 결과 |
| 로컬 로그인 | `POST /auth/local/login` | 이메일·비밀번호 → 서버 세션 쿠키 발급 |
| 소셜 시작/콜백 | `GET /auth/{provider}/start`, `GET /auth/{provider}/callback` | 제공자 인증 후 기존 계정 로그인 또는 첫 사용 정보 입력 상태로 이동 |
| 소셜 가입 완료 | `POST /auth/social/complete` | 검증된 일회성 가입 상태 + 표시 이름·첫 사용 모드 → 계정 생성·세션 발급 |
| 연결 시작 | `GET /auth/{provider}/link` | 현재 로그인 필수 → 제공자 인증 후 현재 계정에 수단 연결 |
| 현재 사용자 | `GET /auth/me` | 세션 쿠키 → 계정 정보와 **현재** 접근 가능한 매장 목록 |
| 로그아웃 | `POST /auth/logout` | 세션 서버 폐기·쿠키 제거 → 204 |

현재 사용자 응답 형태 초안:

```json
{
  "account": {
    "id": "<account-uuid>",
    "display_name": "테스트 사용자",
    "status": "active",
    "preferred_mode": "customer"
  },
  "available_stores": [
    { "store_id": "<store-uuid>", "name": "가상 매장", "role_code": "<role-code>" }
  ]
}
```

`available_stores`는 현재 유효한 소속만 포함한다. 고객 모드는 로그인 계정으로 진입할 수 있고, 매장 모드는 이 목록에서 선택한 매장에만 진입한다. 매장 업무 API는 목록 응답을 신뢰하지 않고 매 요청마다 소속·역할·매장 ID를 재검증한다. 역할별 세부 업무 권한은 별도 결정 전까지 확정하지 않는다.

## 브라우저·오류 계약 초안

- 웹은 쿠키를 JavaScript로 읽지 않고 `GET /auth/me`로 로그인 상태를 복원한다. API 호출에는 쿠키 전달을 포함한다. 세션 쿠키는 `HttpOnly`, HTTPS 환경에서는 `Secure`, 사이트 구조에 맞는 `SameSite`를 설정하고, 상태 변경 요청에 CSRF 방어를 적용한다. 세션 만료 시간은 설정값으로 두되 구체 시간은 별도 결정한다. [OWASP 세션 관리 지침](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)을 참고한다.
- 소셜 콜백은 백엔드에서 인증 코드·상태값을 검증한다. 성공·첫 사용 입력 필요·취소·실패를 구분해 웹 화면에 전달한다. 제공자 액세스 토큰을 URL이나 브라우저 저장소에 넣지 않는다.
- 오류 응답 형태는 `{ "error": { "code": "...", "message": "..." } }`를 제안한다. `401 AUTH_REQUIRED`(로그인 필요/세션 만료), `401 INVALID_CREDENTIALS`(로컬 로그인 실패), `403 ACCOUNT_INACTIVE`, `403 STORE_ACCESS_DENIED`, `409 IDENTITY_ALREADY_LINKED`, `409 LOCAL_IDENTITY_EXISTS`를 화면 상태와 맞춘다. 실제 코드·HTTP 상태는 프론트 연동 전 고정한다.
- 로컬 개발용 설정과 소셜 제공자 비밀값은 환경 변수로 관리하고 저장소에 커밋하지 않는다.

## 오기석·두 업무 백엔드에 전달할 내용

| 담당 | 필요한 계약 |
| --- | --- |
| 오기석 | 네 로그인 진입 수단, 첫 사용 모드·표시 이름 입력, `GET /auth/me`의 로딩/성공/401/403, 소셜 취소·실패, 로그아웃 후 보호 화면 해제 |
| 권문정 | 고객 API는 서버가 확인한 `account.id`만 본인 식별자로 사용. 클라이언트가 전달한 다른 계정 ID를 권한 근거로 사용하지 않음 |
| 홍지수 | 매장 API는 서버가 확인한 계정과 요청 대상 `store_id`의 현재 유효 소속·역할을 매 요청에 대조. 다른 매장·종료된 소속 거부 |

이 문서는 기석형님에게 직접 전달·승인받았다는 뜻은 아니다. API 경로·오류 코드·첫 사용 화면 순서는 프론트 작업자와 대조해 확정한다.

## 0단계 완료 기준과 남은 선택

- **확정:** 네 로그인 수단, 서버 세션+HttpOnly 쿠키, 로그인한 기존 계정에서 명시적 소셜 수단 연결, ERD의 계정·인증 수단·매장 소속 분리.
- **프론트 연동 전 확정 필요:** 실제 API 경로·오류 코드, 가입 직후 자동 로그인 여부, 첫 소셜 사용의 추가 입력 화면, 세션 만료 시간, 쿠키의 배포 도메인·`SameSite` 설정과 CSRF 구현 방법.
- **후속 단계:** 실제 마이그레이션·API·세션·소셜 제공자 연동과 V01/V12/V13 실행 결과. 이 문서 작성만으로 구현 완료를 표시하지 않는다.

참고: [유즈케이스 추적표](../requirements/traceability.md), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [논리 ERD 적용 원칙](data-model.md), [결정 목록](../decisions/open-questions.md), [검증 시나리오](../requirements/verification-scenarios.md).
