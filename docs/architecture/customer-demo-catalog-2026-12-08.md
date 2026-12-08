# 고객 메인 가상 매장 카탈로그

2026-12-08 사용자 결정. 고객 메인에는 지역을 고정 분류로 두지 않고 음식 종류별 가상 매장을 표시한다. 지역 선택과 현재 위치는 기존 검색 화면으로 이동한다.

| 추적 항목 | 현재 구현 |
| --- | --- |
| 유즈케이스·화면 | C01 고객 메인 `오늘 뭐 먹지?` 및 가격대별 매장, `apps/web/src/customer-pages.tsx` |
| 시드 자료 | `apps/web/src/customer-demo-restaurants.ts`의 읽기 전용 75곳. 한식·중식·일식·양식·분식 각 15곳; 카페 홈 탭 제거 |
| 노출 정보 | 창작 상호, 서울 지역명, 대표 메뉴, 시연용 1인 가격대. `전체` 탭은 각 음식 종류에서 3곳씩 교차 노출 |
| 데이터 경계 | 시드 매장은 실제 `stores`·`store_staff`·CRM·예약·웨이팅·방문에 연결되지 않는다. PostgreSQL 마이그레이션과 외부 API 호출은 없음. 검색 화면의 EatLog·카카오 조회는 별도 유지 |
| 검증 | 각 종류 15곳, 총 75곳, 이름 중복 0건, 카페 홈 탭 제외, 웹 빌드. 실제 브라우저 화면 조작은 후속 확인 |

이름은 [서울관광재단 중식당 소개](https://korean.visitseoul.net/restaurants/%EB%82%9C%ED%96%A5/KOP000446), [도쿄 관광 공식 이자카야 안내](https://www.gotokyo.org/kr/story/guide/pub-grub-decoded-a-guide-to-japanese-izakaya/index.html), [중식 상호 유형 자료](https://contents2.kocw.or.kr/KOCW/document/2016/honam/kwonsooyoun/4.pdf)를 참고해 새로 작성했다. 실제 매장명·주소·사진을 복사하지 않았다. 일본식 매장은 일본어 발음을 한글로 적고 이자카야·사케바·오뎅바도 포함했다.

가상 매장은 화면을 채우는 읽기 전용 카탈로그다. 실제 예약을 연결할 때는 가상 예약의 소유·좌석·상태 계약을 별도로 정해야 하며, CRM 매장으로 자동 전환하지 않는다.
