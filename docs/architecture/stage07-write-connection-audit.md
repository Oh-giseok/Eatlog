# 고객·매장 AI WRITE 연결 감사 · 2026-12-10

jisoo의 bb8c2f8 및 미커밋 코드 기준. 12월 7일 챗봇 명세 이후 승인된 STAGE 07 업무 범위를 적용했다. [챗봇 명세](../team/ai-chatbot-specification-2026-12-07.md), [기능 추적표](../requirements/traceability.md), [엔터티·라우터·권한·서비스 인벤토리](stage07-write-inventory.md), [연결 등급](stage07-write-readiness.md), [고객 시험 기록](stage07-customer-confirmations.md), [매장 시험 기록](stage07-merchant-progress.md)를 대조했다.

| 구분 | 대상 업무 | DB까지 연결 | 전체 완료 | 미완료 | 완료율 | 연결률 |
|---|---:|---:|---:|---:|---:|---:|
| 고객 | 10 | 9 | 1 | 9 | 10.0% | 90.0% |
| 매장 | 37 | 33 | 0 | 37 | 0.0% | 89.2% |

대상은 조건부 연결 가능 업무다. 호출과 재호출은 같은 API이므로 매장 업무 API 기준으로는 36개 중 32개가 연결됐다. 공개 문의 답변과 내부 메모는 같은 업무의 공개 범위로 구분했다. 직접 실행 제외 및 독립 API 미확인 후보는 분모 밖에 표시한다.

전체 완료는 실모델의 도구 선택, 격리 DB 변경, 실제 앱 승인·결과, 실패·철회·재전송 근거를 모두 확보한 경우다. 공통은 공유 경로를 시험했지만 개별 업무의 동일 시나리오는 미확인이라는 뜻이다. 철회는 최종 실행 전의 승인 요청 철회다.

Function Calling과 Harness는 인증된 세션에서 prepare_write_preview로 실행 조건을 준비한다. 실행은 서버의 /ai/sessions/{session_id}/confirmations/{turn_id}에서 계정·매장·권한·현재 업무 상태를 다시 검증한 뒤 이루어진다. 5분 승인, 세션 및 승인 잠금, 기존 업무 트랜잭션, 완료 메시지 저장 및 재전송 결과 복원이 공통이다. 프론트의 WritePreviewView와 ai-chat-client가 확인·철회를 전달한다. 매장 메인·플로팅은 같은 경로를 사용한다.

## 고객용

| 기능 | 백엔드 함수 | 업무 API | Function Calling 준비 동작 | 프론트·승인 | 격리 DB 반영 | 서버 완료 문구 | 정상 / 실패 / 철회 / 중복 검증 | 실모델 / 실제 앱 화면 | 최종 상태 |
|---|---|---|---|---|---|---|---|---|---|
| 예약 생성 | get_create_reservation | POST /customer/me/reservations | create_reservation | 고객 카드·본인 승인 | 확인 | 예약이 확정되었습니다! | 확인 / 롤백·만료 / 확인 / 동시 승인·재시작 | 확인 / 확인 | 전체 구현 및 검증 완료 |
| 예약 변경 | get_change_reservation | PATCH /customer/me/reservations/{reservation_id} | change_reservation | 고객 카드·본인 승인 | 확인 | 예약이 변경되었습니다. | 확인 / 공통 / 공통 / 공통 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 신청 | get_submit_waitlist | POST /customer/me/waitlist | submit_waitlist | 고객 카드·본인 승인 | 확인 | 웨이팅 신청이 완료되었습니다. | 확인 / 공통 / 확인 / 철회 재전송 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 예약 취소 | get_cancel_reservation | POST /customer/me/reservations/{reservation_id}/cancel | cancel_reservation | 고객 카드·본인 승인 | 확인 | 예약이 취소되었습니다. | 확인 / 공통 / 공통 / 공통 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 취소 | get_cancel_waitlist | POST /customer/me/waitlist/{entry_id}/cancel | cancel_waitlist | 고객 카드·본인 승인 | 확인 | 웨이팅이 취소되었습니다. | 확인 / 공통 / 공통 / 공통 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 매장 문의 등록 | clean | POST /customer/me/complaints | submit_inquiry | 고객 카드·본인 승인 | 확인 | 문의가 접수되었습니다. | 확인 / 롤백 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 리뷰 최초 작성 · 증빙 승인 미연결 | clean_body | POST /customer/me/visits/{visit_id}/review | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 일부 연결 |
| 리뷰 수정 | clean_body | PUT /customer/me/reviews/{review_id} | edit_review | 고객 카드·본인 승인 | 확인 | 리뷰가 수정되었습니다. | 확인 / 공통 / 공통 / 공통 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 리뷰 삭제 | revision | DELETE /customer/me/reviews/{review_id} | delete_review | 고객 카드·본인 승인 | 확인 | 리뷰가 삭제되었습니다. | 확인 / 공통 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 리뷰 이미지 업로드 | owns_visit | POST /customer/me/visits/{visit_id}/review-images | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 알림 읽음 처리 | mark_notification_read | PATCH /customer/me/notifications/{notification_id}/read | read_notification | 고객 카드·본인 승인 | 확인 | 알림을 읽음 처리했습니다. | 확인 / 공통 / 공통 / 공통 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |

