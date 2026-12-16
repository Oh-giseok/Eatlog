# 로컬 예약 검증 매장

## 기존 마이그레이션 명령으로 자동 등록

프로젝트의 기존 방식으로 Docker PostgreSQL을 시작하고 로컬 `.env`를 로드한 뒤,
프로젝트 루트에서 같은 명령을 실행한다.

```powershell
uv run --project apps/api python scripts/migrate_auth.py
```

현재 프로젝트의 로컬 Docker DB `eatlog`가 확인된 경우에만, 마이그레이션 완료 후
신규 테스트 매장을 자동 등록한다. 고객 조회·예약을 위한 매장이므로 계정 선택이나
CRM 소유자 부여가 필요 없다. 이미 연결된 매장 소유자와 직원 권한은 그대로 유지한다.
신규 데이터는 `scripts/demo_reservation_stores*.json` 이름으로 추가하고 사진은
`demo_reservation_images`에 넣는다. 적용할 SQL이 없어도 같은 명령이 신규 매장을 확인한다.

현재 데이터는 기존 5곳과 신규 95곳을 포함한다. 기존 시드의 메뉴 보강은 한 번만 실행한다.
구름서가 브런치는 기존 매장 ID를 유지하고, 이전 카페 메뉴는 이력 연결을 위해 비활성화한다.
브런치·이탈리안·버거 매장은 현재 서비스의 음식 분류인 양식을 사용한다.
실사형 이미지는 업종과 음식 유형에 맞춰 시드 매장끼리 공유한다.
메뉴 보강분은 각 매장 데이터의 `menu_supplement`에 기록한다. 음료·주류 6종은
`demo_reservation_images/eatlog_drinks`의 공통 PNG 원본을 사용한다.
기존 시드 음료는 원래의 이름·가격·분류가 일치하는 항목만 판매에서 내리며,
메뉴 ID와 과거 주문은 보존한다.
최종 음식 메뉴 갱신은 각 매장의 `menu_final`에 기록한다. 기존 항목은
시드 ID와 이름·가격·카테고리가 일치할 때만 가격을 바꾸거나 판매를 종료한다.
[매장별 변경 내역](demo_reservation_menu_review.md)에 로컬 DB 검수 결과를 기록했다.
추가 음식과 사이드의 목록은 각 매장의 `menu_expansion`에 기록한다.
기존 메뉴와 판매 상태를 수정하지 않고 새 메뉴만 등록한다.
[확장 후 매장별 검수 결과](demo_reservation_menu_expansion.md)에서 이전 구성을 대조할 수 있다.

업종별 발행 배치도는 각 매장 데이터의 `floor_plan_revision`에 기록한다.
기존 매장에서는 발행 배치도와 테이블이 이전 시드와 일치할 때만 적용한다.
배치도·테이블·좌석 배정 ID와 수용 인원은 유지하며, 수동 편집이 감지되면 등록을 중단한다.

전체 100곳의 최종 배치도는 `floor_plan_final`을 사용한다. 이전 `floor_plan_review`와
`floor_plan_revision`은 갱신 전에 기존 발행본의 수동 편집 여부를 확인하는 기준이다.
검수 대표 8곳의 테이블 좌표와 바 좌석은 유지한다. 오마카세의 바 좌석은 수용 인원
1명의 별도 예약 자원으로 등록하며, 기존 바 좌석이 있으면 해당 ID를 재사용한다.

로컬 API를 실행한 상태에서 전체 매장의 상세 정보, 이미지 응답 및 예약 가능 좌석을 확인한다.

```powershell
uv run --project apps/api python scripts/verify_demo_reservation_stores.py
```

등록 실패는 별도로 표시되며 완료된 마이그레이션은 유지된다. SQL만 적용하려면
실행할 셸에서 `EATLOG_SEED_DEMO_STORES=0`을 설정한다. Windows의 기존
`RegisterDemoStores.cmd`도 계속 사용할 수 있다.

## 명령줄에서 실행

프로젝트 루트에서 README의 방식으로 API 가상환경을 준비하고, 로컬 `.env`의
`DATABASE_URL`과 설정된 경우 `EATLOG_MEDIA_ROOT`를 현재 프로세스에 로드한다.
이 프로젝트의 Docker Compose PostgreSQL 및 저장소와 일치하는 마이그레이션 이력이 필요하다.
`--owner`에는 매장 권한을 부여할 기존 활성 로컬 계정 UUID를 지정한다.
처음부터 CRM 소유자가 필요한 환경에서는 자동 등록을 끈 상태로 마이그레이션을
실행한 뒤 아래 명령으로 매장을 생성한다.

```powershell
uv run --project apps/api python scripts/seed_reservation_stores.py --owner <account-uuid>
uv run --project apps/api python scripts/seed_reservation_stores.py --owner <account-uuid> --apply
```

기본 데이터 파일은 1차 5곳만 포함한다. 이후에는 새 고정 `key`가 포함된 별도
JSON 파일을 `--data`로 전달한다. 이미 등록된 키는 건너뛰므로 CRM에서 수정한
기존 설정은 유지된다. `demo_reservation_images`의 이미지는 실제 매장이나 음식의
기록 사진이 아닌, 각 가상 매장 콘셉트와 메뉴에 맞게 생성한 실사형 이미지다.
파일명 끝의 `0`은 매장 대표 이미지, `1`부터는 JSON의 메뉴 순서에 대응한다.
시드는 예약, 웨이팅, 쿠폰, 알림, 관심 등록이나 수신 동의를 생성하지 않는다.
운영 기록이 필요한 검증은 지정된 테스트 계정과 환경에서 기존 화면·API로 진행한다.

```powershell
uv run --project apps/api python scripts/seed_reservation_stores.py --cleanup suwon-hansik-01
uv run --project apps/api python scripts/seed_reservation_stores.py --cleanup suwon-hansik-01 --apply
```

정리는 기본적으로 미리보기다. 매장 설정이 편집됐거나 관련 데이터가 생기면 중단한다.
다른 매장이 쓰는 음식 분류는 그대로 둔다. 안전 검사를 통과하기 어려운 매장은
기존 CRM에서 진행 중인 업무를 종료하고 공개를 해제해 기록을 보존한다.
`.private/reservation-stores-*.json`은 환경별 소유권 기록이다.
`.pending`이 남아 있으면 DB 커밋 및 미디어 상태를 확인하기 전까지 재실행하지 않는다.

초기 일러스트 버전으로 이미 생성한 매장만 갱신할 때는 기존 명령에
`--refresh-photos-and-layout`을 추가한다. 소유권 기록과 현재 데이터가 일치해야
하며, 기존 활동 기록이나 수정이 발견되면 중단한다. 테이블의 기존 ID와
수용 인원은 유지한다. CRM 세션에 보관되는 도면 장식은 시드 대상에 포함되지 않는다.


## 0049 이후 시드 예약

기존 100곳도 마이그레이션 후 자동 등록 단계를 실행해야 한다. 자동 등록을 끈 경우 RegisterDemoStores.cmd를 실행한다. 매장 상세와 예약 목록의 is_demo가 true이면 POST /customer/me/demo-reservations, PATCH /customer/me/demo-reservations/{id}, POST /customer/me/demo-reservations/{id}/cancel을 사용한다. 조회는 공통 API를 사용한다. API 서버가 기본 10초 간격으로 시작·종료 시각을 확인한다. 기존 confirmed·called 앱 예약도 대상이며 취소·노쇼·유예 만료는 제외한다. 신규 시드 예약에는 POS 접수나 매출이 생성되지 않는다.
