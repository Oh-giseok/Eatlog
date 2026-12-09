# M16 매장 AI READ 연결 — 2026-12-09

이 문서는 현재 `jisoo`의 STAGE 04 구현과 임시 지표의 교체 지점을 기록한다. Notion 논리 ERD와 와이어프레임은 기획 자료이며 물리 구현 완료의 근거로 사용하지 않는다. M16 대화는 매장 CRM의 머티리얼 화면에서 진행하고, 기존 M04~M13 운영 화면으로 이동한다. AI WRITE 실행은 계속 차단한다.

2026-12-09 `main` 0a102e4 반영 후 환불·순액, 노쇼 건수, 리뷰 공개 답변, 고객 알림의 공통 서비스가 추가됐고, 후속 `49b32d8`에서 일반 서비스 화면이 연결됐다. STAGE 04-1의 AI 연결과 바뀐 기준은 [공통 서비스 연결 계약](ai-merchant-read-stage041.md)을 우선한다. 아래 기존 기준과 테스트 수는 STAGE 04 당시 기록이다.

## 흐름과 파일

| 유즈케이스·화면 | 질문→API·도구→서비스 | 물리 데이터 | 검증 시나리오 |
| --- | --- | --- | --- |
| M16·M04/B02 예약 | `/ai/sessions/{id}/messages/stream` → `store_booking_status_list`, `store_operations_report`, `store_booking_comparison`, `store_booking_name_candidates` → `merchant/report_reads.py`, `extra_reads.py` | `reservations`, `reservation_events`, `store_customers` | 격리 DB의 상태별 전체 집계 23건과 표시 목록 20건 분리, 취소·노쇼 분모, 타 매장 거부, 동명이인 후보 |
| M16·M05/B03 웨이팅 | 같은 API → `store_current_waiting`, 기간·상태·이름 도구 → `report_reads.py` | `waitlist_entries`, `waitlist_events` | 실제 입장 표본의 등록→입장 및 마지막 재호출→입장, 빈 표본의 계산 불가, 활성 대기 팀 |
| M16·M06/B04·B09 방문 | 같은 API → `store_current_visits`, `store_operations_report`, 기존 `store_visit_comparison` | `visits`, `visit_customers` | 실제 입장만 집계, 매장 현지 시간별 건수·인원, 체류 목록 상한과 전체 합계 구분 |
| M16·M08·M13/B09·B14~B17 POS·보고 | 같은 API → `store_pos_report`, `store_order_detail`, `store_recorded_payments`, `store_daily_report` → `report_reads.py`, `extra_reads.py`, 기존 `store_crm.py` | `sales_orders`, `sales_order_items`, `payments`, `visits` | 취소 주문·항목 제외 수량, 통화별 기록 결제액, 동일 길이 직전 기간, 공유 일일 보고서 |
| M16·M07·M11/B07·B14 CRM·피드백 | 같은 API → `store_customer_name_candidates`, `store_repeat_visits`, `store_reviews`, `store_complaints`, `store_complaint` → `extra_reads.py`, 기존 `store_crm.py`, `reviews.py`, `complaints.py` | `store_customers`, `visit_customers`, `visits`, `reviews`, `complaints` | 매장 소속·권한, 이름/연락처/메모 비노출, 실제 귀속 방문만 재방문 집계 |

Tool 입력은 `tools.py`의 Pydantic 스키마로 제한하며 매장 ID는 로그인 세션에서 받는다. `harness.py`가 도구 타입·모드를 확인하고 각 서비스가 `authorize` 또는 기존 공유 API로 매장 소속과 작업별 권한을 재검사한다. `read_views.py`는 저장·화면 표시용 결과를 허용 필드로 투영한다. `ai-chat-client.ts`는 허용된 `screen_context`만 보내고 `ai-chat.tsx`는 내부 페이지 열기 명령만 소비한다. 모델이 제안한 URL이나 WRITE 명령은 실행하지 않는다.

## 임시 집계 기준과 교체 방법

