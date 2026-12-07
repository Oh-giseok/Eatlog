# 1C 매장 메뉴·가격·이미지와 가상 POS·고객 표시 계약

2026-12-07 화면 연결 보정: CRM 1C에서 저장한 활성 메뉴는 POS를 열면 방문 선택 전에도 메뉴명·설명·현재 가격·이미지 카드로 표시된다. 이용 중인 테이블에 메뉴 ID·수량을 담아 주문하면 서버가 가격을 다시 조회해 계산한다. 가격 변경·판매 중지는 POS가 4초 간격으로 다시 읽으며 `메뉴 새로고침`으로 즉시 확인할 수도 있다. 고객의 공개 매장 상세도 `/customer/stores/{store_id}`의 활성 메뉴명·설명·가격·작은 이미지 URL을 읽어 표시한다. [V27](../requirements/verification-scenarios.md)에서 브라우저 주문·가격 변경·판매 중지를 검증했다. 아래 `화면 연결은 남음`은 이전 단계 기록이다.

작성일: 2026-12-07 (Asia/Seoul). 상태: **DB 재사용·백엔드 API 및 테스트 DB 검증 완료, CRM/POS/고객 화면 연결은 남음.** 1D 완료 후 첫 병합한다. 유즈케이스 M01·M06·C04, 1번 와이어프레임의 매장 설정·POS B35와 고객 매장 상세 흐름을 [대조표](../requirements/wireframe-reconciliation.md)에 따라 연결한다.

## DB와 파일 저장 경계

기존 `menu_items`에는 `name`, `description`, `current_price`, `currency`, `is_active`, `image_asset_id`가 있고, `media_assets`에는 매장 ID·파일 키·형식·크기·상태가 있다. `sales_order_items`는 주문 당시 메뉴명·단가를 별도로 저장한다. 영구 삭제 요구로 `0013_menu_hard_delete_history.sql`을 추가했다. 기존 주문의 메뉴 ID를 `menu_item_id_snapshot`에 이행하고 새 주문에서도 자동 보존한다. 메뉴 삭제 시 주문 행의 실시간 FK인 `menu_item_id`만 해제하므로 주문 당시 메뉴 ID·이름·단가·금액은 남는다.

이미지 원본 바이트는 PostgreSQL에 넣지 않는다. 서버는 업로드한 JPEG·PNG·WebP를 최대 1200px의 WebP와 최대 480px의 작은 WebP로 변환해 `EATLOG_MEDIA_ROOT` 아래에 보관한다. 환경변수가 없으면 프로젝트 `var/media/`를 사용하며 이 경로는 Git에서 제외된다. DB에는 `media_assets.storage_key`, `mime_type`, `byte_size`, `owner_account_id`, `store_id` 등 **메타데이터만** 저장한다. 현재 저장소는 개발용 로컬 파일 저장소이므로 팀원 간 이미지 파일 자체는 Git으로 공유되지 않는다. 다중 서버·배포 시에는 같은 저장소 계약을 객체 저장소로 바꿔야 한다.

업로드 요청은 비동기로 받아 최대 8MiB를 검사하고, 이미지 변환·파일 저장은 작업 스레드에서 처리한다. DB에 저장하지 않는 것과 비동기 처리만으로 네트워크 사용량이 줄어드는 것은 아니다. 고객·POS 화면에는 작은 WebP URL을 제공하고 브라우저가 필요할 때 별도 요청하도록 해 전송량을 줄인다. 고객 공개 이미지는 5분, 매장 전용 이미지는 1분 캐시한다. 업로드 이미지는 EXIF 방향을 적용하고 원본 메타데이터를 제거한다.

## API 흐름