## 매장용

| 기능 | 백엔드 함수 | 업무 API | Function Calling 준비 동작 | 프론트·승인 | 격리 DB 반영 | 서버 완료 문구 | 정상 / 실패 / 철회 / 중복 검증 | 실모델 / 실제 앱 화면 | 최종 상태 |
|---|---|---|---|---|---|---|---|---|---|
| 문의 답변·내부 메모 | clean | POST /stores/{store_id}/complaints/{complaint_id}/messages | add_store_message | 메인·플로팅 카드·직원 승인 | 확인 | 문의 메시지가 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 문의 처리 완료 | authorize | POST /stores/{store_id}/complaints/{complaint_id}/resolve | resolve_complaint | 메인·플로팅 카드·직원 승인 | 확인 | 문의를 처리 완료했습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 리뷰 답변 등록 | reply_body | POST /stores/{store_id}/reviews/{review_id}/reply | create_reply | 메인·플로팅 카드·직원 승인 | 확인 | 리뷰 답변이 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 리뷰 답변 수정 | reply_body | PUT /stores/{store_id}/reviews/{review_id}/reply | edit_reply | 메인·플로팅 카드·직원 승인 | 확인 | 리뷰 답변이 수정되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 리뷰 답변 삭제 | authorize | DELETE /stores/{store_id}/reviews/{review_id}/reply | delete_reply | 메인·플로팅 카드·직원 승인 | 확인 | 리뷰 답변이 삭제되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 전화 예약 등록 · 신청자 확인 미연결 | transaction | POST /stores/{store_id}/reservations | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 일부 연결 |
| 예약 유예 만료 | transaction | POST /stores/{store_id}/reservations/{reservation_id}/grace-expire | expire_reservation_grace | 메인·플로팅 카드·직원 승인 | 확인 | 예약 도착 유예가 만료 처리되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 예약 입장 | transaction | POST /stores/{store_id}/reservations/{reservation_id}/admit | admit_reservation | 메인·플로팅 카드·직원 승인 | 확인 | 예약 고객 입장이 완료되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 예약 취소 | transaction | POST /stores/{store_id}/reservations/{reservation_id}/cancel | staff_cancel_reservation | 메인·플로팅 카드·직원 승인 | 확인 | 예약이 취소되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 예약 노쇼 확정 | transaction | POST /stores/{store_id}/reservations/{reservation_id}/no-show | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 현장 웨이팅 등록 | transaction | POST /stores/{store_id}/waitlist | create_walk_in_waitlist | 메인·플로팅 카드·직원 승인 | 확인 | 현장 웨이팅이 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 정보 변경 | transaction | PATCH /stores/{store_id}/waitlist/{entry_id} | edit_waitlist_entry | 메인·플로팅 카드·직원 승인 | 확인 | 웨이팅 정보가 변경되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 취소 | transaction | POST /stores/{store_id}/waitlist/{entry_id}/cancel | staff_cancel_waitlist | 메인·플로팅 카드·직원 승인 | 확인 | 웨이팅이 취소되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 호출 | transaction | POST /stores/{store_id}/waitlist/{entry_id}/call | call_waitlist | 메인·플로팅 카드·직원 승인 | 확인 | 웨이팅 고객을 호출했습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 재호출 | transaction | POST /stores/{store_id}/waitlist/{entry_id}/call | recall_waitlist | 메인·플로팅 카드·직원 승인 | 확인 | 웨이팅 고객을 재호출했습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 호출 유예 만료 | transaction | POST /stores/{store_id}/waitlist/{entry_id}/call-expire | expire_waitlist_call | 메인·플로팅 카드·직원 승인 | 확인 | 호출 유예가 만료 처리되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 웨이팅 입장 | transaction | POST /stores/{store_id}/waitlist/{entry_id}/admit | admit_waitlist | 메인·플로팅 카드·직원 승인 | 확인 | 웨이팅 고객 입장이 완료되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 현장 고객 입장 | operation | POST /stores/{store_id}/visits/walk-in | seat_walk_in | 메인·플로팅 카드·직원 승인 | 확인 | 현장 고객 입장이 완료되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 방문 완료 | operation | POST /stores/{store_id}/visits/{visit_id}/depart | depart_visit | 메인·플로팅 카드·직원 승인 | 확인 | 방문 완료 처리가 완료되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 주문 등록 | operation | POST /stores/{store_id}/visits/{visit_id}/orders | create_order | 메인·플로팅 카드·직원 승인 | 확인 | 주문이 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 주문 변경 | operation | PATCH /stores/{store_id}/visits/{visit_id}/orders/{order_id} | update_order | 메인·플로팅 카드·직원 승인 | 확인 | 주문이 변경되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 주문 추가 | operation | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/items | append_order_items | 메인·플로팅 카드·직원 승인 | 확인 | 추가 주문이 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 주문 취소 | operation | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/cancel | cancel_order | 메인·플로팅 카드·직원 승인 | 확인 | 주문이 취소되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 결제 | operation | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 환불 | operation | POST /stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 회원 등록 | normalized_phone | POST /stores/{store_id}/memberships | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 회원 정정 | normalized_phone | PATCH /stores/{store_id}/memberships/{member_id} | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 매장 등록 | register_store | POST /stores | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 매장 기본 정보 변경 | authorize | PATCH /stores/{store_id}/settings | update_settings | 메인·플로팅 카드·직원 승인 | 확인 | 매장 기본 정보가 변경되었습니다. | 확인 / 기존 값 변경 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 주간 영업시간 변경 | authorize | PUT /stores/{store_id}/settings/hours | replace_weekly_hours | 메인·플로팅 카드·직원 승인 | 확인 | 주간 영업시간이 변경되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 예외 영업일 설정 | authorize | PUT /stores/{store_id}/settings/hours/exceptions/{service_date} | put_exception | 메인·플로팅 카드·직원 승인 | 확인 | 예외 영업일이 저장되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 예외 영업일 삭제 | authorize | DELETE /stores/{store_id}/settings/hours/exceptions/{service_date} | delete_exception | 메인·플로팅 카드·직원 승인 | 확인 | 예외 영업일이 삭제되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 테이블 등록 | lock_store | POST /stores/{store_id}/settings/tables | create_table | 메인·플로팅 카드·직원 승인 | 확인 | 테이블이 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 테이블 변경 | lock_store | PATCH /stores/{store_id}/settings/tables/{table_id} | update_table | 메인·플로팅 카드·직원 승인 | 확인 | 테이블 정보가 변경되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 배치 초안 생성 | lock_store | POST /stores/{store_id}/settings/floor-plans/drafts | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 일부 연결 |
| 배치도 크기 변경 | lock_store | PATCH /stores/{store_id}/settings/floor-plans/{plan_id} | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 일부 연결 |
| 배치 교체 | lock_store | PUT /stores/{store_id}/settings/floor-plans/{plan_id}/placements | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 일부 연결 |
| 배치도 발행 | lock_store | POST /stores/{store_id}/settings/floor-plans/{plan_id}/publish | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 메뉴 등록 | authorize | POST /stores/{store_id}/settings/menu | create_menu_item | 메인·플로팅 카드·직원 승인 | 확인 | 메뉴가 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 메뉴 수정 | authorize | PATCH /stores/{store_id}/settings/menu/{menu_item_id} | update_menu_item | 메인·플로팅 카드·직원 승인 | 확인 | 메뉴 정보가 수정되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 메뉴 삭제 | authorize | DELETE /stores/{store_id}/settings/menu/{menu_item_id} | delete_menu_item | 메인·플로팅 카드·직원 승인 | 확인 | 메뉴가 삭제되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 운영 정책 변경 | authorize | POST /stores/{store_id}/settings/policies | publish_policy | 메인·플로팅 카드·직원 승인 | 확인 | 운영 정책이 변경되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 매장 공개 | authorize | POST /stores/{store_id}/settings/publication | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 메뉴 이미지 업로드 | upload_menu_image | POST /stores/{store_id}/settings/menu-images | 없음 | AI 승인 없음 | AI 경로 없음 | — | — / — / — / — | — / — | 기존 요구사항상 구현 제외 |
| 고객 메모 등록 | clean_body | POST /stores/{store_id}/crm/customers/{customer_id}/notes | create_note | 메인·플로팅 카드·직원 승인 | 확인 | 고객 메모가 등록되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |
| 고객 메모 수정 | clean_body | PATCH /stores/{store_id}/crm/customers/{customer_id}/notes/{note_id} | update_note | 메인·플로팅 카드·직원 승인 | 확인 | 고객 메모가 수정되었습니다. | 확인 / 매장 격리 / 공통 / 확인 | 개별 미확인 / 개별 미확인 | 구현 완료, 검증 필요 |

