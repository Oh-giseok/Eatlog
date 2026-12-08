# 카카오 장소 검색 백엔드 계약

2026-12-08 (Asia/Seoul). **백엔드 검색 구현·카카오 실호출 확인·고객 검색 화면 연결 완료. 외부 식당 가상 상세·예약은 미구현.**

## 범위와 추적

| 항목 | 연결 |
| --- | --- |
| 유즈케이스 | C02 고객 매장 검색, C04 매장 상세 진입의 앞 단계 |
| 화면·흐름 | `apps/web/src/customer-booking-flow.tsx`의 고객 홈 검색어·매장 검색 화면. 1번 고객 와이어프레임의 검색→매장 상세 흐름을 유지하고 2번 모바일 화면의 플랫·미니멀 배치를 참고. EatLog 매장은 기존 상세·예약, 카카오 결과는 별도 출처 칩과 카카오맵 링크로 표시 |
| API 모듈 | `apps/api/src/eatlog_api/domains/discovery/kakao_places.py`, `GET /customer/places/search` |
| 데이터 엔터티 | EatLog 매장 `stores`·`menu_items`는 기존 DB 조회. 카카오 장소 검색 결과는 DB에 저장하지 않으며 새 마이그레이션 없음 |
| 검증 | `tests/customer/test_kakao_place_search.py`: `FD6` 필터, 술집 유지·타 카테고리 제거, EatLog 우선, 카카오 페이징, 실패 시 EatLog 유지, `no-store` |

## 요청·응답

`GET /customer/places/search?q=성수동 음식점&page=1&size=10`은 공개된 EatLog 매장과 카카오 장소를 조회한다. `q`는 필수(공백만 불가, 100자 이하), `page`는 1~45, `size`는 카카오 한 페이지 1~15건이다. 첫 페이지에만 EatLog 매장을 먼저 넣고, 이어서 카카오 결과를 표시한다. `next_page`는 카카오의 다음 페이지 번호이며 없으면 `null`이다. 한 페이지의 EatLog 결과는 기존 내부 검색 전체이므로 화면에서는 섹션으로 분리해 표시하는 편이 적절하다.

결과 필드는 `source`(`eatlog`/`kakao`), 문자열 `id`, `name`, `address`, `category`, `place_url`이다. EatLog 결과의 `id`는 기존 UUID의 문자열 표현이다. 카카오 결과의 `id`는 카카오 장소 ID다. 카카오가 내려준 `FD6`만 반환하고, 상세 분류가 술집인 장소는 유지한다. 카페 `CE7` 포함 여부는 이번 단계에 추가하지 않았다. 이름·주소가 정확히 일치하는 EatLog 매장은 요청 중에만 중복 제거한다.

카카오 키가 없으면 `external_error=KAKAO_LOCAL_NOT_CONFIGURED`, 키 권한 문제(401/403)는 `KAKAO_LOCAL_NOT_AUTHORIZED`, 쿼터 초과(429)는 `KAKAO_LOCAL_RATE_LIMITED`, 나머지 호출 실패·응답 이상은 `KAKAO_LOCAL_UNAVAILABLE`을 반환한다. 모두 EatLog 결과를 유지한다. 응답에는 `Cache-Control: no-store`를 설정한다. 기존 `GET /customer/stores`·상세·예약 계약은 변경하지 않는다.

## 실행 설정·데이터 경계

서버는 `EATLOG_KAKAO_LOCAL_REST_API_KEY`가 있으면 이를 쓰고, 없으면 기존 카카오 로그인용 `EATLOG_KAKAO_CLIENT_ID`를 REST 키로 사용한다. 같은 카카오 앱을 쓰려면 카카오맵 API를 활성화해야 한다. 키는 `.env`에만 두고 Git·클라이언트에 전달하지 않는다.

카카오 검색은 요청 때마다 직접 호출한다. 카카오 측은 장소 ID와 링크 외에 장소명·주소·좌표·카테고리를 DB나 장기 캐시에 저장해 재사용하는 방식을 허용하지 않는다고 안내했다. 가상 메뉴·사진·좌석·예약 데이터는 카카오 응답과 분리해서 후속 계약으로 설계한다. 특히 **카카오 검색 식당의 가상 예약은 이번 구현 범위가 아니다.** 외부 장소에 CRM 계정·매장 소속을 만들지 않으며 기존 EatLog CRM 예약으로 연결하지 않는다.

## 화면 인계·남은 검증

고객 홈 검색어 및 고객 매장 검색 화면을 이 API로 전환했다. `source=eatlog`만 기존 UUID 상세·예약 API로 진입한다. `source=kakao`는 현재 카카오맵 장소 링크를 열며, 별도 가상 상세·예약 경로가 마련되기 전까지 EatLog UUID 상세·예약 버튼으로 보내지 않는다. 카카오 검색 실패, 검색 중, 결과 없음, 다음 페이지를 구분해 표시한다. 카카오 검색 식당의 메뉴·사진·가상 좌석·예약 UI는 후속 구현이다.

카카오맵 API 활성화 전에는 로컬 `.env`의 카카오 로그인 REST 키로 `서울역 음식점`·`FD6` 요청이 **HTTP 403**이었다. 사용자 활성화 후 같은 키의 실제 요청은 **HTTP 200·음식점 3건·다음 페이지 있음**으로 바뀌었다. EatLog 검색 라우터에 실제 카카오 응답을 통과시킨 결과도 **HTTP 200, `source=kakao` 3건, `next_page=2`, `external_error=null`, `Cache-Control: no-store`**였다. 이 라우터 검증은 내부 매장 조회를 빈 함수로 대체했다. 웹 프록시를 통한 실제 `서울역 음식점` 검색은 카카오 10건·다음 페이지 2·오류 없음이었다. 웹 빌드는 성공했으며 로그인한 고객의 브라우저 조작과 실제 EatLog 매장 결과의 동시 표시는 아래 검증 시나리오에 따라 확인한다. 카카오 장소 정보 보관 및 연결 기준은 [카카오 로컬 API 안내](https://developers.kakao.com/docs/ko/kakaomap/rest-api)와 [카카오 개발자 답변](https://devtalk.kakao.com/t/api/152683)을 따른다.
