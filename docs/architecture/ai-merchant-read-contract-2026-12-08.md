# 매장 AI READ 카드와 검증 범위 (2026-12-08)

| 유즈케이스·화면 | 화면 흐름 | API·모듈 | 엔터티·권한 | 검증 |
| --- | --- | --- | --- | --- |
| 매장 AI 운영 현황, M02~M18 | 질문 → 서버 도구 실행 → 당일 수치 카드 | AI 세션 메시지/스트림, `store_today_operations` | `reservations`, `waitlist_entries`, `visits`; `reservations.manage` 및 `visits.read` | `test_ai_merchant_read_views`: 매장 범위·권한·인원 집계 |
| 매장 AI 기간 비교, M15 | 질문 → 기간별 READ → 실제 수치 막대그래프 | AI 세션 메시지/스트림, `store_visit_comparison` | `visits`; `reports.read`, 한국 시간의 완료된 7/15/30일과 직전 동일 기간 | `test_ai_merchant_read_views`: 기간 경계·인원/건수 분리·분모 0 |
| 매장 AI 예약·웨이팅·방문·CRM, M02~M18 | 기존 도구 실행 → 제한된 목록 카드 | 기존 `store_reservations`, `store_waitlist`, `store_visits`, `store_customers` 등 → `read_views.project` | 기존 도구의 직원 소속·역할 검사; 허용 필드만 표시 | `test_ai_merchant_read_views`: 개인정보 필드 제거·실패 결과 차단 |

구조화 결과는 완료된 도구 실행에서만 생성하여 서버 소유 `ai_turns.response_json`에 저장하고, 기존 세션 권한 검사를 거쳐 `ai_messages`와 함께 복원한다. 카드 및 그래프는 모델 문장에서 수치를 추출하지 않는다. 오늘 예약 기록에는 취소 상태도 포함될 수 있고, 방문은 실제 입장 기록이다. 목록은 최대 20건의 제한된 조회이며 전체 합계로 쓰지 않는다. WRITE 도구와 실행 차단 상태는 유지한다.

현재 미구현: 신청자 이름(기존 AI 권한 투영에서 제공하지 않음), 평균 대기시간, 웨이팅 호출 유예시간 카드, 전체 기간 예약·웨이팅 집계와 요일·시간대 분석, 매출·순매출·인기 메뉴 분석, AI WRITE 승인·실행. 실제 브라우저 시각 검수와 개발 DB 실값 대조는 사용자 검수 대기다.
