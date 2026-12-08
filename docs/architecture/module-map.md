# 모듈 지도

단일 FastAPI 애플리케이션 `eatlog_api.main:app` 안에서 업무 책임별 모듈을 둡니다. 아래는 구현할 때의 경계 제안입니다. 현재 `domains/`에는 업무 코드가 없습니다. 모듈 명칭은 [추적표](../requirements/traceability.md)의 제안 칸과 대응합니다.

| 모듈 | API 책임 | 주로 연결되는 데이터 |
| --- | --- | --- |
| `accounts` | 서비스 계정, 신원 확인, 매장 소속·역할, 알림 설정 | accounts, store_staff, identity_verifications |
| `catalog` | 매장·메뉴·영업·자리·배치도·운영 정책 | stores, menu_items, seating_resources, floor_plan_versions |
| `discovery` | 위치·검색·추천 결과 조회 | stores, behavior_events, recommendation_runs |
| `booking` | 예약·웨이팅 신청, 상태 이력, 좌석 배정 | reservations, waitlist_entries, seat_allocations |
| `operations` | 실제 방문, 가상 POS 주문·결제 | visits, sales_orders, payments, payment_customer_attributions |
| `customer_crm` | 매장 고객, 멤버십, 혜택·홍보, 다음 행동 | store_customers, store_memberships, campaigns |
| `support` | 불편 접수·공개 답변·내부 메모, 알림 | complaints, complaint_messages, notifications |
| `analytics` | 지표 정의, 보고, CSV·Excel 내보내기 | metric_definitions, report_runs, export_jobs |
| `ai` | 서비스 가입·로그인 이후 고객/매장 챗봇 진입·대화부터 구현. 준비된 업무 API의 조회·초안, 이후 확인·실행·감사 연결 | accounts, store_staff, ai_sessions, ai_tool_actions, audit_events |

웹은 `apps/web` 한 앱에서 고객·매장·공통 계정 영역을 구성합니다. 구현 순서는 공통 계정·로그인 → 고객/매장 모드·권한 분기 → 매장 화면과 해당 API·DB의 같은 필드 계약 → 고객/매장 업무 확장입니다. 챗봇 모듈은 가입·로그인 완료 후부터 설계·구현하고, 업무 도구는 해당 API가 준비될 때 추가합니다. 모드 전환은 화면 이동이며 권한 근거는 API의 유효 매장 소속입니다. API 계약은 FastAPI OpenAPI를 원본으로 하고 타입 생성은 실제 업무 라우트가 생긴 후 결정합니다.
