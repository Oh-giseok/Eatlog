# STAGE 04-2 매장 AI 고객 조회와 진행 UI (2026-12-09)

`jisoo`의 M16 매장 AI READ 보완이다. [출처 목록](../sources/index.md)의 실제 API·Migration을 기준으로 하고, [유즈케이스 추적표](../requirements/traceability.md)와 [와이어프레임 대조표](../requirements/wireframe-reconciliation.md)의 M04 예약, M05 웨이팅, M06 방문, M07 CRM 흐름을 사용한다. 와이어프레임은 승인된 개인정보·호출 정책으로 간주하지 않는다.

| 화면·질문 | AI Tool → API·서비스 | 데이터·권한·검증 |
| --- | --- | --- |
| M05 현재 웨이팅 고객·다음 순번 | `store_active_waitlist` → `merchant/waitlist_reads.py:active_waitlist` → 공통 `store_reservation_writes.transaction` | `waitlist_entries`, `accounts`, `seat_allocations`; `reservations.manage`. 전체 팀 수와 최대 20개 카드를 분리. 다음 순번은 호출 **후보**일 뿐 호출 조건 검증이 아니다. `test_ai_merchant_stage04.py`에서 권한·호칭·모델 최소화·실행 차단 검사. |
| M04 오늘 예약·미입장·취소·노쇼 고객 | `store_today_reservation_people` → `merchant/reservation_reads.py:today_reservation_people` → 공통 매장 거래·현지 시간 창 | `reservations`, `visits`, `accounts`; `reservations.manage`. 미입장은 오늘 확정 예약 중 방문 기록이 없는 건. 전체 건수는 DB 집계, 카드 최대 20건. 같은 테스트에서 현지 날짜·권한·모델 최소화 검사. |
| M04/M05 현장 이름 검색 | `store_field_customer_candidates` → `merchant/extra_reads.py:field_customer_candidates` | 예약의 `contact_name_snapshot`과 웨이팅 `contact_snapshot` 및 명시 연결된 CRM 이름을 서버에서 검색. `reservations.manage`. 예약·웨이팅 **기록별** 후보이며 이름만으로 고객 신원을 통합하지 않는다. `customer_card_labels`가 카드 생성 시 매장·권한을 다시 확인한다. |
| M07 CRM 이름 검색 | 기존 `store_customer_name_candidates` + 카드 전용 `customer_card_labels` | `store_customers`; `crm.customers.read`. 원시 Tool 결과는 익명 참조만 포함하고, 허용 카드에만 이름을 표시한다. 동명이인 명시 선택을 유지한다. |
| M06 현재 체류 고객 | `store_current_visitor_people` → `merchant/report_reads.py:current_visitor_people` | `visits`, `visit_customers`, `store_customers`, 예약·웨이팅 원본. `visits.read`, `crm.customers.read`, `reservations.manage` 모두 필요. 명시 연결 이름 또는 예약·웨이팅 호칭만 표시하며 개인 이용 귀속으로 추론하지 않는다. |

Tool 결과의 `customer_label`, `customer_labels`, `display_labels`는 `privacy.py:ModelBoundary`에서 외부 모델 전달 전에 제거한다. 다만 사용자가 채팅 입력에 직접 적은 이름은 기존 세션 메시지와 외부 모델 요청에 남을 수 있다. 이를 완전히 차단하려면 고객 검색을 모델 호출 전 별도 UI·서버 단계로 분리하는 정책 변경이 필요하다. 현재 코드는 연락처·메모·계정 정보를 새 카드에 포함하지 않는다.

`ai-chat-parts.tsx`는 매장 화면의 기존 한글 웨이팅 상태 문구를 카드에 사용한다. 고객별 **호출하기**는 READ 단계에서 비활성이고, `ai-chat.tsx`는 같은 목적지 화면 이동을 한 번만 표시한다. 실제 호출에는 대상·테이블·정책·순번·권한 재검증, 사용자 승인, 멱등 실행, 목록 갱신이 필요하다. 새 승인 테이블이나 WRITE 실행은 이번 단계에 포함하지 않는다.

진행 문구 중복은 임시 요청 단계와 서버 `model_response` 단계가 같은 문구로 함께 렌더링되고, Function Calling 반복 시 완료된 `model_response`가 남은 상태에서 새 단계를 추가하는 처리 때문이었다. `ai-chat.tsx`에서 요청 단계를 서버 첫 이벤트로 교체하고 같은 Tool의 진행 단계를 갱신한다. 컴포넌트의 `busyRef`와 서버 요청 키 멱등성은 별도 중복 POST 방어다. 실제 브라우저 관찰은 별도 검증이 필요하다.