| 요청 | 역할 | 성공/거부 |
| --- | --- | --- |
| `POST /stores/{store_id}/settings/menu-images` | 소유자 또는 명시적 `stores.settings.manage` 권한 직원이 원시 이미지 파일 바이트를 전송. `Content-Type: image/jpeg\|image/png\|image/webp`, 선택적 `X-File-Name` | `201 {asset_id, preview_url}`. 8MiB 초과 413, 잘못된 이미지 422, 지원 외 형식 415 |
| `GET/POST /stores/{store_id}/settings/menu` | 비활성 포함 목록/메뉴 생성. `name`, 양수 `current_price`, 3글자 대문자 통화(기본 `KRW`), 선택적 `description`, `image_asset_id` | 같은 매장만 조회·저장. 다른 매장·만료/미준비 이미지 ID 422 |
| `PATCH /stores/{store_id}/settings/menu/{menu_item_id}` | 이름·설명·가격·통화·판매 상태·이미지를 필요한 필드만 수정. `image_asset_id:null`로 제거 가능 | 타 매장 메뉴 404, 입력 오류 422. `is_active:false` 판매 중지는 나중에 재개 가능 |
| `DELETE /stores/{store_id}/settings/menu/{menu_item_id}` | 소유자 또는 `stores.settings.manage` 직원의 명시적 영구 삭제 | 성공 204, 권한 없음 403, 없는 메뉴 404. 메뉴 행은 제거하고 과거 주문 스냅샷은 보존 |
| `GET /stores/{store_id}/pos/menu` | POS가 같은 매장의 **활성 메뉴만** 현재 가격과 작은 이미지 URL로 조회 | `pos.manage` 권한 필요. 비활성 메뉴는 제외 |
| `GET /customer/stores/{store_id}` | 고객에게 공개 매장의 활성 메뉴·가격·이미지 URL 표시 | 신규 비공개 매장은 기존처럼 404 |

이미지 바이트 조회는 매장 설정 미리보기 `/stores/{store_id}/settings/menu-images/{asset_id}/{thumb|full}`, POS `/stores/{store_id}/pos/menu-images/{asset_id}/{thumb|full}`, 고객 `/customer/menu-images/{asset_id}/{thumb|full}`로 분리한다. 매장/직원 경로는 로그인·매장 권한을 재검증한다. 고객 경로는 **공개 매장에 붙은 활성 메뉴의 준비된 이미지**만 반환하며 비공개·미연결·비활성 이미지는 404다. 응답의 `image_url`은 API 기준 상대 경로이므로 웹의 `/api` 프록시를 쓰는 기석 화면은 해당 접두사를 붙여 불러온다.

메뉴 관리와 POS 주문은 같은 매장 advisory lock을 사용한다. 주문 API는 클라이언트 단가를 받지 않고 활성 `menu_items.current_price`를 서버에서 조회한다. 가격 변경 후 새 주문에는 새 가격을 쓰고, 이미 저장된 `sales_order_items.unit_price`·`name_snapshot`은 그대로 둔다. 주문 재시도도 기존 주문 금액을 반환한다. 0원 메뉴는 현재 POS가 0원 단독 주문을 받지 않으므로 1C 설정 API에서 허용하지 않는다.

영구 삭제 후 메뉴는 CRM 설정·POS·고객 상세에서 사라지고 새 주문에 사용할 수 없다. 기존 주문 응답과 같은 `source_key` 재시도에는 `menu_item_id_snapshot`을 원래 메뉴 ID로 반환한다. 이 ID로 메뉴별 과거 판매를 묶을 수 있지만, 삭제된 메뉴의 현재 설명·이미지는 다시 조회할 수 없다. 고객 이탈 분석은 주문 ID만으로 성립하지 않으며 방문·확인된 고객 연결과 기간별 집계가 필요하다. 다른 메뉴나 매장 이미지가 참조하지 않는 이미지의 메타데이터·파일만 함께 제거한다.

## 검증·화면 인계

전용 `eatlog_test` DB의 `tests.test_store_onboarding` 6건에서 메뉴 저장→POS 활성 목록→주문 스냅샷→가격 변경 후 새 주문→판매 중지→영구 삭제, 삭제 후 주문 이력·같은 요청 키 재시도·새 주문 거부를 확인했다. PNG 업로드→WebP 파일·작은 이미지→DB 메타데이터→비공개 고객 404→테스트용 공개 후 고객 상세 이미지→판매 중지 후 고객 404, 공유 이미지 보존·마지막 참조 삭제 시 파일 정리도 확인했다. `tests/integration_schema.py`의 새 DB·기존 DB 이행과 관련 회귀 16건이 통과했다. 실제 CRM 메뉴 설정·POS 메뉴 선택·고객 이미지 화면은 기석의 연결 작업이며, 업로드 중·실패·이미지 없음 상태를 포함해 1D 전 단계별로 대조한다.
