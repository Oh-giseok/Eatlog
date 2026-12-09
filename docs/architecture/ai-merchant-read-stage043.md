# STAGE 04-3 매장 READ 연결·대화 복원 대조 (2026-12-09)

범위: M16 매장 AI와 C13 고객 AI의 기존 카드 UI. [출처 목록](../sources/index.md)의 실행 코드·물리 DB를 우선하고 [기능 추적표](../requirements/traceability.md), [와이어프레임 대조표](../requirements/wireframe-reconciliation.md), [결정 목록](../decisions/open-questions.md)을 대조했다. 와이어프레임과 Notion 논리 초안은 확정 정책이 아니다. 기존 [STAGE 04](ai-merchant-read-stage04.md), [04-1](ai-merchant-read-stage041.md), [04-2](ai-merchant-read-stage042.md)의 조회·개인정보 계약을 유지한다.

공통 실행 경로: `agent.py` 질문 문맥/Tool 선택 → `tools.py` 입력 스키마와 Tool Registry → `harness.py` 실행 권한 → 아래 서비스의 매장 소속·역할 재검사 → 실제 DB → `read_views.py` 카드 투영 및 `privacy.py` 모델 최소화 → `sessions.py` 서버 저장/복원 → `ai-chat-parts.tsx` 카드 → `ai-chat.tsx` 허용된 내부 화면. 질문 오타·구어체·날짜·후속 문맥은 기존 agent/harness 규칙을 사용한다. 이번 변경에서 각 표현의 실제 모델 선택은 새로 검증하지 못했다.

| UC / 화면·질문 범위 | AI Tool → 서비스/API → 물리 데이터 | 카드·이동 / 상태 / 검증 |
| --- | --- | --- |
| M01·M03 / 매장 정보·영업시간·예외·운영 정책 | `get_own_store_operations` → `merchant/store_reads.py` → `stores`, `store_hours`, `store_hours_exceptions`; `store_current_policy` → `merchant/catalog_reads.py` → `operating_policies`; `stores.settings.read` | 매장·시간·정책 카드 → 매장 설정. PASS 자동화, 브라우저 NOT VERIFIED. |
| M01·M06 / 등록 메뉴·POS 판매 메뉴 | `store_menu_settings`, `store_pos_menu` → `merchant/catalog_reads.py` → `store_menus`; 각각 `stores.settings.read`, `pos.manage` | 메뉴·가격 카드 → 매장 설정. PASS 자동화, 브라우저 NOT VERIFIED. |
| M02·M04 / 테이블·배치·현재 좌석 | `store_layout_overview`, `store_current_seats` → `merchant/catalog_reads.py`, `merchant/seat_reads.py` → `store_tables`, `store_floor_plans`, `seat_allocations`; 각각 설정/좌석 권한 | 테이블·좌석 카드 → 매장 설정. PASS 자동화, 브라우저 NOT VERIFIED. 향후 예약 가능 여부와 현재 빈자리 구분. |
| M04 / 오늘 예약·미입장·취소·노쇼 고객 | `store_today_operations`, `store_today_reservation_people` → `merchant/comparison_reads.py`, `merchant/reservation_reads.py` → `reservations`, `visits`; `reservations.manage`, `visits.read` | 현황·개별 예약 카드 → 대시보드/예약 관리. PASS 자동화, 브라우저 NOT VERIFIED. |
| M04·M05 / 기간·상태·이름·상세 예약/웨이팅 | `store_booking_status_list`, `store_booking_name_candidates`, `store_field_customer_candidates`, `store_reservation`, `store_waitlist_entry`, `store_operations_report` → `merchant/report_reads.py`, `extra_reads.py`, `reservation_reads.py`, `waitlist_reads.py` → `reservations`, `waitlist_entries`; `reservations.manage` 등 각 Tool 권한 | 상태·검색·상세·기간 카드 → 예약/웨이팅 관리. 이번 단계 현장 검색 실제 전체 건수와 3행 선택 카드를 추가. PASS 격리 DB, 브라우저 NOT VERIFIED. |
| M05 / 현재 웨이팅·호출 후보 | `store_current_waiting`, `store_active_waitlist` → `merchant/report_reads.py`, `waitlist_reads.py` → `waitlist_entries`, `seat_allocations`; `reservations.manage` | 개별 팀 카드·비활성 호출 버튼, 웨이팅 관리 버튼 한 번. PASS 자동화, 브라우저 NOT VERIFIED. 호출 WRITE는 NOT IMPLEMENTED. |
| M06·M08 / 실제 방문·체류·이력 | `store_current_visits`, `store_current_visitor_people`, `store_visits`, `store_visit`, `store_visit_comparison` → `merchant/report_reads.py`, `crm_reads.py`, `comparison_reads.py` → `visits`, `visit_customers`; `visits.read` 등 | 방문 카드 → 방문 관리/분석. PASS 자동화, 브라우저 NOT VERIFIED. 익명 방문은 가짜 고객으로 만들지 않음. |
| M09·M12 / CRM 검색·방문·예약·결제 고객 분석 | `store_customers`, `store_customer`, `store_customer_name_candidates`, `store_customer_visit_analysis`, `store_customer_booking_analysis`, `store_customer_payment_menu_analysis`, `store_customer_attributed_payments`, `store_repeat_visits` → `merchant/crm_reads.py`, `extra_reads.py`, `customer_analysis.py`, `report_reads.py` → `store_customers`, `visit_customers`, `payment_customer_attributions` 등; CRM/예약/POS 권한 | 후보·분석 카드 → 고객 CRM. PASS 자동화, 실제 이름·동명이인 클릭 및 상담 브라우저 NOT VERIFIED. 명시 귀속 없는 개인 메뉴/환불은 계산하지 않음. |
| M06·M13·M17 / 주문·결제·환불·인기 메뉴 | `store_order_detail`, `store_pos_report`, `store_recorded_payments`, `store_refunds`, `store_sales_summary`, `store_daily_report` → `merchant/extra_reads.py`, `report_reads.py`, 공통 `store_crm.py` → `pos_orders`, `pos_order_items`, `payments`, `pos_refunds`; `reports.read`/`pos.manage` | 금액·순액·주문·환불 카드 → 분석 리포트. PASS 자동화, 실제 값 카드 브라우저 NOT VERIFIED. 환불 후 기간 순액은 회계 확정 순매출이 아님. |
| M13·M14 / 운영·예약·웨이팅·방문 비교·노쇼 | `store_booking_comparison`, `store_operations_report`, `store_visit_comparison`, `store_no_show_report` → `merchant/report_reads.py`, `comparison_reads.py`, 공통 `store_crm.py` → 예약/웨이팅/방문; `reports.read` 등 | 비교·노쇼 카드 → 분석 리포트. PASS 자동화, 실제 값 브라우저 NOT VERIFIED. 노쇼 건수와 임시 노쇼율 분리. |
| M11 / 리뷰·공개 답변·불편 접수 | `store_reviews`, `store_review_report`, `store_complaints`, `store_complaint`, `store_complaint_summary` → `merchant/extra_reads.py`, 공통 `reviews.py`, `complaints.py` → `reviews`, `review_replies`, `complaints`; `reviews.read`/`complaints.read` | 카드 → 리뷰/불편 접수. PASS 자동화, 실제 값 브라우저 NOT VERIFIED. 답변 작성은 WRITE로 제외. |
| M07·M10 / 멤버십·쿠폰·이벤트 혜택 | 확정 운영 데이터·정책 없음 | NOT IMPLEMENTED. 가상 혜택 생성 금지; 팀 정책·물리 데이터 필요. |
| M13 / 실시간 예상 대기시간·메뉴별 환불 귀속 | 현재 대기 팀·과거 평균은 조회 가능, 실시간 예측 근거와 메뉴별 환불 귀속 없음 | PARTIAL. 예측 분·환불 반영 메뉴 수량 생성 금지. |
| M15 / 분석 내보내기 | 별도 일반 서비스 화면·정책 범위 | NOT APPLICABLE: READ 질문 카드 외 별도 액션이며 이번 단계 구현 대상 아님. |

