# 4~6단계 백엔드 인계 계약 (2026-12-07)

프론트엔드 대조와 브라우저 검증은 이 작업 범위에서 별도로 진행한다. 1번 와이어프레임의 고객 방문 기록·리뷰·불편 접수와 매장 CRM 웨이팅·방문·불편 처리 화면에 대응한다. 디자인 배치는 2번 참고안이다.

| 단계·유즈케이스 | 백엔드 계약 | 저장 모델·검증 |
| --- | --- | --- |
| 4 C07·M05 | 기존 고객/매장 웨이팅 신청·호출·만료·재호출·입장 API를 사용한다. `scripts/seed_waitlist_demo.py STORE_UUID KEY`는 `EATLOG_TEST_DATABASE_URL`의 이름이 `_test`로 끝나는 DB에만 익명 가상 대기 3건을 만든다. 같은 KEY 재실행은 중복 생성하지 않는다. | `waitlist_entries`, `waitlist_events`, `seat_allocations`, `visits`; 호출만으로 방문을 만들지 않는다. |
| 5 C08·M06·M08~M09 | 기존 방문/주문/분할 결제 API와 `GET /stores/{store_id}/crm/summary?start=...&end=...`를 사용한다. 집계는 실제 방문 시각과 실제 결제 시각을 구분한다. 개인 귀속 금액과 미귀속 금액을 분리한다. | `visits`, `visit_customers`, `sales_orders`, `payments`, `payment_customer_attributions`; `reports.read` 권한 필요. 환불 합계는 계약 미정이므로 포함하지 않는다. |
| 6 C12·M11 | 고객 `POST/GET /customer/me/complaints`, `GET /customer/me/complaints/{id}`; 매장 `GET /stores/{id}/complaints`, `GET/POST /stores/{id}/complaints/{id}/messages`, `POST /stores/{id}/complaints/{id}/resolve`. 고객은 공개 답변만 읽고 내부 메모는 매장 `complaints.read`/`complaints.manage` 권한으로 제한한다. | `0016_complaints.sql`·`0018_complaint_reservations.sql`: 불편 건, 메시지, 상태 이벤트. 방문은 확인된 본인 방문만, 예약은 자기 계정으로 만든 앱 예약만 연결한다. 요청 키 재시도를 중복 처리하지 않는다. |
| 6 CX02 | `POST /customer/me/visits/{visit_id}/review-images`로 영수증 및 현장 사진 업로드 후 `POST /customer/me/visits/{visit_id}/review`; `GET /customer/me/reviews`, `PUT/DELETE /customer/me/reviews/{id}`, `GET /customer/stores/{store_id}/reviews`, `GET /stores/{store_id}/reviews`. 이미지 조회는 `GET /review-images/{asset_id}/{thumb|full}`. | `0017_visit_reviews.sql`: 방문당 리뷰 1건을 영구 유일 제약으로 보장한다. 별점 1~5·글·영수증 1장·음식/매장 사진 1장 이상 필수. 사진 바이너리는 `var/media/review` 또는 `EATLOG_MEDIA_ROOT`에 저장하고 DB에는 메타데이터만 둔다. 영수증은 공개하지 않는다. 삭제는 소프트 삭제이며 같은 방문 재작성은 거부한다. 수정·삭제 이력은 `review_revisions`에 보존한다. |

공개 리뷰 목록은 계정·방문 ID·영수증을 반환하지 않는다. 리뷰 작성 권한은 `visit_customers.account_id_at_confirmation`으로 확인한다. 매장 리뷰 목록은 활성 소속과 `reviews.read` 권한이 필요하다. 불편 접수와 리뷰는 별도 기록이다. 신고, 불편 접수 첨부파일, 환불 정책은 아직 결정되지 않았으므로 해당 API는 구현 완료로 표시하지 않는다.

검증: 전용 `_test` DB에 0016~0018을 적용하고 `tests/test_feedback.py`에서 불편 접수의 본인 방문/예약·매장 경계, 메시지 가시성, 중복 요청, CRM 실방문·결제 합계, 리뷰 이미지 권한·작성·수정·삭제·재작성 거부를 확인한다. `tests/integration_schema.py`는 새 DB에서 0001~0018 전체 적용을 확인한다.


### 2026-12-08 CX02 매장 공개 답변

- 방문 리뷰 1건당 공개 답변은 1개다. `0017`의 `review_replies.review_id` 유일 제약을 유지하고, `0021`에서 `store_id` 복합 외래 키·공개/삭제 상태와 `review_reply_revisions` 변경 이력을 추가했다. `0022`는 삭제 답변을 같은 행에서 재공개할 때 `restored` 이력을 허용한다.
- 매장 CRM `리뷰` 화면에서 `GET /stores/{store_id}/reviews`로 조회하고, `POST/PUT/DELETE /stores/{store_id}/reviews/{review_id}/reply`로 작성·수정·삭제한다. 쓰기마다 활성 매장 소속과 `reviews.manage` 권한, 리뷰의 매장 일치와 공개 상태를 재검사한다. 요청 키 재시도는 중복 이력을 만들지 않는다.
- 고객 매장 상세의 리뷰 목록은 `GET /customer/stores/{store_id}/reviews`를 사용한다. 공개 상태의 매장 답변만 포함하고, 삭제 답변·작성자 계정 ID·영수증은 노출하지 않는다. 매장이 답변을 삭제하면 고객 화면에서 비노출되며, 같은 리뷰에 다시 답하려면 기존 답변 행을 재공개한다.
- [V53](../requirements/verification-scenarios.md)에서 타 매장·고객 작성 거부, 작성/수정/삭제/재공개, 중복 요청, 공개 조회 경계를 `_test` DB에서 검증한다. 브라우저 연속 시현은 별도 검증이다.
