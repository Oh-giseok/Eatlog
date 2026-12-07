# 3단계 예약·좌석 설정 연동 계약

2026-12-07. 범위: C05~C06, M02~M04. 화면 흐름은 고객 CM08~CM10·매장 B02/B20/B26/B27/B33(1번 와이어프레임), 배치는 2번 참고안을 따른다. [대조표](../requirements/wireframe-reconciliation.md)의 예약 접수/확정 표현은 별도 정책이므로 API의 현재 `confirmed` 값을 그대로 표시한다.

## 저장 기준

- 점주가 설정한 `operating_hours`·`operating_exceptions`의 매장 현지 날짜, 현재 효력 `operating_policies`의 예약 사용 여부·간격·체류시간·도착 유예, 발행된 `floor_plan_versions`/`floor_plan_placements`와 활성 `seating_resources`를 예약 조회·신청에 함께 적용한다.
- `GET /customer/stores/{store_id}/reservation-slots?service_date=YYYY-MM-DD&party_size=N`은 공개·활성 매장의 해당 **영업 시작 날짜**에 가능한 시작 시각과 종료 시각, 각 시각의 예약 가능한 테이블 수를 반환한다. 영업 종료를 넘거나 브레이크타임과 겹치는 시각, 지난 시각은 제외한다. 좌석 수 0개인 시각도 반환해 화면에서 예약 불가로 표시할 수 있다. 비공개 매장은 404, 예약 비활성/필수 정책 부재는 409다.
- `GET /customer/stores/{store_id}/reservation-floor-plan`은 선택한 미래 시각·인원의 발행 배치도와 각 테이블의 실제 가용성을 반환한다. 조회 결과는 참고값이며 신청 시 다시 검사한다.
- CRM `GET /stores/{store_id}/reservations/tables`는 현재 발행 배치도에 놓인 활성 테이블만 반환한다. 초안에만 있는 테이블이나 미배치 테이블은 전화 예약 선택지에 넣지 않는다. 실제 전화 예약 저장 시에는 지정 시각의 배치도·정원·점유를 다시 검사한다.
- 고객 신청 `POST /customer/me/reservations`과 CRM 전화 예약은 매장 단위 트랜잭션 잠금 아래 시간·정책·배치도·정원·자리 차단을 다시 검사한다. 고객 신청 및 변경은 지난 시각을 거부한다. 전화 예약도 기존처럼 지난 시각을 거부한다. 예약 신청은 `reservations`·`seat_allocations`·`reservation_events`를 원자적으로 저장하고, 직원 입장 확인 전 `visits`는 만들지 않는다.
- 기존 예약의 정책 ID와 이력은 보존한다. 새 정책 발행, 시간/테이블 점유 변경 후에는 조회했던 시간·좌석도 저장 시 409가 될 수 있다. 화면은 이때 다시 조회하도록 안내해야 한다.

## DB 대조

`operating_hours`, `operating_exceptions`, `operating_policies`, `floor_plan_versions`, `floor_plan_placements`, `seating_resources`, `seating_blocks`, `reservations`, `seat_allocations`, `reservation_events`와 기존 매장 잠금·자리 중복 트리거로 이번 범위를 저장한다. 새 필드·제약이나 마이그레이션은 필요하지 않다. 예약 단위·승인 방식 등 [미결정 정책](../decisions/open-questions.md)은 이번 변경에서 확정하지 않는다.

## 검증

[V40](../requirements/verification-scenarios.md): 예약 간격·체류시간·브레이크타임·날짜 휴무·정원·기존 배정·비공개·예약 OFF와 지난 시각 거부를 전용 테스트 DB의 API/DB로 확인한다. 고객·CRM 브라우저 연결과 시각 선택 UI는 후속 화면 작업이다.
