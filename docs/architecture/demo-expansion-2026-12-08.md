# 시연 확장 계약 — 2026-12-08

## 채택 순서

1. **환불·순매출 (M06·M09·M13):** 매장 가상 POS의 결제 1건에 전액 또는 부분 환불을 여러 번 기록할 수 있다. 각 환불에는 사유와 매장 범위 `source_key`가 필요하고 누적액은 원결제액을 넘지 않는다. 원결제·주문·방문·좌석 이력은 보존하며 환불만으로 완료 방문을 다시 열지 않는다. `payment_adjustments`를 재사용해 새 DB 테이블은 없다. 결제일 총액과 환불일 환불액을 따로 집계하고 순매출은 두 금액의 차이다. 기간이 다르면 그 기간의 순매출은 음수일 수 있다. 개인 귀속 결제의 잔액은 해당 결제 환불분만큼 줄이고 미귀속 결제는 특정 고객에게 귀속하지 않는다.
2. **노쇼 현황 (M14):** 매장 현지 날짜의 예약 예정일 기준으로 예약·유예 만료·직원 확정 노쇼·취소 건수를 7일 또는 30일 시연에 제공한다. 유예 만료를 확정 노쇼로 합치지 않고, 예약·노쇼를 실제 방문으로 세지 않는다. 노쇼율의 분모는 미결정이므로 이번 응답에 비율을 넣지 않는다. 기존 `reservations`·`reservation_events`를 사용하며 새 테이블은 없다.
3. **PC 웹 앱 내 알림 (A03·C06·C07):** 로그인한 회원의 고객 알림함에서 예약 생성·변경·취소·유예 만료·노쇼 확정과 웨이팅 호출·재호출·호출 만료·취소를 조회하고 읽음 처리한다. 전화 예약·익명 웨이팅에는 가짜 계정을 만들거나 알림을 만들지 않는다. 이벤트 저장 트랜잭션에서 `notifications`를 함께 생성해 중복 호출은 알림을 늘리지 않는다. PC 브라우저를 닫은 상태의 운영체제 알림·문자·외부 푸시는 이번 범위가 아니다.
4. **매장 멤버십·포인트·쿠폰 (C09~C10·M07·M10):** 2026-12-10 목요일 이후 가상 규칙과 시연 범위를 정한다. 가입·적립·사용·취소·환불 역처리 규칙이 확정되기 전에는 임의 적립·쿠폰 발급을 하지 않는다.

## API·데이터·화면 인계

| 흐름 | 백엔드 계약 | 화면 담당 |
| --- | --- | --- |
| POS 결제→환불 | `POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds`, 요청 `{source_key,amount,reason}`. `pos.manage` 권한과 매장·방문·주문·결제 일치 검사. POS 방문 상세의 각 결제에 `refunded_amount`·`refundable_amount` 제공 | 기석: 결제별 환불 버튼·금액/사유 입력, 잔액 초과 오류, 완료 후 POS 재조회 |
| 매출 | 기존 `GET /stores/{store_id}/crm/summary`의 통화별 결제액에 환불액·순액 추가. `GET /stores/{store_id}/crm/daily-report?days=7|30`에는 일별·전체 `refund_totals_by_currency`·`net_totals_by_currency` 추가. `reports.read` 검사 | 기석: 대시보드·분석 리포트에 결제액/환불액/순매출을 따로 표시 |
| 노쇼 | `GET /stores/{store_id}/crm/no-show-report?days=7|30`. 예약 예정일 기준 날짜별/전체 `reservation_count`·`grace_expired_count`·`no_show_count`·`cancelled_count`. `reports.read` 검사 | 기석: 분석 리포트에 건수 카드·일별 표. 노쇼율은 표시하지 않음 |
| 고객 알림함 | `GET /customer/me/notifications`는 `notifications`와 `unread_count`를 반환. `PATCH /customer/me/notifications/{id}/read`는 본인 소유만 읽음 처리. `0023_customer_notifications.sql` | 기석: 기존 알림함 화면의 준비 중 문구를 실제 목록·안 읽음 수·읽음 동작으로 교체. 새로고침 또는 짧은 주기 재조회 |

고객 메인은 기존 플랫 모바일 UI, CRM은 기존 머티리얼 대시보드 UI를 유지한다. 알림은 열린 PC 웹 화면에서 조회·갱신하는 기능이며 브라우저 권한 팝업이 필요하지 않다.

## 검증 상태

`tests.test_seat_lifecycle_flow` 11건에서 부분/전액 환불 한도·멱등성·타 매장 차단·순매출, 노쇼 건수, 본인 알림 읽기를 확인했다. 예약·웨이팅·리뷰 회귀 40건과 새 DB/기존 DB 스키마 적용도 통과했다. 기석 담당 화면 연결과 브라우저 연속 시현은 미구현이다.
