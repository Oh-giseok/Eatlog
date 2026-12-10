# 12월 10일 READ 카드 및 답변 모드 검수

## 1. 모델과 실제 요청

환경변수로 선택한 단일 모델 gpt-6-luna에서 한국어 응답, 연속 도구 호출, 스트리밍 완료 및 대화 복원을 확인했다. temperature 0.2 단독은 400, reasoning.effort none과 temperature 0.2 또는 0.9는 성공했다. low 단독은 성공했으나 low와 0.2 조합 및 minimal은 400이었다. 모든 가능한 값의 조합을 검증하지는 않았다. 도구 호출 경로의 상한은 0.2이며 데이터 모드 0.1, 분석·전략·창의의 조회 단계 0.2를 관찰했다. 표현 단계 목표는 분석 0.3, 전략 0.5, 창의 0.9다. 자동은 사실·일반 대화·상담·아이디어에 따라 기존 설정을 사용한다.

## 2. 카드 및 그래프 조사

고객은 CustomerReadView 제목 키, 매장은 read_views.project의 명시적인 이름 비교 및 FIELDS로 센다. 한 계약에서 요청에 따라 복수 섹션을 선택할 수 있다. 고객 통합 검색은 별도의 StoreResults 렌더러를 공유한다.

**고객 17개**

`search_public_menus_by_price`, `get_public_store_detail`, `my_reservations`, `my_reservation`, `my_waitlist`, `my_waitlist_entry`, `my_visits`, `my_visit`, `reservation_floor_plan`, `reservation_available_times`, `public_booking_policy`, `my_notifications`, `my_reviews`, `public_store_reviews`, `my_complaint_list`, `my_complaint_detail`, `search_external_places`

**매장 47개**

`get_own_store_operations`, `store_active_waitlist`, `store_booking_comparison`, `store_booking_name_candidates`, `store_booking_status_list`, `store_complaint`, `store_complaint_summary`, `store_complaints`, `store_current_policy`, `store_current_seats`, `store_current_visitor_people`, `store_current_visits`, `store_current_waiting`, `store_customer`, `store_customer_attributed_payments`, `store_customer_booking_analysis`, `store_customer_name_candidates`, `store_customer_overview`, `store_customer_payment_menu_analysis`, `store_customer_visit_analysis`, `store_customers`, `store_daily_report`, `store_field_customer_candidates`, `store_layout_overview`, `store_menu_settings`, `store_no_show_report`, `store_operations_report`, `store_order_detail`, `store_pos_menu`, `store_pos_report`, `store_recorded_payments`, `store_refunds`, `store_repeat_visits`, `store_reservation`, `store_reservations`, `store_review_report`, `store_reviews`, `store_sales_summary`, `store_selected_customer_membership`, `store_today_operations`, `store_today_reservation_people`, `store_unsettled_orders`, `store_visit`, `store_visit_comparison`, `store_visits`, `store_waitlist`, `store_waitlist_entry`

| 유형 | 표시와 개선 |
|---|---|
| 고객 매장·메뉴·영업시간·검색 | 공개 데이터와 기존 상세 이동 유지. 공통 목록 여백과 건수 개선 |
| 본인 이용 기록·좌석·슬롯·알림 | 날짜와 단위 정리. 전체 미확인 건수는 실제 값이 있는 경우에만 표시 |
| 매장 운영·예약·웨이팅·방문 | 수치와 단위 정렬. 웨이팅 팀 수 조회의 예상시간 설명 제거 |
| 방문객 비교 막대 그래프 1종·예약 기간 비교 | 각 기간의 날짜·인원·건수를 함께 표시. 종료일 제외 경계, 0명 막대 너비 0 |
| 주문·메뉴 수량·결제·환불 | 판매 수량 기준 축약, 금액의 유효 소수 자릿수 유지 |
| 고객·회원·포인트·쿠폰·리뷰·문의 | 기존 상세와 권한을 유지하고 공통 목록·날짜 표시 적용 |

## 3. 보조 설명 판단 기준

오늘 포함 여부, 취소 제외 판매 수량, 결제 귀속 범위, 표본 부족은 해석에 필요하다. 짧은 목록이 완결되면 표시 건수를 생략하고, 추가 페이지나 서버 상한이 있으면 범위를 유지한다. 예상 대기시간이나 변화율의 산정 한계는 해당 질문에서 설명한다. 방문이 0명인 이전 기간에는 변화율을 생성하지 않는다. 실제 등록한 메뉴 설명은 보존한다.

## 4. 실제 모델 비교

동일한 격리 매장에서 8문항을 각 5개 모드로 조회했다. 웨이팅 질문에서는 모두 store_current_waiting을 사용해 대기 0팀·호출 0팀으로 일치했다. 아래는 같은 이벤트 추천 질문에 대한 실제 답변 일부다. 조회 기간 선택에는 모드별 차이가 있었다.

