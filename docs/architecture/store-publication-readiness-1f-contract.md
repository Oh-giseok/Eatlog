# 1F 매장 공개 준비 검사 계약

작성일: 2026-12-07. 범위: M01/B20 설정 완료 확인 → 2단계 점주 공개. [와이어프레임 대조](../requirements/wireframe-reconciliation.md)의 매장 설정 흐름과 [1A~1E 계약](store-policies-1e-contract.md)을 따른다. **1F 조회는 `stores.is_published`를 변경하지 않는다.** 점주 공개 API와 고객 검색 노출은 [별도 2단계 계약](store-publication-stage-2-contract.md)을 따른다.

`GET /stores/{store_id}/settings/publication-readiness`는 `stores.settings.read` 권한이 있는 매장 소속 계정에게만 `ready`, `missing`, 항목별 `checks`(`key`, `step`, `count`, `required_min`, `complete`), `is_published`, `evaluated_at`을 반환한다. 타 매장·비활성 소속·비로그인은 API에서 거부한다. 점주/허용 직원이 볼 수 있는 결과이며 공개 권한을 부여하지 않는다.

| 단계·검사 키 | 공개 준비 조건 |
| --- | --- |
| 1A `basic_info` | 매장명·주소가 비어 있지 않고 유효한 시간대가 설정됨 |
| 1B `active_tables` | 활성 테이블 1개 이상 |
| 1B `published_floor_plan` | 현재 유효한 발행 배치도 1개에 활성 테이블 배치 1개 이상. 초안·미래 예정·비활성 테이블 배치는 제외 |
| 1C `active_menu_items` | 판매 중이며 이름과 양수 가격이 있는 메뉴 1개 이상. 사용자 결정에 따라 공개 필수 |
| 1D `operating_hours` | 주간 영업 구간(`open`) 1개 이상. 브레이크·날짜 예외만으로 완료 처리하지 않음 |
| 1E `effective_policy` | 현재 발효 중인 지원 정책 버전이 정확히 1개. 예약/웨이팅 ON에 필요한 간격·체류·유예 값이 채워져 있어야 함 |

`ready`는 모든 필수 검사가 참일 때만 참이다. 1E 정책에서 예약 또는 웨이팅을 명시적으로 끌 수 있으나, 고객 화면은 2단계에서 해당 행동을 숨기거나 비활성화해야 한다. 현재 `1A setup_progress`는 각 데이터의 존재를 요약한 값이며, 공개 가능 판정은 이 1F 결과를 사용한다. 2단계 공개 API는 같은 `evaluate_publication_readiness`를 **매장 잠금과 점주 권한 검사 뒤에 다시 실행**해야 한다. 화면의 이전 조회 결과만 신뢰해서 공개하면 안 된다.

사용자 결정에 따라 **공개된 매장**에서는 마지막 판매 메뉴 삭제·판매 중지, 마지막 활성 테이블 비활성화, 마지막 주간 영업 구간 제거로 새 미충족 항목이 생기면 같은 트랜잭션에서 `PUBLISHED_STORE_REQUIRES_SETTINGS`(409)로 거부한다. 다른 메뉴가 남는 변경은 허용한다. 신규 공개는 2단계에서 같은 검사 함수를 매장 잠금 아래 재실행한다. 기존에 이미 공개됐으나 설정이 부족한 레거시 매장은 자동 비공개로 바꾸지 않고, 부족한 항목을 보완할 수 있다. 이미 충족한 항목을 새로 잃는 변경은 이 경우에도 거부한다. 기존 물리 엔터티만 조회하므로 1F 자체의 마이그레이션은 없다. 전용 `eatlog_test`에서 빈 매장 → 메뉴·테이블·배치도 발행·영업시간·정책 저장 → 준비 완료, 마지막 필수 항목 제거의 공개 전/후 차이, 고객 비공개 유지와 타 매장 권한 거부를 검증한다.