`merchant/report_reads.py`가 임시 지표를 독립적으로 소유한다. 정식 매장 보고 서비스가 확정되면 이 파일의 조회 함수 뒤에서 공유 서비스로 위임하고 `tools.py`의 입력·출력 계약과 `read_views.py`의 카드 계약을 유지한다.

- 기간은 매장의 `stores.timezone`에서 시작일 00:00 이상, 종료일 다음 날 00:00 미만이다. 기본 7·15·30일과 최대 91일의 포함 날짜 범위를 받는다. 새 예약·웨이팅·방문 비교의 기본 기간은 오늘을 제외한 완료일이며, 사용자 지정 기간은 지정일을 포함한다. 직전 비교 기간은 같은 현지 날짜 수다. 기존 `store_visit_comparison`의 한국 시간 완료일 기준은 별도 기존 계약으로 유지한다.
- 예약 취소·노쇼율은 지정된 `scheduled_start` 기간의 **전체 예약 기록** 중 조회 시점의 `cancelled`·`no_show` 상태 비율이다. 분모 0이면 비율 `null`. 이력 기반 귀속·취소 주체 구분 정책은 미정이다.
- 웨이팅 평균은 지정 `service_date` 기간의 `admitted` 기록 중 유효한 `registered_at ≤ admitted_at`만 쓴다. 호출 후 평균은 입장 전 마지막 `waitlist_called`/`waitlist_recalled` 이벤트를 사용한다. 두 평균은 각각 표본 수를 반환하며 표본 0이면 `null`이다.
- 시간대별 방문은 실제 `visits.arrived_at`의 매장 현지 시각을 사용한 입장 건수·`party_size` 합계다. 좌석 점유율이나 주관적 혼잡 점수가 아니다. 현재 체류는 `status='arrived'`이며 `completed_at IS NULL`인 방문만 센다.
- 인기 메뉴는 기간의 `sales_order_items.quantity` 합계다. 취소된 주문·항목을 제외하고 메뉴명 스냅샷과 통화를 구분한다. 환불·반품 반영 판매량 또는 매출 순위가 아니다.
- 재방문은 기간 내 `visit_customers`로 명시 귀속된 서로 다른 실제 방문 ID가 2개 이상인 `store_customer_id` 수다. 익명 방문은 분모에서 제외한다. 현재 수치는 “기간 내 2회 이상”이며 생애 재방문율이 아니다.
- 기록 결제액은 공유 `store_crm.get_store_summary/get_daily_report`의 `paid` 결제와 통화 기준을 그대로 따른다. `payment_adjustments` 물리 테이블은 있으나 정식 환불/순매출 서비스·반영 정책이 없으므로 순매출은 계산하지 않는다. 실시간 예상 대기시간, 쿠폰·멤버십·이벤트 혜택도 만들지 않는다.

## 개인정보와 남은 경계

이름 검색은 서버에서 공백을 제거해 정확히 일치하는 후보만 조회한다. AI와 대화 기록에는 이름·전화번호·계정·CRM 메모를 반환하지 않는다. 복수 후보는 임의로 한 명을 선택하지 않으며 CRM 화면에서 직원이 확인해야 한다. 불편 접수 본문과 제목, 리뷰 본문 역시 AI 투영에서 제외했다. `store_customer_attributed_payments`는 기존 `crm.customers.read`와 `pos.manage`를 모두 요구하며 명시 귀속 결제만 표시한다.

검증: `apps/api/.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_ai*.py' -q`를 별도 `*_test` DB로 실행해 208건 통과. 전체 백엔드 테스트는 311건 중 3건 건너뜀, 나머지 통과했다. `npm.cmd run build` 통과. 이전 단계의 재웨이팅 순번 실패는 이번 실행에서 재현되지 않았으며 운영 로직은 수정하지 않았다. 합성 테스트 매장에서 실제 OpenAI 호출로 기간 비교·일일 보고·기록 결제액·현재 체류·리뷰·불편 접수 도구 및 9개 오타/후속 질문을 확인했다. 브라우저에서 신규 카드의 종단 시현은 검증 대기다.
