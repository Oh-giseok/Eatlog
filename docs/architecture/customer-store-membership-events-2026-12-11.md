# 고객 앱의 매장 멤버십 이벤트 연결 계약 (2026-12-11)

## 결정

- 매장 이벤트는 기본적으로 고객 앱에 비공개다. 매장이 활성 이벤트에서 `앱에 공개`를 명시적으로 선택해야 한다.
- 고객 화면의 매장 이벤트는 로그인한 EatLog 앱 계정과 **같은 매장**의 활성 멤버십이 `store_customers.current_account_id`를 통해 명시적으로 연결된 경우에만 보인다. 휴대전화번호나 이름만 일치하는 회원은 자동 연결하지 않는다.
- 공개 이벤트와 발급 쿠폰은 다르다. 공개만으로 쿠폰을 자동 발급하지 않는다. 고객은 본인 멤버십에 실제 발급된 쿠폰만 볼 수 있다.
- 매장 공개가 해제되거나, 이벤트가 취소·만료되거나, 멤버십 연결이 해제되면 이벤트 조회에서 즉시 제외한다. 이미 발급된 쿠폰의 상태는 별도 쿠폰 규칙을 따른다.

## 연결

| 단계 | 화면·흐름 | API | 데이터 |
| --- | --- | --- | --- |
| 매장 공개 선택 | CRM 이벤트·쿠폰 카드의 앱 공개 버튼 | `PATCH /stores/{store_id}/campaigns/{campaign_id}/app-visibility` | `store_campaigns.app_visible`, `app_published_at`, `app_published_by_account_id` |
| 매장 멤버십 확인 | 매장 고객 CRM의 직원 확인 등록 | 기존 `POST /stores/{store_id}/memberships` | `store_customers.current_account_id`, `store_memberships.store_customer_id` |
| 고객 이벤트 | 고객 마이페이지 → 이벤트·쿠폰 | `GET /customer/me/campaigns` | 공개 이벤트와 같은 매장의 활성 멤버십 조인 |
| 고객 포인트·쿠폰 | 고객 마이페이지 → 멤버십, 이벤트·쿠폰 | `GET /customer/me/memberships`, `GET /customer/me/coupons` | `points_ledger`, `issued_coupons` |

유즈케이스: C09·C10·M07·M10. 화면은 기존 고객 마이페이지와 CRM 이벤트·쿠폰 카드 구조를 유지한다. 마이그레이션은 `0037_campaign_app_visibility.sql`이며, 기존 이벤트는 기본 비공개로 이행한다.

## 검증 시나리오 V81

1. 점주가 이벤트 초안을 만들고 쿠폰을 특정 매장 회원에게 발급한다. 초안 공개 요청은 거부된다.
2. 연결된 앱 고객도 공개 전에는 이벤트를 볼 수 없지만 발급 쿠폰은 본인 화면에서 확인한다.
3. 점주가 활성 이벤트를 공개하면 연결된 고객에게만 보인다. 다른 앱 계정과 타 매장 회원에게는 보이지 않는다.
4. 점주가 비공개로 전환하면 이벤트가 고객 화면에서 사라진다. 발급 쿠폰은 그대로 남는다.
5. 고객 API는 세션 계정에서 소유권을 재검사하고, CRM 공개 변경은 `crm.campaigns.write` 권한을 재검사한다.

기존 매장 회원 기록과 앱 고객 기록이 서로 다른 `store_customer_id`로 저장된 경우 자동 병합은 하지 않는다. 해당 기록을 동일 인물로 확인하고 연결하는 별도 절차는 후속 작업이며, 그 전까지 고객 앱에서 이 멤버십 혜택을 표시하지 않는다.
