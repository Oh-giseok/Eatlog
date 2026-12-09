# STAGE 04-4 AI 다중 조회 카드 계약

2026-12-09. C13 고객 챗봇과 M16 매장 챗봇의 카드 표시를 정리한다. 와이어프레임 1번의 예약·웨이팅·방문·CRM 화면 흐름을 유지하고, 2번의 배치 방향과 기존 MUI/CSS를 사용한다. 와이어프레임 자체를 조회 정책의 확정 근거로 삼지 않는다.

| 질문/화면 | READ 경로와 데이터 | 카드 및 이동 | 검증 |
| --- | --- | --- | --- |
| M16→M05 현재 웨이팅 | `store_active_waitlist` → `merchant/waitlist_reads.py` → `waitlist_entries`, `seat_allocations`; `reservations.manage` 및 세션 매장 재검증 | 순번·이름/호칭·인원·상태, 등록/경과, 호출/테이블의 3줄 카드. 호출 버튼은 대기 팀에만 비활성 표시. 웨이팅 관리 이동은 목록 아래 1회 | 격리 DB 0/1/5/6/10/20/21/24건 및 20+4 페이지, 권한 테스트. 실제 브라우저 미검증 |
| M16→M04 예약 고객 | `store_today_reservation_people` → `merchant/reservation_reads.py` → `reservations`; `reservations.manage` | 최대 5건부터 확대, 예약 관리 이동 | AI 회귀 테스트; 실제 클릭 미검증 |
| M16→M04/M05 현장 이름 후보 | `store_field_customer_candidates` → `merchant/extra_reads.py` → `reservations`, `waitlist_entries`; `reservations.manage` | 후보별 상태/날짜/선택. 20+4 서버 추가 조회. 동명이인은 선택 전 합산하지 않음 | 격리 DB 24건·권한 테스트; 실제 클릭 미검증 |
| M16→M06/M07 체류·CRM 후보 | `store_current_visits`, `store_current_visitor_people`, `store_customer_name_candidates` → `merchant/report_reads.py`, `merchant/extra_reads.py` → `visits`, `store_customers`; 각 Tool 권한 | 익명 체류와 실명 조회를 구분, 첫 5건과 서버 추가 조회 | AI 회귀 테스트; 실제 브라우저 미검증 |
| M16→M08/M11 메뉴·환불·리뷰 등 | 각 기존 Tool/서비스 → POS·환불·리뷰·문의 테이블 | 공통 목록에서 첫 5건, 5건씩 확대, 접기, 표시 건수. 환불·메뉴·좌석은 서버 페이지 지원 | AI 회귀 테스트; 카드 클릭 미검증 |
| C13 매장 검색 | `search_public_stores` → 기존 공개 검색 서비스 | 검색 카드에 첫 5건, 확대/접기 및 조회된 건수 | TypeScript·Vite 빌드; 실제 브라우저 미검증 |

`POST /ai/sessions/{session_id}/read-page`는 READ만 수행한다. 요청에 이름·필터가 있으면 URL 대신 본문으로 전달하고, 서버는 계정의 세션 소유권·매장 소속을 확인한 뒤 기존 Tool 권한으로 조회한다. 화면 문맥이나 모델이 만든 매장 ID를 권한 근거로 쓰지 않는다. 이 경로는 사용자 메시지, AI 응답, 실행 승인을 만들지 않는다.

`PagedItems`는 처음 5건, 클릭당 5건, 접기를 공통 제공한다. 서버가 실제 페이지를 지원하는 경우에만 다음 페이지를 요청한다. 조회 결과 ID로 중복을 거르고 정렬은 서비스의 기존 기준을 유지한다. 실시간 목록의 상태가 페이지 요청 사이에 바뀌면 offset 방식만으로 완전한 스냅샷을 보장할 수 없다. 이 경우 최신 목록을 다시 조회해야 한다.

레거시 예약·웨이팅·방문·고객·리뷰·문의 일부 서비스에는 원본 100/200건 또는 AI 20건 상한이 있다. 이 카드는 반환된 범위의 건수만 표시하고, 서버가 다음 페이지를 제공하지 않으면 더 보기로 전체 조회가 가능하다고 표시하지 않는다. 남은 기록은 해당 관리 화면에서 확인한다. 해당 서비스의 전체 서버 페이지는 공통 API 계약을 확장할 때 연결한다. `offset`은 현재 API에서 10,000까지 검증한다.

실제 호출 WRITE, 승인·테이블 배정, 운영 DB 변경, Migration, 패키지 설치는 이 단계 범위에 없다. 기존 대화 30일 보관, 매장 권한 및 개인정보 제한을 유지한다.