## 독립 업무 API 미확인 후보

각 행은 독립 백엔드 API·Function Calling·프론트 승인·DB 반영·결과 문구·정상/실패/철회/중복 실행 근거가 없는 후보이다. 다른 업무의 부수효과는 집계하지 않았다.

| 구분 | 기능 | 최종 상태 |
|---|---|---|
| 고객 | 웨이팅 정보 변경 | 미구현 |
| 고객 | 문의 추가 메시지 | 미구현 |
| 고객 | 관심 매장 등록 | 미구현 |
| 고객 | 관심 매장 해제 | 미구현 |
| 고객 | 고객 프로필 변경 | 미구현 |
| 고객 | 고객 직접 쿠폰 사용 | 미구현 |
| 고객 | 고객 직접 멤버십 가입 | 미구현 |
| 매장 | 기존 예약 일시·인원·좌석 변경 | 미구현 |
| 매장 | 웨이팅 노쇼 확정 | 미구현 |
| 매장 | 착석 이후 자리 이동 | 미구현 |
| 매장 | 직접 점유 상태 변경 | 미구현 |
| 매장 | 일반 CRM 고객 단독 등록 | 미구현 |
| 매장 | 일반 CRM 고객 프로필 수정 | 미구현 |
| 매장 | CRM 메모 삭제 | 미구현 |
| 매장 | 포인트 수동 정정 | 미구현 |
| 매장 | 임의 쿠폰 발급 | 미구현 |
| 매장 | 임의 금액 할인 | 미구현 |

