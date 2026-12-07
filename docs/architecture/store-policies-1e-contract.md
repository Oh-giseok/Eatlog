# 1E 예약·웨이팅 운영 정책 버전 계약

작성일: 2026-12-07. 범위: M01·M04·M05/B20·B02·B03, 고객 C05·C07. [와이어프레임 대조](../requirements/wireframe-reconciliation.md)의 매장 설정→고객 신청→CRM 처리 흐름을 따른다. **DB·매장 API·기존 예약/웨이팅 조회/저장과 CRM 1E 조회·발행 화면을 연결했다.** 1F 공개 준비 검사와 2단계 실제 공개는 별도다.

기존 `operating_policies`의 `(store_id,version)`과 효력 구간, `reservations.policy_id`·`waitlist_entries.policy_id`를 사용한다. `0014`는 매장별 효력 구간 중첩을 DB에서 거부하고 `(store_id,publish_request_key)`를 유일하게 만든다. 새 버전 발행은 매장 단위 트랜잭션 잠금 안에서 기존 현재 버전의 `effective_to`를 새 버전 시작 시각으로 닫고 새 행을 삽입한다. 기존 예약·웨이팅의 `policy_id`와 당시 유예시간 등 정책 필드는 수정하지 않는다. 호출 만료·예약 지각 처리는 기존 건에 연결된 정책을 읽는다.

| API | 권한 | 결과 |
| --- | --- | --- |
| `GET /stores/{store_id}/settings/policies` | `stores.settings.read` | `current_policy`, `pending_policy`, `versions`를 반환. 다른 매장 접근 거부 |
| `POST /stores/{store_id}/settings/policies` | `stores.settings.manage` | `request_key`로 재시도 중복 발행 방지. `published_policy`와 최신 상태 반환 |

발행 요청은 `request_key` UUID, `activation`=`now` 또는 `scheduled`, 예약/웨이팅 사용 여부, `confirmation_mode`, `booking_unit`, 간격·체류·예약 도착 유예·웨이팅 호출 유예를 포함한다. `scheduled`에는 시간대가 포함된 미래 `effective_from`이 필요하다. `now`에는 이 필드를 보내지 않는다. 현재 실제 예약 코드는 즉시 확정·개별 테이블 배정만 지원하므로 `confirmation_mode="instant"`, `booking_unit="table"`만 허용한다. 예약 ON이면 간격·체류·도착 유예, 웨이팅 ON이면 호출 유예를 요구한다. 취소 규칙의 새 해석은 확정되지 않아 기존 `cancellation_rule`을 그대로 복사한다.

한 매장에 아직 발효 전 버전이 있으면 추가 발행은 `POLICY_PENDING_EXISTS`로 거부한다. 같은 요청 키와 같은 내용은 기존 발행 결과의 `published_policy`를 반환하고, 내용이 다르면 `POLICY_REQUEST_KEY_CONFLICT`다. 과거/현재/미래 구간의 중복은 `POLICY_VERSION_CONFLICT`로 거부한다. 적용 시각이 지난 예약 발행은 `POLICY_EFFECTIVE_TIME_PAST`다. 현재 발행 API는 예정 버전 취소·변경을 제공하지 않는다. 발행 전 화면에서 내용을 확인하도록 하고, 예정 버전 수정 정책은 후속 결정에 남긴다.

CRM 1E 화면은 서버의 현재·예정 버전을 조회하고, 사용 여부를 끈 기능의 시간 입력은 요구하지 않는다. 즉시 적용은 `activation="now"`로 보내며 미래 적용은 매장 IANA 시간대의 현지 날짜·시각을 UTC 시각으로 변환해 `activation="scheduled"`와 함께 보낸다. 발행 전 검토·확인 뒤 UUID 요청 키를 생성하고, 같은 내용의 실패 재시도에는 같은 키를 사용한다. 성공 후 서버 상태를 재조회해 버전·적용 시각을 표시하며 예정 버전이 있으면 추가 발행을 막는다. 저장 화면은 실제 CRM에서 동작하지만, 브라우저에서 점주 계정으로 저장·재조회하는 시현은 별도 확인 대상이다.

검증: 전용 `eatlog_test`의 `test_store_onboarding`에서 즉시 발행→기존 예약·웨이팅 보존→새 버전 선택→예정 버전·중복 요청·권한·DB 중복 구간 거부를 확인한다. `tests/integration_schema.py`는 신규·기존 스키마에 `0014` 적용과 중첩 제약을 검사한다. 로컬 개발 DB에도 `0014`를 적용했다. 웹 `npm.cmd run build`가 통과했다. 고객 예약 가능 시간과 신청은 현재 발효 정책만 사용하며, 매장 공개는 점주의 별도 요청 API를 따른다.