## 이번 단계 수정과 미검증

- `store_field_customer_candidates`는 SQL window count로 제한된 20개 카드와 독립적인 실제 검색 전체 건수를 반환한다. 이름은 기존 권한 재검사 후 카드에만 붙이고 모델 Tool 결과에는 포함하지 않는다. 후보의 예약·웨이팅 참조값과 서버 선택 흐름은 유지한다.
- 고객 검색 카드의 이름·한글 상태, 이용 유형·인원, 현지 날짜·작은 선택 버튼을 3행으로 표시한다. 주요 카드의 동일한 표면·여백·보조 텍스트 계층을 유지하고 내부 동작 설명을 제거했다. 집계 기간, 금액 기준, 데이터 부족, 실행 제한은 계속 보인다.
- 빠졌던 `store_pos_menu`, `store_layout_overview`, `store_current_seats`, `store_today_operations`, `store_visit_summary`, `store_customer_overview`, `store_customer_attributed_payments` 카드의 허용 내부 화면 이동을 연결했다. 팀원 일반 화면은 변경하지 않았다.
- 로그아웃 시 로컬 세션 포인터만 제거한다. 재로그인·다른 브라우저/PC는 인증된 `GET /ai/sessions`에서 같은 계정·모드·매장 세션을 복원한다. 화면의 “대화 기록” 목록은 같은 범위의 서버 세션만 보여준다. 새 대화는 별도 서버 세션이며 이전 대화를 삭제하지 않는다. 30일 만료는 기존 `ai_sessions.expires_at`·정리 작업을 따른다. 서버 조회는 계정, 소속, 완료된 Tool의 **현재 권한**을 재검사한다. 최대 100개 목록 제한은 기존 API 계약이며 그보다 많은 이전 대화 선택 UI는 미구현이다.
- 브라우저 실측은 분리 브라우저 호스트 장애로 NOT VERIFIED. 기존 Chrome은 자동 승인 심사에서 접근이 거절되어 열람하지 않았다. 실제 고객 카드 클릭·네트워크 요청 횟수·모바일 레이아웃은 확인 필요하다.
