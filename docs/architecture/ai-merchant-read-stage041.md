# M16 매장 AI READ 공통 서비스 연결 (2026-12-09)

이 문서는 `jisoo`의 STAGE 04-1 구현 기준이다. [출처 목록](../sources/index.md)의 확정 코드·마이그레이션과 논리 기획 자료를 구분한다. 매장 M16의 기존 M04~M13 카드 흐름을 유지하며 AI WRITE는 계속 비활성이다. 확정되지 않은 지표는 [결정 목록](../decisions/open-questions.md)을 따른다.

| 유즈케이스·화면 | 질문→AI Tool→공통 API/서비스 | 물리 데이터·기준 | 검증 |
| --- | --- | --- | --- |
| M16·M08/M13 POS 보고 | `store_recorded_payments`, `store_refunds`, `store_daily_report` → `merchant/report_reads.py`, `extra_reads.py` → `store_crm.get_store_summary`, `get_daily_report` | `payments.paid_at`, `payment_adjustments.occurred_at`; 결제 총액·환불액·기간 순액을 통화별 표시. 환불 이벤트는 누적 환불액으로 부분/전액 구분. 결제 잔액과 기간 순액을 혼동하지 않음 | `tests/test_ai_merchant_stage04.py`의 부분→전액, 카드, 권한; 실제 모델 오늘·15일 Tool 인자 |
| M16·M04 노쇼 | `store_no_show_report` → `merchant/report_reads.py` → 기본 7/30일 `store_crm.get_no_show_report` | `reservations.scheduled_start`의 매장 현지 날짜, 현재 상태. 15일/지정 기간은 같은 상태·날짜 기준을 독립 조회. 유예 만료와 확정 노쇼 분리, 노쇼율은 별도 잠정 지표 | 같은 테스트의 상태별 집계·공통 서비스 위임; 실제 모델 이번 달 Tool 인자 |
| M16·M11 리뷰 | `store_review_report` → `merchant/extra_reads.py` → `reviews.store_reviews` | `reviews`와 공개 `review_replies`; 전체 기간 건수는 DB 집계, 카드용 목록은 공통 서비스 상한을 따름. 공개 답변 본문은 카드에만 표시하고 모델 입력에서 제거 | 같은 테스트의 게시 답변·본문 최소화·권한 |
| M16·M07 고객 분석 | `store_customer_name_candidates` → 명시적 선택 → `store_customer_visit_analysis`, `store_customer_booking_analysis`, `store_customer_payment_menu_analysis` → `merchant/customer_analysis.py` → `store_crm.get_customer` | `store_customers`, `visit_customers`, `reservations`, `waitlist_entries`, `payment_customer_attributions`, `payment_adjustments`, `item_customer_attributions`. 이름/연락처/메모는 후보 Tool 결과에서 제거. 방문·결제·주문은 각 명시 귀속만 사용 | 같은 테스트의 부분 이름·동명이인·타 매장·권한·명시 귀속; 실제 모델 후보와 선택 후 세 분석 Tool |

Tool 입력은 `tools.py` Pydantic 스키마에서 검증하며 매장 ID는 인증된 세션에서 받는다. `harness.py`는 READ/모드를 확인하고 각 서비스는 소속과 작업별 권한을 다시 확인한다. `selected_customer_ref`는 UI의 대상 힌트일 뿐 권한 근거가 아니다. Agent는 분석 도구의 `record_id`가 선택한 참조와 같을 때만 실행한다. 카드와 화면 이동은 `read_views.py`, `ai-chat-parts.tsx`, `ai-chat.tsx`의 허용 목록으로 투영한다. 임의 URL과 실제 환불 POST는 실행하지 않는다.

`agent.py`는 선택 고객과 명확한 방문·결제·예약 질문 또는 서버가 확인한 직전 환불·결제 비교 문맥에서 첫 READ Tool을 고정한다. 이후 모델 단계는 자동 선택으로 돌아간다. 실제 모델 점검에서 환불 뒤 “저번주랑 비교해조”가 방문 비교 Tool을 고르는 문제가 발견돼 이 제한을 추가했다. 사용자가 “15일 기준으로 다시”라고 질문한 실제 호출은 `store_recorded_payments(period_days=15)`였으며 DB 조회와 카드 기간 모두 `2026-11-25`~`2026-12-09`, `Asia/Seoul`이었다.
새 이름의 고객을 질문하면 화면에 남은 이전 고객 참조를 모델 문맥과 분석 Tool 실행에서 제거한다. 동일 고객의 짧은 후속 질문에는 선택 참조를 유지하고 서비스 권한을 다시 확인한다.

## 임시 기준 및 교체 지점

- `report_reads.py`의 15일/지정 기간 노쇼는 공통 7/30일 서비스와 동일한 현재 상태·예약 예정일·매장 시간대 규칙을 따른다. 공통 서비스가 임의 기간을 받게 되면 해당 함수 내부만 위임하도록 교체한다. 취소율·노쇼율의 분모와 평가 시점은 아직 확정되지 않았다.
- `customer_analysis.py`의 평균 방문 주기는 서로 다른 실제 귀속 방문 간격이 있을 때만 계산한다. 고객 예약·웨이팅은 `store_customer_id`가 명시된 기록만 포함한다. 결제액은 개인 귀속 결제에 연결된 환불만 차감한다. 한 주문의 항목도 `item_customer_attributions`가 있을 때만 개인 선호로 센다. 정식 CRM 분석 서비스가 생기면 이 세 함수 내부의 조회를 교체한다.
- 환불 후 결제 잔액과 기간 결제 총액−기간 환불액은 다른 수치다. 어느 것도 정산 확정 순매출로 표시하지 않는다. 메뉴별 환불 귀속이 없어 수량에 환불을 배분하지 않는다. 실시간 예상 대기시간과 쿠폰·멤버십·이벤트 혜택은 근거 데이터/서비스가 없어 반환하지 않는다.

## 개인정보와 확인 한계

고객 후보는 이름을 서버에서 공백 정규화·부분 일치해 최대 20개 참조와 최소 현황만 반환한다. 동명이인은 사용자가 카드에서 선택해야 한다. 모델용 Tool 결과에서 이름·전화번호·CRM 메모·리뷰 본문·공개 답변 본문을 제외한다. 다만 **사용자가 질문에 직접 입력한 이름은 현재 30일 보관 대화 원문 및 모델 요청에 남는다.** 기존 대화 보관 계약을 임의로 변경하지 않았으므로 이 항목의 별도 비식별 처리와 복원 정책은 협의가 필요하다. 고객 상세 화면의 행 단위 자동 선택은 기존 CRM 일반 화면 계약에 없어 CRM 목록 이동까지만 제공한다.

검증 명령은 기존 `.venv`의 Python과 격리 `*_test` DB, `npm.cmd run build`를 사용한다. 실제 실행 결과와 브라우저 시현 여부는 이번 작업 결과 보고에 기록한다.