## 검증 범위

- 이번 오프라인 AI 회귀 시험 288건 통과. Responses MockTransport 요청 119건. 이 감사의 실제 OpenAI·Tavily 호출은 각각 0건이다. 기존 격리 DB 및 실모델 검증 기록을 재사용했다. 갤러리와 합성 HTTP 브라우저 검증은 실제 로그인 앱의 기능별 승인 시험에 산입하지 않았다.
- 매장 설정의 이름·주소·시간대와 메뉴 이름·설명·가격·판매 상태는 기존 DTO 범위에서 처리한다. 소개·전화·대표 업종·메뉴 분류는 해당 설정 저장 DTO에 없다. 이미지 연결 메뉴 삭제와 배치의 시각 편집은 기존 화면에서 처리한다.
- 매장 정보·영업시간은 실제 저장 결과에 구체적인 완료 요약이 있으면 표의 기본 문구보다 우선 표시한다. 정상 실행을 확인한 뒤 답변을 저장한다. 매장 격리 거부 시험은 업무 자체 실패·롤백의 개별 시험을 대체하지 않는다.
- 남은 검수는 기능별 실제 화면의 대상 선택·철회·승인·복원, 표에서 공통으로 표시한 개별 오류와 중복 실행, 매장 설정 화면의 변경 전후 값 대조다.