| 모드 | 응답 발췌 |
|---|---|
| auto | 현재 등록 메뉴가 확인되지 않고, 최근 완료된 7일(12월 3~9일)과 직전 7일 모두 방문 기록이 0건이라 매장 특성이나 고객 반응에 맞춘 이벤트를 단정하기는 어렵습니다. 우선 큰 할인이나 경품 비용을 쓰기보다, **방문 이유를 시험하고 반응을 기록… |
| data | 최근 완료된 7일(2026년 12월 3~9일)과 직전 7일 모두 방문 기록이 0건이라, 현재 자료만으로는 매장 특성이나 고객 반응에 맞춘 이벤트를 고르기 어렵습니다. 등록 메뉴도 조회되지 않아 특정 메뉴를 활용한 행사는 제안하지 않겠습니다.  우선 비… |
| analysis | 현재 등록된 메뉴가 없어, 메뉴 구성이나 가격에 맞춘 이벤트를 구체적으로 추천하기는 어렵습니다. 원가·수요 자료도 확인되지 않아 할인율이나 예상 수익을 단정할 수 없습니다.  우선은 비용 부담이 적고 반응을 확인하기 쉬운 방식이 적합합니다.  - **… |
| strategy | 최근 완료된 30일(2026년 11월 10일~12월 9일) 방문 기록과 직전 30일 모두 방문 0건으로 확인되어, 현재 자료만으로는 어떤 이벤트가 매장에 가장 잘 맞을지 판단하기 어렵습니다. 이 수치만으로 실제 수요가 없다고 단정할 수도 없습니다.  … |
| creative | 최근 완료된 7일(12월 3~9일)과 직전 7일 모두 방문 기록이 0건이고, 등록 메뉴도 확인되지 않아 매장 특성에 맞춘 이벤트를 단정하기는 어렵습니다. 우선 비용 부담이 낮고 반응을 확인할 수 있는 소규모 테스트를 권합니다.  - **재방문 쿠폰 테… |

빈 방문·메뉴 자료에서는 전략·창의가 모두 소규모 시험을 제안하는 경향을 보였다. 이후 전략 지침에 우선순위와 성과 측정, 창의 지침에 서로 다른 참여 방식을 보강했다. 별도 격리 사례의 실제 재호출에서 전략은 비용·참여 측정, 창의는 투표와 참여 아이디어를 제시했다. 수정 후 40개 전체를 재호출하지는 않았다.

서버가 매장 수동 모드를 실제 적용해 생성한 답변만 applied_answer_mode를 가진다. 기존 응답 JSON을 사용하고 실시간 응답과 CRM 복원·미리보기가 같은 작성자 표시를 쓴다. 데이터 → 분석 → 자동으로 전환한 단일 스트리밍 세션의 저장값을 확인했다. 자동 분류, 고객 답변, 과거 기록의 누락값은 표시하지 않는다.

## 5. 파일 및 검증

| 파일 | 목적 |
|---|---|
| agent.py, router.py, sessions.py | 모델 계약, 모드 지침, 답변별 모드 반환과 복원 |
| ai-chat-client.ts, ai-chat.tsx, crm-ai-history.tsx | 실시간·복원·미리보기에서 서버값 표시 |
| ai-chat-parts.tsx, ai-chat.css | 작성자, 목록, 날짜, 수치 및 그래프 렌더링 |
| test_ai_agent.py, test_ai_answer_modes.py, test_ai_merchant_catalog_reads.py, test_ai_sessions_db.py | Luna 모델 계약·지침과 DB 복원 회귀 |
| ai-store-results.test.mjs | React 카드·기간 경계·막대·모드 표시 회귀 |
| traceability.md 및 이 문서 | 유즈케이스 연결 및 직접 검수 |

AI 261건 통과. 기본 백엔드 371건 중 368건 통과, 전용 DB 조건의 3건은 해당 DB에서 모두 통과. 별도 고객용 50건 통과. TypeScript와 Vite 빌드 통과. Edge의 대표 카드 페이지에서 긴 이름, 좁은 폭과 넓은 폭, 더 보기와 접기, 가로 넘침을 검증했다. 로그인한 전체 앱의 모든 카드·기기 조합은 직접 검수가 남았다.

## 6. 직접 검수

| 화면 | 질문 및 기대 결과 |
|---|---|
| 고객 | ‘순대국 메뉴랑 가격 알려줘’, ‘내 예약 내역 보여줘’. 실제 메뉴·가격·날짜와 상세 이동 확인 |
| 매장 | ‘최근 7일 방문객 비교해 줘’, ‘메뉴 판매 수량 알려줘’. 기간·인원·건수와 순위 단위 확인 |
| 보조 설명 | ‘웨이팅 몇 팀이야?’ 이후 ‘예상 대기시간도 알려줘’. 각 질문에 필요한 설명만 표시 |
| 데이터 | ‘지금 웨이팅 몇 팀이야?’ 실제 팀 수와 데이터 모드 표기 |
| 분석 | ‘지난주보다 방문객이 늘었어?’ 증감과 표본 한계 |
| 전략 | ‘방문객을 늘리려면 무엇부터 할까?’ 우선순위와 측정 방법 |
| 창의 | ‘우리 매장에 맞는 이벤트 두 가지 추천해 줘.’ 참여 방식과 실제 운영 사실 구분 |
| 자동 | ‘최근 주문 현황 알려줘.’ 별도 모드명 없이 질문에 적합한 답변 |
| 이력 | 한 대화에서 데이터 → 창의 → 자동 전환 후 CRM 미리보기·불러오기·재로그인. 이전 답변별 모드 유지, 다른 매장·계정 대화 격리 확인 |
