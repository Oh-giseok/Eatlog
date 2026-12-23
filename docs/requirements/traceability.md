**M16 매장 AI · 매장별 등록명 보호**  일반·스트리밍 채팅과 단건 채팅에서 `contacts.prepare`와 `privacy.ModelBoundary`가 요청별로 권한이 있는 매장 고객·직원·예약·웨이팅 등록명을 보호한다. 고객 목록은 CRM 조회 권한, 직원 목록은 소유자 권한으로 한정한다. `store_customers`, `store_staff`, `accounts`를 조회하며 새 인물은 생성하지 않는다. `test_ai_contacts`, `test_ai_sessions_db`에서 원문 보존·가명화·전송 보류·권한 격리를 검증한다. [설치와 제한](../team/merchant-local-ner.md)

**M16 매장 AI · 도구 후보 정정과 미등록 인명 보호**  `agent.respond`에서 `merchant_routing.Plan.extend`를 통해 모델이 후보 그룹을 한 번 추가하거나 교체한다. 실행 시 소속·권한과 승인 검증을 유지한다. `privacy.ModelBoundary`는 명시한 이름과 반복 언급을 요청 범위에서 가명으로 연결한다. 기존 매장·예약·매출 엔터티를 사용하고 인명 등록은 하지 않는다. `test_ai_privacy`와 `test_ai_merchant_routing`에서 미등록 이름 보호 및 후보 추가·교체를 확인한다.

**M16 매장 경영 상담 · 독립 검토**  `specialist.review`가 경제 분석의 대안별 매출·공헌이익 문턱 충족 여부만 상대적으로 표시하며 원수량과 원금액은 제외한다. 반론 채택 여부는 `agent.respond`의 마지막 OpenAI 응답에서 결정한다. 기존 대화 상태의 `analysis_trace.model_reported_review_use`에 모델 자체 보고 분류만 남기며 새 DB 엔터티나 별도 실행 권한은 없다. `test_ai_research_specialist.py`에서 대안 연결, 비용 미확인, 반론 기각과 429 복귀를 검증한다.

**2026-12-17 M16 매장 AI 도구 선택과 검토.** 매장 채팅에서 `merchant_routing.route`가 최초 도구 후보를 줄이고 OpenAI가 업무 영역 확장과 위임 여부를 결정한다. `agent._prepare_offers`는 조회와 조사 후 최종 근거로 `specialist.review`를 실행한다. 매장 메뉴·POS 주문 원금액과 인명은 검토용 상대 지표에서 제외한다. `research_evidence`는 확인한 지명과 비용 조건을 분리하고 `public_provider`가 전송값을 검사한다. `test_ai_merchant_routing`, `test_ai_research_specialist`, `test_ai_research_privacy`로 도구 확장·목표 범위·전송 안전성을 검증한다. 기존 엔터티와 승인 절차를 유지한다.

**2026-12-16 C01·C02·C08 브라우저 캐시.** 화면·DB 변경 없이 `storage.image_response`에서 공개 매장·메뉴 WebP의 브라우저 캐시를 24시간으로 적용한다. `test_media_storage.py`, `test_r2_storage.py`로 200·304와 비공개 응답을 검증한다. 카카오 공통 음식 사진은 Vite 해시 URL과 Vercel 헤더를 사용한다. [배포 검증](../team/deployment-plan.md)

**2026-12-16 C01·C02·C08 검색과 이용기록 사진.** 카카오 검색 결과는 `customer-search-parts.tsx`와 `kakao-food-image.ts`에서 업종·이름·장소 ID로 공통 WebP를 선택하고 카카오맵으로 연결한다. `GET /customer/me/visits`는 `visit_reads.py`에서 본인 방문과 공개 매장의 `store_images`, `media_assets`를 대조해 `thumbnail_url`을 반환한다. `customer-visit-history.tsx`에서 사진이 없거나 로드에 실패하면 매장명 첫 글자를 표시한다. `tests/customer/test_postgres_reads.py`에서 공개·비공개·휴면 및 계정 격리를 검증한다.

**2026-12-16 M01·C01·C02·CX02 이미지 저장소 분리.** CRM 대표 사진·메뉴 설정 → 고객 목록·상세 및 POS, 이용 기록 → 리뷰 사진·영수증의 화면과 API 경로를 유지한다. `store_media.py`와 `review_media.py`가 `storage/`를 통해 `media_assets.storage_key`별 두 파일을 관리한다. `tests/test_media_storage.py`에서 경로·롤백·캐시를, `test_store_onboarding.py`와 `test_feedback.py`에서 공개 전후 노출과 영수증 접근을 검증한다. [환경 분리와 이관 기준](../team/deployment-plan.md) R2 저장소 구현은 `storage/r2.py`에 두고 `tests/test_r2_storage.py`에서 비공개 응답, 중복 차단, 부분 업로드·DB 실패 복구와 권한 오류를 검증한다. `hybrid`에서 매장·메뉴만 R2로 전환하고 리뷰·영수증은 로컬에 둔다. `test_catalog_copy.py`는 복사 범위와 중복을 검증한다. 홈·검색·예약 카드·상세·CRM의 썸네일과 확대 사진, ETag 재검증, 캐시 만료와 비공개 처리도 확인한다.
**M16 매장 채팅 보고서·고객 상세** — ai-chat에서 고객 선택 참조를 유지하고 방문 경로를 한국어로 표시한다. 화면 이동 버튼은 결과 카드에 맞춘다. conversation_reports.evidence → report_content.structure → report_files에서 ai_turns의 공개 가능한 비교 지표를 요약·시각화한다. 기존 보고서 판본과 저장 권한은 유지한다. test_ai_report_content, test_ai_conversation_reports, test_ai_sessions_db와 ai-gallery-browser로 형식별 수치, 대화 복원, 화면 폭을 검증한다.

**M16 매장 AI 고객 분석** — agent.merchant_required_read에서 고객 목록을 조회하고 ai-chat의 선택을 store_customer에 연결한다. sessions._crm_display는 crm.customers.read 권한과 store_customers 소속을 재확인한 뒤 등록명을 표시한다. visits의 방문 이력과 고객 선택은 test_ai_merchant_stage04, ai-store-results 및 ai-gallery-browser로 검증한다.

**2026-12-16 M16 매장 상담 4개 모드** — ai-chat.tsx에서 자동·분석·전략·창의를 선택한다. agent._model_request에서 답변 관점을 적용하고, 공통 경영 판단에는 현행과 변경의 단기 부담·장기 기회를 함께 전달한다. 데이터는 분석, 현실은 전략, 균형은 자동의 관점을 공유한다. 기존 API 식별자와 ai_turns.response_json 기록은 보존한다. test_ai_answer_modes, test_ai_decision_support 및 ai-gallery-browser에서 이전 요청 호환성, 공통 근거, 선택·전송·복원을 확인한다.

**2026-12-16 M16 답변 모드·카드 폭.** 매장 채팅의 answer_mode를 router·sessions 공통 계약으로 검증하고 agent의 계획 및 최종 요청에 적용한다. ai_turns.response_json에 최종 요청 설정을 기록한다. test_ai_answer_modes·test_ai_decision_support에서 응답 계약과 모드별 지침을, ai-gallery-browser·ai-schedule-browser에서 선택 전환과 카드 정렬을 검사한다.

**2026-12-16 M16 매장 AI 판단 근거와 대안 순서.** agent·business_decision에서 ai_turns의 모델·표시 수치 언급 여부를 대조하고 내부 표본 수치를 검증한다. DecisionCard, workflow의 후속 선택과 conversation_reports의 근거에 같은 표시 순서를 쓴다. test_ai_advice_synthesis와 ai-schedule-browser에서 필터로 사라진 수치, 복수 선택 거절과 추천 1안 표시를 검사한다.

**2026-12-15 M16 CRM 등록명 조회.** 매장 AI 고객 목록·방문 이력에서 sessions의 전송·재전송·대화 복원 시 crm.customers.read를 재검사하고 해당 매장의 store_customers.display_name만 카드에 표시한다. 모델 입력과 보고서에는 이 표시값을 추가하지 않는다. test_ai_merchant_stage04와 ai-store-results.test.mjs에서 권한·매장 격리, 등록명 변경, 카드 표시를 확인한다.

**2026-12-15 M16 사장님용 경영 판단과 근거 표시.** 매장 채팅에서 agent와 business_decision이 제공하는 메뉴별 판매 수량·주문 건수와 공개 표본의 범위를 구분한다. 자동 조사 실패와 명시적 조사 실패를 분리한다. ai_turns.response_json 내부 슬롯에는 원문 대신 수치별 언급 여부, 문장 변경 여부와 선택적 하위 분석 상태를 기록한다. test_ai_advice_synthesis에서 공개 조사 조건·개인정보·답변 보존을, ai-schedule-browser.test.mjs에서 추천 순서와 모바일 상세 표시를 검사한다.

**2026-12-15 M16 매장 AI 경영 상담과 근거 재검토.** 매장 채팅 → 업무 계획 → 권한 확인된 메뉴·POS 조회 → 경제 분석 → 답변·대안 카드 → 대화 보고서. agent, business_decision, market_comparison은 menu_items와 공개 stores 표본, POS 메뉴별 수량·주문 수를 구분한다. 내부 비교는 가상 매장 포함 여부를 표시한다. 외부 조사와 하위 분석의 결과 상태는 ai_turns.response_json 내부 슬롯에만 남긴다. test_ai_judgment_flow에서 후속 상품 선택, 표본 변화, 매출 유지 문턱, 전 상품 할인, 검토안 선택, 외부 전송 범위와 표시 문장 보존을 검사한다.

**2026-12-15 C01·C02·C05·C07 고객용 AI 지역 재검색과 즉시 입장.** 고객 채팅 → 공개 목록·메뉴 가격 → 매장 상세와 예약·웨이팅. agent와 customer/store_reads는 신규 지역 조건과 기존 매장 참조를 구분한다. booking_schedule, waitlist_eligibility와 customer/extra_reads는 operating_policies의 접수 정책과 영업 일정·좌석·예약 충돌을 분리한다. 미운영 매장의 can_join은 항상 false다. test_ai_store_isolated_integration과 test_ai_waitlist_live에서 검색 문맥과 미운영 매장의 입장 가능·차단·인원 초과를 확인한다.

**2026-12-15 M16 경영 상담 02-6Q~T.** 매장 질문 → 공개 조사 계획 → 8단계 분석 → 최종 답변·대안 카드 → 보고서 근거. privacy와 presentation은 전송과 표시를 분리하고 research_evidence는 과업 범위와 조회 단위를 확인한다. business_decision과 agent는 현행 위험·포기하는 편익 및 계산 문턱을 최종 판단에 전달한다. 기존 ai_turns, ai_messages 및 conversation_reports 사용. test_ai_judgment_flow, test_ai_advice_synthesis에서 인명 오탐·가상 개인정보·미검증 대상·검색 실패·대안 중복·추천 일치를 검증한다. 저장 JSON 재생은 새 모델 생성과 구분한다.

**2026-12-15 C07·M16 로컬 테스트 매장 등록.** `register_demo_stores.pending_migrations`와 `seed_reservation_stores.check_database`는 공식 0039가 파일과 적용 이력 양쪽에 있을 때만 기존 `0037_crm_ai_report_artifacts.sql` 추가 이력을 인정한다. `schema_migrations`와 저장 보고서는 변경하지 않는다. `tests/test_demo_migration_history.py`에서 정상·이전 이력 및 누락·미등록 버전 거부를 검사한다. 등록 후 `verify_demo_reservation_stores.py`로 공개 매장 상세 → 메뉴 → 예약 시간·배치도 API를 검증한다. 웨이팅은 기존 매장별 운영 정책에 따라 조회한다.

**2026-12-15 C01·C02·C05·C06·C07 고객 AI 매장 탐색.** 고객 채팅 → 내부 매장 카드 → 상세·예약·웨이팅 경로에서 ai.agent, ai.customer.store_reads, discovery.store_reads가 공개 매장·업종·주소·좌표와 판매 메뉴의 종류, 가격, 대표 여부를 함께 확인한다. 내부 후보가 부족할 때 ai-chat-parts가 조건에 맞는 카카오 장소만 별도 표시한다. tests/test_ai_store_isolated_integration.py와 tests/ai-store-results.test.mjs로 지역 충돌, 식사 가격, 카드 일치 및 중복을 검사한다. 신규 엔터티 없음.

**2026-12-15 M16 경영 상담 02-6L~P.** 매장 채팅에서 `agent.respond`가 경영 계획과 최종 답변 생성을 분리한다. `business_decision`은 같은 메뉴의 등록가와 POS 단가 범위, 주문당·개당 항목 금액을 구분한다. `external_search`와 `research_evidence`는 외부 근거와 내부 수치를 분리하고 후보 식별 해시와 탈락 분류만 진단한다. `presentation`의 단일 본문과 추천 번호가 대안 카드와 기존 `ai_turns` 및 `conversation_reports.evidence`로 이어진다. 기존 메뉴·주문·주문 항목·대화 자료를 사용하며 신규 화면과 데이터 엔터티는 없다. `tests/test_ai_advice_synthesis.py`에서 단위 혼동, 조건부 판단 보존, 세 업종 모의 상담, 카드·보고서 연결, 검색 후보 중복과 탈락 이유를 검증한다. 저장 응답 재생과 새 모델 생성 검증은 구분한다.

**2026-12-15 M16 경영 상담 02-6G~K 추가 검증.** 공개 매장 행정구역과 사용자 상품의 출처를 분리해 `harness.dispatch` → `market_comparison.scoped_offer` → 기존 공개 검색 검증 및 전송 경로를 사용한다. `tests/test_ai_research_scopes.py`에서 지역 표기 변형과 비공개 필드 차단을 모의 HTTP 요청으로 확인한다. 2026-12-17 M16 매장 AI 경영 상담에서 `agent.respond`와 `harness.Budget`은 최초 시작 기준 일반 45초, 경영 판단·심층 조사·분석 보고서 최대 120초를 적용한다. `specialist.Specialist`는 최종 생성용 10초를 제외한 잔여 시간만 사용한다. DEEPSEEK_ENABLED로 선택하며 별도 시간 설정은 필요 없다. 429는 해당 턴의 위임을 중단하고 OpenAI로 복귀한다. 같은 워커가 공급자 지정 대기만 준수하며 자동 재시도하지 않는다. 기존 ai_turns 진단과 `tests/test_ai_research_specialist.py`에서 HTTP 결과·위임 채택·질문 간 격리를 확인한다.

**2026-12-15 M16 경영 상담 02-6G~K.** 매장 채팅 → 승인된 메뉴·POS 조회와 공개 범위 검증(harness, market_comparison) → business_decision의 동일 기간 판매량·공헌이익 조건과 specialist의 선택적 반론 → agent의 최종 판단 → presentation의 대안 카드 및 기존 ai_turns → conversation_reports의 추천 근거. tests/test_ai_judgment_flow.py에서 공개 지역과 상품의 독립 검증, 개인정보 별칭, 자료 부족 시 시험안과 실행 제약, 대안별 수량 조건, 모델 요청 최소화, 본문·카드·보고서 입력 일치를 검증한다. 승인 및 저장 계약과 데이터 엔터티는 유지한다.

**2026-12-15 M16 경제 판단 재검토.** 매장 상담 → 기존 메뉴·POS·외부 근거 및 사용자 가정 → business_decision·economic_analysis → agent의 추천·대안 카드와 기존 ai_turns. tests/test_ai_decision_reassessment.py에서 원가, 예산, 회수 기간, 상충 지표, 가격 대안, POS 문자열 형식을 독립적으로 바꿔 판단과 근거의 변화를 검증한다. 신규 엔터티와 화면은 없다.

**2026-12-15 M16 능동적 시장 비교.** 매장 채팅의 의사결정 계획 → 권한이 확인된 매장 설정·메뉴·POS 및 공개 조사 → market_comparison → 기존 ai_turns의 대안 비교·가격 표본·출처와 분석 산출물. tests/test_ai_research_market.py와 tests/ai-store-results.test.mjs에서 공급자 장애 조합, 표본과 자사 단위, 인용 번호, 카드 순서를 검증한다. [검토 범위](../architecture/ai-evidence-review-026d.md)

**2026-12-15 M16 공개 근거 검토.** 매장 상담 → harness·research_evidence·research_loop → public_passages·specialist → agent·external_search의 인용 검증 → 기존 ai_turns 및 분석 산출물. 신규 화면·테이블·승인은 없다. [평가 기록](../architecture/ai-evidence-review-026d.md)과 tests/test_ai_research_semantics.py에서 가격·약정·기준월, 상충 수치, 문서 개인정보 및 위임 장애를 검증한다.

**2026-12-15 M16 외부 조사 과업 분리.** 매장 채팅 → harness의 공개 조사 계획 → research_evidence·research_loop → 기존 Tavily 공급자 → 검증된 근거와 누락 안내. 기존 ai_turns·산출물과 화면을 유지한다. [검증 결과](../architecture/ai-research-plan-026c.md)와 tests/test_ai_research_scopes.py·test_ai_research_specialist.py에서 지역·기관·기간 보존, 조건별 재검색, 혼합 개인정보 차단을 확인한다.

**2026-12-15 M16 매장 상담 선택적 검토.** 기존 CRM 채팅 → agent·harness → specialist·research_loop·external_search → OpenAI 검토 → 기존 ai_turns 및 PDF·Word·JSON 산출물 흐름. 신규 화면과 엔터티는 없다. [위임 경계](../architecture/ai-specialist-026b.md)와 `tests/test_ai_research_specialist.py`에서 검색 순위, 재검색 예산, 경제 분석, 보고서 근거, 개인정보 분리 및 장애 복귀를 확인한다.

**2026-12-14 M16 매장 경영 상담.** 기존 CRM 채팅에서 매장별 메뉴 설정·POS 집계·공개 자료를 조회하고 가격·판매량 시나리오와 조건부 대안을 제공한다. 업무 실행은 기존 승인 절차를 따른다. 기존 메뉴, 주문 항목, AI 세션과 분석 산출물을 사용한다. 검증 경로는 `tests/test_ai_business_decision.py` 및 `tests/test_ai_economic_analysis.py`이다.

M16 매장 상담 → 외부 자료 펼치기 및 보고서 원문 링크. agent·harness·external_search에서 권한과 검색 계획을 확인하고 ai_turns의 read_views와 기존 보고서 근거를 재사용한다. 검증 대상은 검색어 보호, 중복·기준일·인용 필터, 도구 반복과 최종 응답이다.

**2026-12-14 C07 고객 웨이팅 안내.** 고객 매장 상세·웨이팅 화면과 AI READ `public_waitlist_policy`는 같은 `waitlist-eligibility` 판정을 사용한다. 기존 `can_join`과 `reason`은 유지하고 좌석 배정, 사용 제한, 예약 준비시간, 운영 일정으로 확인한 안내를 추가했다. 신청·승인은 기존 경로를 유지한다. 격리 DB 시나리오는 `tests/customer/test_booking_storage.py`, 모델 대역 대화는 `tests/test_ai_discovery.py`에 있다.

**2026-12-11 C05/M04-M06-M08 reservation setup:** A store-versioned 15/30/45/60-minute setup interval (default 30) is snapshotted on each new reservation. Customer slot and floor-plan reads, booking writes, POS table state, walk-in admission, and early reserved-customer admission now share the protected interval. Existing reservations retain a zero-minute snapshot; post-start grace remains separate. Migration 0038, API integration V82. [Contract](../architecture/reservation-setup-window-2026-12-11.md).

**2026-12-11 C09-C10/M07-M10 app-visible store events:** Existing customer Membership and Coupons pages now call customer-owned APIs; CRM owners can opt in active events for the app. Only an app account explicitly linked to an active membership at the same store can read that event. Coupons still require actual issue. Migration 0037 and V81. [Contract](../architecture/customer-store-membership-events-2026-12-11.md).

# 유즈케이스 추적표

**2026-12-14 M01·C01 매장 음식 카테고리 필수 설정:** 매장 설정 1A에서 점주 또는 `stores.settings.manage` 직원이 한식·중식·일식·양식·분식 중 하나를 선택해 기본 정보와 함께 저장한다. `전체`는 선택지에서 제외한다. 기존 `food_categories`·`store_food_categories`를 사용하고 0043에서 공통 선택지만 넣는다. `store_settings.py`는 같은 매장의 기존 분류를 한 트랜잭션에서 교체·재조회하며, `store_publication_readiness.py`는 신규 매장 공개 전 분류를 필수로 검사한다. CRM `crm-store-settings.tsx`의 1A 단일 선택 필드와 `store-settings-client.ts`를 연결한다. 고객 관심 음식 저장은 미구현이고, 매장별 홍보 동의(C11)는 0044에서 별도 구현했다. [V94](verification-scenarios.md), [화면 대조](wireframe-reconciliation.md).

**2026-12-14 C01·C02 공개 매장 대표 사진 목록 계약:** `GET /customer/stores`, `GET /customer/discovery/stores`, `GET /customer/places/search`의 EatLog 매장 항목에 공개 이미지의 `thumbnail_url`을 추가한다. `store_reads.py`는 `store_images.display_order=0`과 준비된 `media_assets`만 읽고 기존 공개 매장 조건을 유지한다. `store_search.py`·`kakao_places.py` 응답에도 같은 경로를 전달하며 카카오 항목과 사진 없는 매장은 `null`이다. 고객 홈 `customer-pages.tsx`와 검색 `customer-booking-flow.tsx`·`customer-search-parts.tsx`는 이 경로를 `/api`로 요청해 사진을 표시하고 사진 없는 매장의 기존 자리표시를 유지한다. 카카오 사진은 표시하지 않는다. 새 엔터티·마이그레이션은 없다. [V93](verification-scenarios.md), [화면 대조](wireframe-reconciliation.md).

**2026-12-14 M13·M15 분석 리포트 상단 정리:** 매장 B14~B17 화면의 미연결 `내보내기`·`다운로드 형식`·`비교 기준 선택` 버튼과 안내를 제거하고 기간 선택·새로고침·집계 조회를 유지한다. `crm-analysis-report.tsx` 표시만 바꾸며 `store_crm` API와 `visits`·`payments` 집계는 변경하지 않는다. AI 산출물 저장·조회(M16)는 아래 대화 기록에서 계속 사용한다. M15 전체 데이터 내보내기 API는 미구현이다. 웹 빌드로 확인한다.

**2026-12-14 C11·CX01·M10 관심 매장 홍보 구현:** 고객 관심 등록과 매장별 홍보 동의를 분리한다. `customer_store_interests.py`의 GET·PUT·DELETE와 0044의 `customer_store_interests`·`customer_store_promotion_consents`에 저장한다. CRM의 `store_campaigns.py`는 활성 이벤트를 앱 공개할 때 동의한 앱 계정에 `notifications`를 한 번만 만들고, `customer_membership_benefits.py`는 해당 계정에 공개 이벤트를 보여준다. 고객 관심 버튼·동의 화면(`customer-store-interest.tsx`)은 프론트 API 연결 대기 중이며 실제 브라우저 검증도 남았다. [계약](../architecture/customer-store-interest-promotion-contract-2026-12-14.md), [V95](verification-scenarios.md), [화면 대조](wireframe-reconciliation.md).

**2026-12-14 M09 고객 CRM 전화예약 분류:** `store_reservation_writes.py`는 직원 전화예약의 번호·이름이 같은 매장의 활성 멤버십과 일치하면 기존 `store_customer_id`를 예약에 저장하고 입장 시 방문 이력에 연결한다. `store_crm.py`는 연결되지 않은 전화예약만 권한 확인 후 번호·이름 기준으로 묶고, `crm-pos-pages.tsx`의 고객 유형 필터에 `전화예약`을 표시한다. 실제 입장한 전화예약은 익명 방문 목록에서 제외한다. 앱 계정 자동 연결과 비회원 메모는 하지 않는다. `reservations`, `visits`, `store_customers`, `store_memberships`를 대조하며 새 테이블은 없다. [계약](../architecture/crm-phone-reservation-segment-2026-12-14.md), [V92](verification-scenarios.md).

**2026-12-14 M04·M06 POS 방문 상태 동기화:** POS 방문 상태 API `store_visit_writes.py`는 예약 `called`와 매장 도착 유예시간을 읽어 호출 중·입장 가능·만료 가능을 반환한다. 만료 뒤 `grace_expired` 예약을 POS 실시간 목록에서 제외하고 CRM 예약 이력에 보존한다. POS 만료 버튼은 수동 예약 만료와 같은 전이를 사용한다. `reservations`, `pos_arrivals`, `seat_allocations`, `reservation_events` 및 V91을 연결했다.

**2026-12-14 C05·C07/M04·M05 자동 호출 추가:** 예약 시작 시각에 앱·전화 예약을 `called`로 전환하고 `reservation_start_called` 이벤트를 기록하며 앱 예약 고객에게 알린다. 앱·현장 웨이팅은 운영 중 빈 테이블이 생기면 대기 순서·인원·예약 확보 구간을 검사해 기존 매장 호출과 같은 함수로 좌석을 임시 배정한다. 앱 고객에게만 알림함 항목을 저장하며 현장 고객은 직원이 호출 상태를 보고 직접 안내한다. 입장은 모두 수동으로 확인한다. `booking_expiry.py`, `store_waitlist_calls.py`, `customer-notifications.tsx`, `reservation_events`, `waitlist_events`, `notifications`, `seat_allocations` 및 마이그레이션 0042를 연결했다. PostgreSQL 통합 검증은 `tests/test_booking_expiry.py`; 브라우저 전체 흐름은 미검증. [자동 호출·만료 계약](../architecture/booking-auto-expiry-2026-12-14.md).

**2026-12-14 C07 매장별 호출 유예시간 대조:** 고객 매장 상세·웨이팅 내역·AI 고객 안내에서 같은 매장의 발행 정책을 사용한다. `booking/reservation_reads.py`(기석 수정), `booking/waitlist_reads.py`, `ai/customer/extra_reads.py`가 `operating_policies.waitlist_call_grace_minutes`를 읽으며 화면의 고정 10분 응답을 제거했다. 고객 호출 상태는 정책 시간 경과 후 `is_called=false`로 조회된다. [와이어프레임 대조](wireframe-reconciliation.md), [V90](verification-scenarios.md).

**2026-12-14 C05·C07/M04·M05 예약·웨이팅 호출 자동 만료:** 고객 예약 내역과 매장 CRM 예약·웨이팅·POS 자리 화면의 저장 상태를 `booking_expiry.py`가 매장 정책별 유예시간에 따라 갱신한다. 수동 만료도 `store_waitlist_calls.py`에서 `call_expired`를 저장하고, 고객 `customer-booking-flow.tsx`는 내역을 주기적으로 재조회해 호출 만료를 표시한다. `reservations`, `waitlist_entries`, `seat_allocations`, `reservation_events`, `waitlist_events`를 사용한다. 수동·자동 동시 요청과 고객 본인 상태는 [V89](verification-scenarios.md)에서 확인한다. 별도 DB 엔터티·마이그레이션은 필요하지 않다. CRM의 앱 고객 재호출은 미완료다. [구현 계약](../architecture/booking-auto-expiry-2026-12-14.md).

**2026-12-14 A02·M01 직원 합류·권한:** 1번 와이어프레임의 로그인 후 매장 모드·소속 확인 흐름에 CRM `직원 관리`와 로그인 후 초대 수락을 연결한다. 점주가 역할과 명시 권한을 선택해 일회용 링크를 만들고, 직원이 로그인해 수락하면 `store_staff`가 생성·재활성화된다. 매장 API는 요청마다 현재 소속·권한을 재검사한다. API `store_staff.py`·`auth.py`, 화면 `crm-staff.tsx`·`staff-invite.tsx`·`main.tsx`, 엔터티 `store_staff`·`store_staff_invitations`(0041), [계약](../architecture/store-staff-invitation-2026-12-14.md), [검증](verification-scenarios.md). 기존 아래 A02·M01 기본 행의 직원 합류 `미구현` 표기는 이 변경으로 대체한다. 이메일·카톡 자동 발송은 미구현이다.

**2026-12-14 A02·M01 직원 관리 화면 정리:** `work-pages.tsx`의 사이드바 아이콘을 직원증 모양으로 교체하고 `crm-staff.tsx`에서 직원·초대 상태 요약과 접히는 권한 편집으로 정보 밀도를 줄였다. API `store_staff.py`와 `store_staff`·`store_staff_invitations`는 그대로 사용한다. 기존 초대·수정·취소 기능을 유지하며 TypeScript·Vite 빌드 통과, 실제 브라우저 클릭 시연은 대기. [화면 대조](wireframe-reconciliation.md).

**2026-12-14 M05 범위 정정:** QR 웨이팅 접수는 사용자 설계 요구가 아닌 와이어프레임 제안이므로 시연 범위에서 제외한다. 아래 M05 기본 행의 `QR 미구현`은 앞으로 구현할 결함으로 집계하지 않는다. 고객 앱 신청과 직원 현장 접수는 유지한다. [결정](../decisions/open-questions.md).

**2026-12-11 M02·M03·M04·M07·M11·M13·CX02 화면 버튼:** CRM 대시보드(`crm-dashboard.tsx`), 예약·좌석(`crm-booking-pages.tsx`), 웨이팅(`crm-waiting.tsx`)에 같은 `CrmGlyph(refresh)` 아이콘을 사용한다. 예약·좌석에는 제목 영역의 단일 새로고침을 두고 목록·배치도 재조회를 연결한다. 웨이팅·고객 CRM·이벤트 쿠폰·불편 접수·리뷰의 내보내기 버튼을 제거한다(`work-pages.tsx`, `crm-reviews.tsx`). API·엔터티 변경은 없다. [V80](verification-scenarios.md).

**2026-12-11 M01·C04 대표사진 연결:** CRM 설정 1A에서 JPEG·PNG·WebP 파일을 검증·축소해 파일 저장소에 올리고 `media_assets`와 `store_images(display_order=0)`로 대표사진을 연결·변경·삭제한다. 공개 매장 상세의 `image_urls`는 이 자산을 조회한다. 미공개 매장의 사진 URL은 고객에게 404이며 매장 설정 조회·수정은 기존 소속·역할 검사를 따른다. `store_media.py`, `store_settings.py`, `discovery/store_reads.py`, `crm-store-settings.tsx`, `customer-store-detail.tsx`와 [V79](verification-scenarios.md)를 연결한다. 검색 카드 사진 노출은 미구현이다.

**2026-12-11 M01·M13/B01·B02 대시보드·예약 버튼 정리:** `crm-dashboard.tsx`의 상단 가상 POS 열기·내보내기 버튼을 제거하고 새로고침 색을 CRM 남색으로 맞춘다. `crm-booking-pages.tsx`의 예약·좌석 상단 새로고침·내보내기와 별도 목록 새로고침 버튼을 제거한다. `work-pages.tsx`의 사용하지 않는 전달 속성을 정리한다. 예약·테이블·일별 리포트 조회 API 및 `reservations`, `visits`, `payments` 저장 구조는 그대로 사용한다. 자동 조회와 처리 후 재조회는 유지한다. 검증: 웹 빌드.

**2026-12-11 M13/B01 대시보드 배치:** `crm-dashboard.tsx`에서 테이블·웨이팅·오늘 방문을 상단 3칸, 오늘 예약·매출 방문 추이를 하단 2칸으로 재배치했다. 순매출은 추이 카드 안에서 `GET /stores/{store_id}/crm/daily-report?days=7`의 당일 `net_totals_by_currency`로 표시한다. 예약·웨이팅·테이블 조회 API와 `reservations`, `waitlist_entries`, `visits`, `payments`, `payment_adjustments` 엔터티는 그대로 사용한다. 확인: 웹 빌드 및 화면 배치 확인.

**2026-12-11 C12·CX02/M11·M12 피드백 알림:** 고객 리뷰·불편 접수 → CRM 사이드 메뉴 `!`·목록 미확인 강조 → 직원이 항목 클릭 시 읽음 → 매장 공개 답변 후 고객 알림함. API: `reviews.py`, `complaints.py`, `store_feedback_notifications.py`, `notifications.py`, `review_replies.py`. 화면: `crm-reviews.tsx`, `crm-secondary-pages.tsx`, `work-pages.tsx`. 엔터티: `reviews`, `complaints`, `store_review_reads`, `store_complaint_reads`, `notifications`, `complaint_messages`, `review_reply_revisions` (`0036_feedback_notifications.sql`). 검증: [V78](verification-scenarios.md), `tests/test_feedback.py`. 고객 화면의 답변 알림 문구·원본 이동은 미구현.

**2026-12-11 M07·M10/B10 이벤트·쿠폰 삭제:** CRM 이벤트·쿠폰 화면의 초안/이벤트 카드와 발행 쿠폰 카드에 삭제 버튼과 확인창을 추가한다. `DELETE /stores/{store_id}/campaigns/{campaign_id}`는 매장 소속·`crm.campaigns.write` 권한을 검사하고 `store_campaigns.status='cancelled'`로 목록에서 제외한다. 해당 이벤트의 미사용 `issued_coupons`는 같은 트랜잭션에서 `revoked`가 되어 POS 사용이 차단된다. `DELETE /stores/{store_id}/memberships/coupons/{coupon_id}`는 개별 미사용 쿠폰을 취소한다. 사용된 쿠폰은 개별 삭제를 거부하고 결제 기록을 보존한다. 취소된 이벤트의 사용 쿠폰을 전액 환불하면 쿠폰은 사용 가능으로 복원하지 않고 `revoked`로 전환한다. `0035_coupon_campaign_removal.sql`은 취소 상태·시각·담당 계정을 저장한다. 삭제 후 기본 CRM 조회는 취소된 이벤트·쿠폰을 제외한다. [V77](verification-scenarios.md).

**2026-12-11 M07·M10/B10 고액 쿠폰 금액 검증:** 이벤트 쿠폰 할인액의 임의 100만원 상한과 최소 결제액의 임의 1000만원 상한을 제거했다. `store_campaigns.py`와 `crm-secondary-pages.tsx`는 DB `integer` 범위(1~2,147,483,647원)와 `minimum_payment_amount >= discount_amount`만 검사한다. 1000만원 메뉴에 최소 결제액 1000만원·할인액 500만원 쿠폰을 발행해 POS에서 500만원 결제·혜택 귀속을 확인한다. 엔터티는 기존 `store_campaigns`, `issued_coupons`, `sales_orders`, `payment_benefits`를 그대로 사용하고 새 마이그레이션은 없다. [V76](verification-scenarios.md).

**2026-12-11 M07·M10/B10 이벤트 작성·쿠폰 발행 통합:** 기존 매장 CRM 이벤트·쿠폰 와이어프레임의 카드 배치를 유지하고, 하나의 모달에서 이벤트명·설명·기간과 쿠폰명·할인액·최소 결제액·대상 매장 회원을 입력한다. `POST /stores/{store_id}/campaigns`는 초안 저장 또는 이벤트 생성과 다중 회원 쿠폰 발행을 한 DB 트랜잭션으로 수행한다. 기존 초안은 `POST /stores/{store_id}/campaigns/{campaign_id}/issue`로 같은 이벤트에 발행할 수 있다. `0034_campaign_coupon_link.sql`은 `store_campaigns`의 쿠폰 조건·발행 상태와 `issued_coupons.campaign_id`·사용 시작 시각·이벤트 회원별 유일 제약을 추가한다. `store_campaigns.py`는 매장 소속·`crm.campaigns.write` 권한·활성 회원을 검사하고 같은 이벤트의 같은 회원 중복 발행을 막는다. `store_memberships.py`는 이벤트명을 포함한 쿠폰·예정 상태를 반환하고 POS 정산은 이벤트 시작 전 쿠폰 사용을 거부한다. 이전의 별도 `POST /memberships/coupons/issue`는 제거하고 기존 가입 쿠폰 및 과거 독립 발행 행은 보존한다. 고객 앱에는 노출하지 않는다. [V75](verification-scenarios.md).

**2026-12-11 V74 이전 계약:** 별도 쿠폰 발행 API와 모달은 이벤트 연계 전 단계에서 구현됐다. V75에서 별도 발행 경로를 제거하고 이벤트 작성·발행으로 통합했다. 기존 가입 쿠폰과 과거 발행 기록은 보존한다. [V74](verification-scenarios.md).

**2026-12-11 M10/B10 매장 멤버십 이벤트 생성:** 사용자가 매장 전용 이벤트는 앱에 연결하지 않는다고 확정했다. `0032_store_campaign_drafts.sql`의 `store_campaigns`는 `audience='store_membership'`인 이벤트 초안과 생성자·기간·중복 요청 키를 저장한다. `store_campaigns.py`의 `GET/POST /stores/{store_id}/campaigns`는 매장 소속·`crm.customers.read` 조회와 점주 또는 `crm.campaigns.write` 생성 권한을 검사한다. 같은 요청 키 재시도는 같은 이벤트를 반환하고 다른 본문은 409다. `crm-secondary-pages.tsx`의 이벤트 만들기 모달에서 이름·내용·기간을 저장하고 목록·건수에 반영한다. 쿠폰 자동 발급·고객 앱 공개·이벤트 활성화는 이 작업 범위에서 미구현으로 명시한다. [V73](verification-scenarios.md).

**2026-12-11 M07·M10/B10 이벤트·쿠폰 조회 연결(생성 전 기준):** 매장 멤버십 가입 시 발급되는 `welcome_1000` 쿠폰을 `store_memberships.py`의 `GET /stores/{store_id}/memberships/coupons`로 조회한다. `crm.customers.read` 권한으로 매장별 발급 총수·현재 사용 가능·사용 완료·매장 현지 날짜의 오늘 사용 건수와 최근 100건의 쿠폰 상태·고객명을 반환한다. `crm-secondary-pages.tsx`는 실제 집계·검색·상태 필터·10건 페이지와 새로고침을 연결한다. 당시 이벤트 생성·수동 쿠폰 발행은 미구현이었고, 이후 이벤트 초안 생성은 V73, 수동 쿠폰 발행은 V74에서 추가됐다. `issued_coupons`, `store_memberships`, `store_customers`, `payments` 사용. [V72](verification-scenarios.md).

**2026-12-11 M06·M07/B07 고객 CRM 분류:** 기존 고객 메모 카드 배치를 유지한다. `store_crm.py`의 `GET /stores/{store_id}/crm/customers?identified_only=true`는 `store_customers.current_account_id`와 활성 `store_memberships.store_customer_id`를 독립 배지로 반환한다. 화면은 앱 이용자를 파란색 채움 배지, 매장 멤버십을 노란색 테두리 배지로 구분한다. `GET /stores/{store_id}/crm/anonymous-visits`는 식별된 고객 연결이 없는 실제 `visits`를 방문 건으로 반환하며 이름·전화번호·가짜 고객을 만들지 않는다. `crm-pos-pages.tsx`는 전체/앱 이용자/매장 멤버십/익명 방문 필터와 방문 요약을 표시한다. 메모 조회·작성·수정·삭제는 앱 연결 또는 활성 매장 멤버십 고객에 한정하고 기존 매장 권한 검사와 작성자·점주 수정/삭제 기준을 유지한다. 앱 고객의 매장 멤버십 등록은 직원이 고객 확인 후 기존 `POST /stores/{store_id}/memberships`에 같은 `store_customer_id`를 보내 연결한다. 기존 서로 다른 고객 기록의 자동 병합은 미구현이다. 엔터티: `store_customers`, `store_memberships`, `visits`, `visit_customers`, `customer_notes`. [V69](verification-scenarios.md).

**2026-12-11 M06·M07/B07 목록 페이지:** `crm-pos-pages.tsx`에서 필터 적용 후 앱·멤버십 고객과 익명 방문 기록을 최근 방문 순으로 합쳐 10건씩 페이지로 표시한다. 고객별 메모도 기존 카드 안에서 10건씩 페이지로 표시한다. 검색·필터·고객 선택 변경 시 페이지를 1로 돌리고, 페이지 이동 시 이전 선택·메모 입력을 비운다. 현재 고객·익명 방문 API는 각각 최대 100건을 조회하므로 그 범위에서만 페이지를 제공하고 한계 도달 시 화면에 알린다. 별도 DB·API 변경 없음. [V70](verification-scenarios.md).

**2026-12-11 M11·CX02/B07 불편접수·리뷰 고객 표시:** `complaints.py`의 매장 목록·상세와 `reviews.py`의 매장 목록에서 제출/작성 앱 계정을 매장의 `store_customers.current_account_id`와 대조한다. 매장 직원이 해당 기능 읽기와 `crm.customers.read` 권한을 모두 가진 경우에만 고객 이름·매장 고객 ID·활성 멤버십 여부를 `customer_profile`로 반환한다. 고객 CRM 권한이 없거나 매장 고객 행이 없으면 프로필은 null이며 화면은 앱 이용자 배지만 표시한다. `crm-secondary-pages.tsx`는 계정 UUID 대신 고객 이름 또는 `고객 CRM 미연결`과 앱/멤버십 배지를, `crm-reviews.tsx`는 리뷰 목록·상세에 같은 배지를 표시한다. 공개 고객 리뷰 API는 프로필을 반환하지 않는다. `store_customers`, `store_memberships`, `complaints`, `reviews`를 연결하며 DB 이행은 없다. [V71](verification-scenarios.md).

**2026-12-10 M16 분석 산출물 영역:** `crm-ai-history.tsx`의 오른쪽 영역에서 대화 본문 렌더링을 제거하고 선택한 대화의 산출물 영역으로 전환했다. 현재 지수님 산출물 저장·조회 API가 없어 파일 목록·열기는 **미구현**으로 안내한다. 대화 본문은 별도 AI 대화 열기 흐름에만 남는다. 화면 선택 시 본문 조회를 반복하지 않는다. [V68](verification-scenarios.md).

**2026-12-10 M16 만료 카드 유지:** 분석 리포트의 AI 대화 목록은 `crm-ai-history.tsx` → `GET /stores/{store_id}/crm/ai-conversations/records` → `store_ai_conversation_categories.py` → `crm_ai_conversation_records`(0031)로 연결한다. 카드의 카테고리·명시 제목은 원문 세션과 별도로 남고, `ai_sessions`·`ai_messages`는 30일 정책대로 삭제된다. 다른 계정·매장 접근을 API에서 거부한다. 만료 카드에는 첫 시안의 연한 주황색 상태 배지를 보여주며 원문 로딩을 막는다. 분석 산출물 파일 조회는 **미구현**이다. [V67](verification-scenarios.md).

**2026-12-10 M13·M16/0030 점주 직접 입력 카테고리:** 아래 0029 시점의 고정 `매출·방문·예약/웨이팅` 분류를 대체한다. 매장 점주가 CRM 분석 리포트에서 이름을 직접 입력해 빈 카테고리도 저장하고, 이름 변경·삭제할 수 있다. 직원은 매장 카테고리를 읽고 **자기 AI 대화만** 분류·해제한다. `crm-ai-history.tsx` → `store_ai_conversation_categories.py`의 `/folders` GET/POST/PATCH/DELETE와 대화 `/category` GET/PUT/DELETE → `0030`의 `crm_ai_categories`, `crm_ai_conversation_categories.category_id`, 기존 `ai_sessions`·`ai_messages`를 연결한다. 카테고리 삭제는 대화 내용을 삭제하지 않고 미분류로 돌린다. 30일 대화 만료는 배정만 삭제하며 매장 카테고리는 남는다. [V66](verification-scenarios.md). 지수 담당 브리핑 산출물 장기 보관은 별도 미구현이다.

**2026-12-10 M13·M16 분석 리포트 재배치·AI 대화 분류:** 매장 B14~B17의 `crm-report.tsx`·`crm-analysis-report.tsx`는 `GET /stores/{store_id}/crm/daily-report`의 매장 현지 날짜별 `visits.arrived_at`, `payments.paid_at`, `payment_adjustments.occurred_at` 집계를 사용한다. 시간대 분석 미연결 칸을 제거하고 순매출(결제액−환불액)·방문 건수를 날짜별 세로 막대로 표시하며 기존 일별 방문·매출 표는 유지한다. 독립 AI 메뉴를 제거하고 분석 리포트 아래 `crm-ai-history.tsx`에 전체·미분류·매출·방문·예약/웨이팅 카테고리를 둔다. 기존 `GET /ai/sessions`·`GET /ai/sessions/{id}/messages`는 대화 원문을 조회한다. 별도 `store_ai_conversation_categories.py`의 `GET/PUT/DELETE /stores/{store_id}/crm/ai-conversations/...`는 작성 계정·매장 범위가 확인된 대화의 분류만 `0029`의 `crm_ai_conversation_categories`에 저장한다. 삭제/30일 만료된 대화의 분류는 FK cascade로 함께 삭제된다. 지수님이 맡은 **분석 브리핑 산출물의 30일 초과 보관**은 대화 분류와 별개이며 현재 API·저장소는 미구현이다. [V65](verification-scenarios.md).

**2026-12-10 M01·M05/C07 호출 유예시간 정정:** 1번 매장 운영 정책 설정·웨이팅 호출 흐름에서 매장이 선택한 유예시간을 `store_policies`의 발행/조회, `store_waitlist_calls`의 호출·입장/만료 판정과 CRM 목록, `store_visit_writes`의 POS 도착 목록에 동일하게 적용한다. `operating_policies`의 웨이팅 건별 정책 버전을 읽고 `pos_arrivals.call_expires_at`에 실제 만료 시각을 남긴다. 고정 10분 코드를 제거하며 새 마이그레이션은 필요 없다. [V64](verification-scenarios.md)의 3분 설정 저장→호출→CRM/POS 만료시각·만료 처리 검증을 따른다. 기존에 10분으로 덮어써 발행된 정책은 매장에서 다시 발행해야 한다.

**C04/C07 고객용 AI 웨이팅 조회** — 인원이 정해진 질문은 고객 화면과 같은 `waitlist-eligibility` 판정을 사용한다. 로그인 계정의 기존 대기 기록과 테이블 수용 조건을 반영하고 접수 가능 여부와 AI 등록 지원 여부를 분리한다. `tests/test_ai_stage05_reads.py`에서 고객에게 반환되는 값과 공유 서비스 호출을 확인한다.

**2026-12-09 C04/C07 웨이팅 버튼 API:** 1번 고객 매장 상세→웨이팅 신청 화면에 `GET /customer/stores/{id}`의 예약·웨이팅 정책 사용 여부와 `GET /customer/stores/{id}/waitlist-eligibility?party_size=`를 연결할 계약을 구현했다. `discovery`·`booking`이 `stores`·`operating_policies`·영업시간/예외·발행 배치도·테이블·차단/배정·활성 웨이팅을 읽고, 실제 신청은 기존 트랜잭션에서 다시 검사한다. 인원에 맞는 테이블 자체가 없으면 신청 불가다. [계약](../architecture/customer-waitlist-eligibility-2026-12-09.md)·[V60](verification-scenarios.md). 기석형님 고객 상세·웨이팅 화면에 자격 조회 API를 연결했다. 인원 변경·15초 간격 재조회·조회 실패·POST 실패 시 갱신을 처리한다. 웹 빌드는 통과했고 실제 브라우저 클릭 시연은 미검증이다.

**2026-12-11 C01 고객 화면 고정 카탈로그:** 수원 DB 가상 매장 10곳을 생성하던 시드 스크립트와 실행 안내를 제거했다. 고객 홈은 `customer-demo-restaurants.ts`의 읽기 전용 75곳을 유지하고, `stores`·예약·CRM과 연결하지 않는다. 실제 매장은 CRM 등록·공개 또는 카카오 검색으로 조회한다. [V49](verification-scenarios.md)·[V58](verification-scenarios.md).

**2026-12-09 AI READ 답변 품질 — C01·C02·C05·C07·M04·M05:** 고객·매장 질문→`POST /ai/sessions/{session_id}/messages`→`agent.py`/`harness.py` Tool 선택→기존 예약 슬롯·매장 예약·웨이팅·공개 메뉴 READ 서비스→개인정보 최소화 모델 입력→기존 카드 흐름을 재검수했다. `ai_sessions`·`ai_messages`·`ai_turns`, `stores`·`menu_items`·`reservations`·`waitlist_entries`의 기존 구조와 권한을 유지한다. 모델에 노출되는 중복 고객 Tool 이름을 줄이고, 명시적인 화면 이동 요청에만 `ui_action`을 제공하며, 원본 예약 시각·인원과 실제 대체 슬롯 중 답변에 필요한 사실을 모델 입력 앞에 배치했다. 카드의 원본 결과와 UI는 그대로 둔다. 서버 소유 매장·날짜·인원·시각 문맥을 후속 질문에서 이어 쓰되 다른 매장 문맥과 섞지 않는다. `tests/test_ai_agent.py`·`test_ai_stage05_reads.py` 및 격리 DB 자동화로 데이터 전달·권한·날짜를 검증했다. 실제 모델은 통제된 격리 시나리오와 실제 격리 DB의 빈 결과에 한정해 검증했으며, 브라우저 화면과 모든 질문 유형은 별도 확인이 필요하다.

**2026-12-09 고객 AI 대화 삭제·복원 보정 — C13:** 고객 AI 더보기 메뉴의 현재 대화 삭제→서버 `DELETE /ai/sessions/{session_id}`→`ai_sessions` 및 종속 `ai_messages`·`ai_turns` 삭제→`GET /ai/sessions` 재조회→가장 최근 대화 자동 복원 또는 빈 화면 흐름을 `apps/web/src/work-pages.tsx`, `ai-chat.tsx`, `ai-chat-parts.tsx`와 `apps/api/src/eatlog_api/domains/ai/sessions.py`에 연결했다. 새 대화 화면은 첫 사용자 메시지까지 세션을 만들지 않으며, 기존 빈 고객 세션은 DB에 보존하되 대화 목록에서는 제외한다. 격리 DB에서 빈 세션·연속 삭제·계정 소유권·DB 삭제 상태를 `tests/test_ai_sessions_db.py`로 검증했다. 브라우저 클릭·새로고침·로그아웃 후 화면 복원은 별도 확인이 필요하다.

**2026-12-09 고객 AI 조회 보정 — C01·C02·C04·C05·C07·C13:** 고객 AI 화면의 매장 탐색→메뉴·영업시간·정책→예약 가능 시간·후속 질문 흐름을 `apps/api/src/eatlog_api/domains/ai/agent.py`, `customer/store_reads.py`, `customer/extra_reads.py`, `sessions.py`, `read_views.py`와 `apps/web/src/ai-chat-parts.tsx`에 연결했다. 공개 `stores`·`menu_items.current_price`·`operating_hours`·`operating_exceptions`·`operating_policies`, 서버 소유 `ai_sessions`/`ai_turns`를 사용한다. 등록 매장 우선 검색, 10,000원 이하·미만 경계, 매장 현지 날짜·요일·인원·시각 검증, 빈 슬롯 결과 뒤 후속 질문 참조, 정책별 카드와 공개 정보 표시를 `tests/test_ai_agent.py`, `test_ai_stage05_reads.py`, `test_ai_store_isolated_integration.py`, `test_ai_sessions_db.py`에서 검증했다. 실제 브라우저 카드 표시와 모든 문장형 질문의 모델 동작은 별도 확인이 필요하다.

**2026-12-09 혜택 DB·API:** C09·C10·M07·M10의 매장별 회원 가입·조회·정정, POS 결제별 1% 적립·포인트 사용·가입 쿠폰, 부분·전액 환불 역처리를 `0024`와 API에 구현했다. 전화번호는 매장별 고유, 이름은 중복 허용이며 앱 계정 자동 연결·익명 가짜 회원은 없다. `store_customers`·`store_memberships`·`issued_coupons`·`payment_benefits`·`points_ledger`와 매장 CRM/POS·고객 혜택 화면의 연결은 [V56](verification-scenarios.md)와 [계약](../architecture/store-membership-demo-contract-2026-12-09.md)을 따른다. 프론트 화면·기존 중복 회원 병합·비활성 전환은 **미구현**이다.

**2026-12-09 프론트 연결:** M06/M13/M14/M10·C06~C07. `apps/web/src/crm-pos-pages.tsx`에서 POS 결제별 환불 가능액·환불액을 표시하고 환불 사유·금액·멱등 `source_key`를 전송한 뒤 방문 상세를 재조회한다. `crm-report.tsx`·`crm-analysis-report.tsx`·`crm-dashboard.tsx`는 결제액·환불액·순매출을 구분하고, 분석 화면은 7/30일 예약·유예 만료·확정 노쇼·취소 건수를 노출한다(노쇼율 미표시, 기존 확정 버튼 유지). `work-pages.tsx` 알림함은 앱 내 알림 조회·읽음 API에 연결하며 브라우저 푸시는 범위에서 제외한다. 백엔드 계약은 현재 체크아웃에 포함되었고 화면 코드는 병합되었으나, API·브라우저 연동 검증은 별도 확인이 필요하다. [V55](verification-scenarios.md).

**2026-12-08 시연 확장:** M06·M09·M13의 가상 POS 환불 API와 결제일/환불일 분리 집계, M14 예약 예정일 기준 노쇼 건수 API, A03·C06·C07의 로그인 회원 앱 내 알림 DB·API를 구현했다. 매장 B09·B14~B17 분석, 고객 알림함 화면은 기석 담당 후속 연결이며 현재 미구현이다. 멤버십·포인트·쿠폰은 2026-12-10 이후 정책 결정 대상. [계약](../architecture/demo-expansion-2026-12-08.md)·[V54](verification-scenarios.md).

**2026-12-08 매장 배치도·분석 리포트 통합:** M02·M06·M17/B20·B35 배치도 편집은 테이블과 좌표를 저장하고 기존 발행 API로 POS에 반영한다. 활성 배정으로 발행이 차단되면 서버 초안을 유지하고 기존 POS 배치를 보존한다. 도면 요소는 현재 브라우저 탭에만 보관한다. B09 분석 리포트는 기존 일일 리포트 API의 방문·방문 인원·결제액과 일별 상세를 최종 레이아웃에 표시한다. 격리 DB에서 POS 배치 반영, 활성 방문 중 발행 차단, 7일·30일 조회 및 상세 표시를 확인했다.

**2026-12-08 매장 CRM 목록 통합:** B03 웨이팅은 `waitlist_entries`의 모든 조회 상태를 한 표에서 표시하고 기존 10초 조회와 검색·처리·POS 연결을 유지한다. C12·M11 불편 접수는 기존 매장 조회 API의 `open`·`resolved`를 같은 상태 열에 표시하고, 제목·접수번호 검색과 접수 상세를 유지한다. 별도 복제 DB에서 현장·앱 대기 접수와 자동 갱신, 호출·입장·POS, 고객 취소 결과, 서로 다른 두 접수 상태의 동시 표시와 상세 조회를 검증했다.

**2026-12-08 C05·M04/CM 예약 내역·B02 예약 관리 취소:** 고객의 기존 `POST /customer/me/reservations/{reservation_id}/cancel`은 유지하되 고객 화면 버튼은 기석 담당으로 미구현 표시한다. CRM 예약 목록은 새 `POST /stores/{store_id}/reservations/{reservation_id}/cancel`에 사유를 보내고 `reservations.manage` 권한을 재검사한다. 확정·유예 만료 예약만 취소하며 `reservations` 상태·취소 시각, `seat_allocations` 차단 해제, `reservation_events` 사유·처리자를 한 트랜잭션으로 기록한다. 입장·노쇼는 취소 불가, 반복 요청은 중복 이벤트 없음. 현재 로컬 `mbc국밥`의 확정 예약은 사용자 지시 없이 취소하지 않았다. 새 엔터티·마이그레이션 없음. [V52](verification-scenarios.md).

**2026-12-08 M02·M06·M17/B20·B35 배치도 수정→POS 반영:** CRM 1B에서 테이블과 좌표를 저장하면 배치도 초안 저장 직후 발행을 시도한다. 성공하면 POS의 `GET /stores/{store_id}/visits/tables`가 새 발행 배치를 읽고, POS 화면도 주기적으로 재조회한다. `seat_allocations`에 진행 중 방문이나 미래 예약이 있으면 발행을 차단하고 초안을 유지하며 화면에 처리 방법을 알린다. POS에서 기존 `POST /stores/{store_id}/visits/{visit_id}/depart`로 실제 종료된 방문을 완료 처리할 수 있다. `visits`·`visit_events`와 주문·결제 이력은 보존한다. 로컬 `mbc국밥`의 결제 완료 방문 1건은 합계 확인 후 정상 완료 처리해 점유를 해제했다. 미래 확정 예약 1건의 배정은 유지되어 새 배치도는 아직 발행되지 않았으며, 예약 처리 후 재발행이 필요하다. 새 엔터티·마이그레이션 없음. [V51](verification-scenarios.md).

**2026-12-08 C05 고객 예약 시간·배치도 연결:** 1번 CM08~CM10의 매장→영업일·인원→가능 시간→좌석 배치→예약 흐름에 맞춰 `customer-booking-flow.tsx`가 `GET /customer/stores/{store_id}/reservation-slots`와 `reservation-floor-plan`을 순서대로 읽는다. 배치도는 기존 `floor_plan_versions`·`floor_plan_placements`·`seating_resources`의 좌표와 `seat_allocations` 가용 상태를 표시한다. 예약 확정은 기존 `POST /customer/me/reservations`를 사용하며 서버가 정책·좌석을 다시 검사한다. 새 엔터티·마이그레이션 없음. 로컬 공개 매장 `mbc국밥`의 API에서 실제 가능 시간과 배치도 3테이블 중 2개 가용을 확인했고 웹 빌드를 통과했다. 고객 브라우저 클릭과 예약 저장은 아직 미검증. [V40](verification-scenarios.md).

**2026-12-08 C01 고객 배너 배치:** `apps/web/src/customer-pages.tsx`에서 기존 메인 배너 3장·Swiper·버튼 동작을 유지하고 지역 선택·현재 위치 버튼, 제목·설명 문구만 배너 위로 옮겼다. 검색창은 배너 아래에 둔다. API·DB 엔터티 변경 없음. [V50](verification-scenarios.md).

**2026-12-08 C01 고객 메인 가상 카탈로그:** 사용자 지시로 홈의 고정 매장 분류를 지역에서 한식·중식·일식·양식·분식으로 바꾸고 각각 창작한 시드 15곳, 총 75곳을 표시한다. 카페 홈 탭은 제거하고, 기존 지역 선택은 C01 검색 화면으로 이동한다. 홈 가격대 탭도 같은 시드의 시연용 1인 가격대로 채운다. 프론트 읽기 전용 시드이며 `stores`·CRM·예약 엔터티와 연결하지 않고 새 마이그레이션은 없다. [카탈로그 계약](../architecture/customer-demo-catalog-2026-12-08.md)·[V49](verification-scenarios.md).

**2026-12-08 C02 카카오 장소 검색 연결:** 고객 홈 검색어→`apps/web/src/customer-booking-flow.tsx`의 매장 검색→`GET /customer/places/search`를 연결했다. 공개 EatLog `stores`·`menu_items` 검색 결과를 먼저 반환하고 카카오 `FD6` 음식점 결과를 실시간으로 붙인다. 술집은 유지, 카페는 이번 범위 밖이다. `source=eatlog`만 기존 C04 상세·예약으로, `source=kakao`는 카카오맵 링크로 분기한다. 카카오 데이터는 DB에 저장하지 않고 새 마이그레이션도 없다. 카카오 실호출·웹 프록시와 웹 빌드는 검증했다. **카카오 가상 상세·예약 및 고객 브라우저 조작은 미구현·미검증**이다. [검색 계약](../architecture/kakao-place-search-2026-12-08.md)·[V48](verification-scenarios.md).

**2026-12-07 4~6단계 백엔드 갱신(당시 상태):** C07·M05는 기존 웨이팅 신청→호출→만료·재호출→입장 API에 반복 가능한 `_test` DB 가상 대기 시드 `scripts/seed_waitlist_demo.py`를 추가했다. C08·M06·M08~M09는 실방문·결제 기반 `GET /stores/{store_id}/crm/summary`를 추가했다. C12·M11은 `complaints`·`complaint_messages`·`complaint_events`를 `0016`에 추가하고 고객 본인·매장 권한을 분리한 접수/조회/답변/종결 API를 구현했다. CX02는 `0017`의 `reviews`·`review_uploads`·`review_media`·`review_revisions`와 리뷰 이미지·작성·수정·삭제·조회 API를 구현했다. 고객 방문 기록, CRM 웨이팅·방문·불편 처리, 고객 리뷰 화면은 [1번 와이어프레임 대조](wireframe-reconciliation.md)의 화면 흐름에 대응한다. [4~6단계 백엔드 계약](../architecture/customer-feedback-backend-stage-4-6.md)과 [V41](verification-scenarios.md)을 참고한다. 2026-12-08에는 CX02 매장 공개 답변 API·고객 매장 상세/CRM 화면 연결을 추가했다. 브라우저 연속 시현은 미검증이다.

**2026-12-07 C05~C06·M02~M04 3단계 예약·좌석 설정 연동:** 고객 `reservation-slots`는 점주가 저장한 영업시간·날짜 예외·예약 간격/체류 정책·발행 배치도·테이블 정원/점유를 읽어 현지 영업 날짜별 가능한 시각과 테이블 수를 제공한다. CRM 전화 예약 테이블 조회는 현재 발행 배치도의 활성 테이블만 표시한다. 기존 `reservation-floor-plan`과 고객 예약 신청은 지난 시각을 거부하고, 신청·변경·CRM 전화 예약은 저장 시 정책·배치·좌석 충돌을 재검사한다. `operating_hours`·`operating_exceptions`·`operating_policies`·`floor_plan_versions`·`floor_plan_placements`·`seating_resources`·`seat_allocations`·`reservations`·`reservation_events`를 재사용하며 새 마이그레이션은 없다. [3단계 계약](../architecture/reservation-settings-stage-3-contract.md)·[V40](verification-scenarios.md). 고객 시간 선택 화면과 CRM 연속 브라우저 시현은 미구현이다.

**2026-12-07 웨이팅 디자인 대조 (B03·B04·B35, C07·M04~M06):** B03의 목록과 실시간 현황은 C07·M04~M06의 기존 매장 웨이팅 API를 사용한다. 현장 등록과 앱 접수는 같은 `waitlist_entries` 목록에 표시하며, 호출과 입장은 기존 `seat_allocations` 및 `visits`를 통해 B04·B35의 POS 방문으로 연결한다. 격리 DB에서 현장·앱 접수, 자동·수동 조회, 조회 실패 후 재시도, 호출, 입장과 POS 연결을 확인했다. 매장 QR 접수, 정보 변경 및 매장 측 취소는 미연결 상태다.

**2026-12-07 대시보드·예약/좌석 디자인 대조 (B01·B02, M02·M04~M06):** `EatLog_CRM_Dashboard_Reservations.pdf` 기준으로 기존 매장 예약·웨이팅·방문·POS 좌석 API의 조회 결과를 대시보드에 표시한다. 집계 미연결·조회 오류와 정상 0건을 구분한다. 전화 접수·입장→POS 흐름은 `reservations`, `seat_allocations`, `visits` 기존 계약을 유지한다. 좌석 탭은 발행된 배치도를 읽고 편집은 기존 매장 설정 1B로 연결한다. [V22·V26](verification-scenarios.md)

**2026-12-07 매장 설정 디자인 대조 (M01~M03, B20):** `EatLog_CRM_Store_Settings.pdf` 마지막 페이지 기준으로 1A~1E 조회·수정, 1F 초기 준비 및 고객 공개 화면을 정리했다. 매장 기본 정보와 운영 데이터는 기존 매장 설정 API·엔터티를 사용한다. 1B 삭제 확인은 초안에서 배치를 제외하며 등록 테이블과 기존 예약을 보존한다. 매장 대표 사진·분류·연락처·소개는 설정 API에서 지원하지 않아 입력을 추가하지 않았다. 기존 [V25·V34·V35·V38·V39](verification-scenarios.md) 흐름에 맞춰 설정 조회·저장·발행·권한 경계를 유지한다.

**2026-12-07 M01·C02·C04/B20·CM03 2단계 공개·검색:** 점주 `POST /stores/{store_id}/settings/publication`은 1F 준비 검사와 매장 잠금 후 `stores.is_published`를 전환하고 `store_publication_events`에 한 번 기록한다. 미준비·타 매장·직원은 거부하며 재요청은 중복 이력을 만들지 않는다. CRM 매장 설정 상단은 점주 전용 공개 버튼·상태를, 1F 탭은 준비 항목을 표시한다. 기존 고객 검색·상세 API는 공개 활성 매장만 조회하므로 공개 후 매장명·활성 메뉴명 검색과 상세에서 같은 `store_id`가 노출된다. 고객 홈 검색어 Enter는 실제 검색 화면에 전달한다. 고객 홈의 고정 예시 매장·추천·혜택은 제거했다. [2단계 계약](../architecture/store-publication-stage-2-contract.md)·[V38·V39](verification-scenarios.md).

**2026-12-08 C02 고객 검색 제출·상태 표시:** 고객 홈 검색은 Enter·검색 버튼·헤더 검색 아이콘으로 검색 화면에 검색어를 전달한다. 검색 화면은 기존 `GET /customer/stores?q=` 응답(`stores.id`·`name`·`address`)을 표시하고 각 결과를 같은 ID의 상세 화면으로 연결한다. 검색 중·초기·빈 결과·오류 및 재시도 상태를 구분한다. API 계약상 공개 활성 매장과 매장명/판매 중 메뉴명 일치만 검색하며 위치순·추천 검색은 포함하지 않는다. [공개·검색 계약](../architecture/store-publication-stage-2-contract.md), [V39](verification-scenarios.md).

**2026-12-08 C01 고객 위치·매장 탐색:** 홈 섹션 “오늘 뭐 먹지?”는 후속 사용자 결정에 따라 음식 종류별 가상 시드를 표시한다. 지역명·허용한 현재 위치는 검색 화면의 `GET /customer/discovery/stores`에 보내 공개 EatLog 매장을 조회한다. 이 API의 `category` 필터는 매장·활성 메뉴의 `food_categories.name` 연결을 재검사하며 기본 분류·배정 데이터가 없으면 결과가 비어 있을 수 있다. 예약·웨이팅 내역 화면은 `GET /customer/me/reservations`와 `/customer/me/waitlist`를 함께 조회한다. [V44](verification-scenarios.md)·[V49](verification-scenarios.md).
**2026-12-08 고객 메인 가격대별 UI:** 네 가격대 탭과 Swiper는 시연용 가격대가 부여된 읽기 전용 가상 매장 목록을 표시한다. 인기 순위·실제 메뉴 가격은 주장하지 않는다. [V49](verification-scenarios.md).
**2026-12-08 고객 메인 매장 목록 데이터 원칙 변경:** 이전에는 지역별 실제 공개 매장만 홈에 표시했으나, 사용자 후속 결정으로 홈은 5개 음식 종류의 독립 가상 시드를 표시한다. 지역별 실제 공개 매장 목록은 검색 화면의 `GET /customer/discovery/stores`로 계속 조회한다. 시드는 CRM·예약 데이터로 취급하지 않는다.
**2026-12-08 고객 메인 헤더:** 오른쪽에 이용 기록(기존 `history`)과 알림함 진입 아이콘을 제공한다. 알림함 라우트는 있으나 고객 알림 조회 API는 아직 없어 준비 중 상태를 표시한다.
**2026-12-08 고객 메인 배너·카테고리 탐색:** 헤더 바로 아래 EatLog 로컬 SVG 배너 3장을 Swiper로 표시한다. 배너 래퍼는 고객 화면 폭 안에서 클리핑하고 중앙 배너 양옆에 이전·다음 배너 일부를 노출한다. “오늘 뭐 먹지?” 카테고리 탭과 매장 순위 페이지도 Swiper로 가로 드래그·터치 이동한다. 탭 선택 때 매장 목록 필터가 바뀐다.

**2026-12-07 A01·A02 인증 상태 조회 타임아웃:** 웹의 인증 API 요청이 12초 내 응답하지 않으면 로딩을 종료하고 API 실행 상태·프록시 포트를 확인하라는 메시지를 표시한다. OAuth/DB 스키마와 마이그레이션은 변경하지 않았다. [V37](verification-scenarios.md)는 미실행이다.

**2026-12-07 1E 운영 정책 UI 연결:** M03의 예약/웨이팅 사용 여부, 예약 간격·체류시간, 예약 입장·웨이팅 호출 유예, 즉시/미래 적용 선택을 CRM 설정에서 입력한다. `GET/POST /stores/{store_id}/settings/policies`로 현재·예정 버전 조회, 발행 전 검토, 저장 후 재조회와 같은 내용 재시도 키를 연결했다. 미래 시각은 매장 시간대로 해석하며 기존 예약의 `policy_id`는 유지된다. 웹 빌드 통과, 점주 브라우저 저장 시현은 남았다. [V36](verification-scenarios.md).

**2026-12-07 M01/B20 1F 공개 준비 검사:** `GET /stores/{store_id}/settings/publication-readiness`가 `stores`·`seating_resources`·`floor_plan_versions`/`floor_plan_placements`·`menu_items`·`operating_hours`·`operating_policies`의 실제 상태를 읽는다. 기본 정보와 각 필수 항목 1개 이상, 현재 발효 배치도·정책을 검사해 미충족 단계와 수량을 반환한다. 매장 소속·읽기 권한을 API에서 재검사하고, 이미 준비된 공개 매장의 마지막 메뉴·테이블·영업 구간 제거는 트랜잭션에서 409로 거부한다. `is_published`는 변경하지 않으므로 고객 C02/C04 검색·상세 404 경계와 2단계 점주 공개는 아직 별개다. [1F 계약](../architecture/store-publication-readiness-1f-contract.md)·[V35](verification-scenarios.md).

**2026-12-07 M01·M04·M05/C05·C07 1E 백엔드:** CRM 설정 B20의 `GET/POST /stores/{store_id}/settings/policies`에서 예약·웨이팅 운영 정책을 새 버전으로 발행한다. `operating_policies`와 `0014`의 중복 구간·재시도 제약, 기존 `reservations.policy_id`·`waitlist_entries.policy_id`를 사용한다. 새 신청은 현재 효력 버전을 선택하고 기존 건은 기존 버전 값을 유지한다. 직원 권한·타 매장 접근을 API에서 검사한다. 1E 편집 화면은 초안만 있고 API 미연결이며 1F 준비 검사와 2단계 점주 공개 API는 별도 구현이다. [1E 계약](../architecture/store-policies-1e-contract.md)·[V34](verification-scenarios.md).

**2026-12-07 A01·A02 로그인 개발 환경 동기화:** `apps/web/vite.config.ts`는 실행 셸 위치와 관계없이 `apps/web/.env`의 `EATLOG_API_PROXY_TARGET`을 읽어 `/api/auth/*`를 각자 API 포트로 전달한다. `social.py`의 콜백은 루트 `.env`의 `EATLOG_API_PUBLIC_URL`과 제공자 콘솔 등록 URI가 일치해야 한다. `auth_oauth_flows`·`auth_identities`·`auth_sessions` 구조는 그대로이며 마이그레이션은 추가되지 않았다. [환경 인계](../team/login-environment-handoff-2026-12-07.md)와 [V33](verification-scenarios.md) 참조.

**2026-12-07 1A~1D 동기화 보완:** M01/B20의 매장명 저장·재조회 결과를 CRM 제목과 POS 모달 제목에 전달한다. M03·M04/B35의 `GET /stores/{store_id}/pos/hours`는 CRM 설정의 동일 영업·브레이크/날짜 예외에 매장 시간대·현지 날짜·현재 영업 상태를 더해 POS 상단 요약과 전체 일정 팝오버에 표시한다. C04의 공개 매장 상세는 `GET /customer/stores/{store_id}`의 활성 메뉴·작은 이미지·주간 영업시간·날짜 예외를 사용한다. `stores`·`operating_hours`·`operating_exceptions`·`menu_items`·`media_assets`를 새 테이블 없이 연결하며 비공개 매장 404와 매장 권한을 유지한다. [1A](../architecture/store-settings-1a-contract.md)·[1C](../architecture/store-menu-1c-contract.md)·[1D](../architecture/store-hours-1d-contract.md) 계약 참조.

**2026-12-07 M04·M06·M17 POS 화면 동선:** CRM 사이드 메뉴의 `방문·주문` 진입을 제거하고, 매장 AI 버튼 위의 `POS` 버튼과 예약·좌석 화면의 방문 연결 동작으로 가상 POS 모달을 연다. 모달에는 발행된 테이블 배치도와 실제 메뉴를 좌우로, 메뉴 바로 아래에 분할 결제를, 방문 상태 목록은 맨 아래에서 테이블 배치도 카드와 같은 폭으로 표시한다. 별도의 가상 예시 화면은 제거했다. 사용 순서는 `?` 버튼을 눌렀을 때만 펼쳐진다. 기존 `store_visit_writes`·`store_crm` API와 `visits`·`sales_orders`·`payments`를 그대로 사용한다. 1440px 브라우저에서 모달 열기, 안내 펼치기, 카드 배치, 사이드 메뉴 POS 제거를 확인했다.

**2026-12-07 M04·M06·M17 결제 완료→테이블 해제:** `store_visit_writes.record_payment`는 방문의 모든 취소되지 않은 주문이 전액 결제된 마지막 요청에서 결제·방문 완료·좌석 차단 해제·이벤트를 같은 트랜잭션으로 저장한다. POS는 `visit_completed` 응답 후 테이블 배치도와 방문 목록을 즉시 재조회한다. 다중 주문의 첫 전액 결제·부분 결제는 좌석을 유지하며 동일 키 재시도는 중복 종료를 만들지 않는다. [V29](verification-scenarios.md)에서 API·DB·브라우저를 검증했다.

**2026-12-07 M01·M04·M06·M17 및 C05 최신 연결:** 매장 설정의 활성 `menu_items`를 `GET /stores/{store_id}/pos/menu`로 POS에 방문 선택 전부터 이름·가격·이미지 카드로 표시한다. 테이블 방문 후 메뉴 ID·수량 주문은 `store_visit_writes`가 서버 가격으로 계산한다. POS 현장 방문은 영업시간 미설정 매장에서도 `visits`·`seat_allocations`를 저장해 CRM 방문 목록에 표시하며, 확인된 `store_customers`만 선택 연결하고 익명은 그대로 둔다. 고객 예약 API는 매장 예약 목록에 자동 유입되고 실제 입장 전 방문을 만들지 않으며, 입장 후 같은 방문 ID로 POS를 연다. 브라우저·API 검증은 [V27·V28](verification-scenarios.md). 현재 개발 매장의 고객 공개·예약 정책은 별도 단계다.

**2026-12-07 M02·M04·M17 POS 테이블 표시·인원 기록:** `CrmPosPages`는 발행한 `floor_plan_placements`의 좌표와 `seating_resources`의 정원을 실제 POS 배치도에 표시한다. 빈 테이블 클릭→인원 입력→`store_visit_writes`의 현장 방문 생성으로 `visits`와 차단 `seat_allocations`를 함께 저장한다. 이용 중인 테이블은 같은 API가 반환한 `visit_id`·실제 `party_size`를 표시하며, 예약·호출 보류는 이용 중으로 표시하지 않는다. [V26](verification-scenarios.md)에서 브라우저와 DB 결과를 검증했다. 이전 `POS 화면 미구현` 기록은 이 변경 전 상태다.

**2026-12-07 M01·M02·M03·M06 최신 연결 상태:** 기존 `CrmStoreSettings` 1A~1D의 저장 버튼을 매장 설정 API에 연결하고 저장 후 서버 값을 재조회한다. 1B는 자유 좌표 배치도 초안·발행 후 같은 매장의 POS 테이블 조회로 확인한다. 1C 메뉴는 저장 후 POS 활성 메뉴 조회와 POS 주문 메뉴 선택에 반영된다. 1D는 주간 영업시간 및 날짜 예외를 화면에서 저장한다. 전용 테스트 DB의 실제 브라우저 흐름과 [V25](verification-scenarios.md)로 검증했다. 아래의 `화면 미연결` 표기는 연결 전 단계 기록이며 고객 공개 화면, POS 배치도 시각화, POS 영업시간 표시까지 완료됐다는 뜻은 아니다.

**2026-12-07 기석 프론트 인수 대조:** 원격 `main`의 `490e5e1`에서 `CrmStoreSettings` 1A~1D 화면 초안을 작업 폴더에 반영했다. 개발 미리보기 `?preview=crm-settings`는 인증·API 없이 입력 상태만 보여준다. 1A 저장/진행 조회, 1B 테이블·배치도 저장/발행, 1C 메뉴·이미지·판매/영구 삭제와 POS 메뉴 조회, 1D 영업시간 저장/재조회는 **모두 화면 API 미연결**이다. 백엔드 계약과 화면 필드 차이는 [V24](verification-scenarios.md)에 기록한다. 화면 틀은 기능 완료로 간주하지 않는다.

**2026-12-07 M02 화면 보정:** 1B 설정의 고정 12칸 임시 격자를 자유 좌표 캔버스로 교체했다. 드래그·직접 좌표/크기 입력은 브라우저 임시 상태에서 동작하며, 저장·발행과 POS 반영은 미구현이다. [V24](verification-scenarios.md)에서 시연 결과를 구분한다.

**2026-12-07 M01·M06·C04/1C 백엔드 부분 구현:** `store_menu`의 매장 메뉴/가격/판매 상태 API와 POS 활성 메뉴 조회, `store_media`의 이미지 업로드·접근 경계를 기존 `menu_items`·`media_assets`·`sales_order_items`에 연결했다. 공개 매장 상세의 활성 메뉴에는 작은 이미지 URL을 제공한다. [1C 계약](../architecture/store-menu-1c-contract.md)과 [V23](verification-scenarios.md)에서 DB·파일 저장·검증을 추적한다. 테스트 DB 검증 통과, CRM/POS/고객 화면 연결은 **미구현**이다.

**2026-12-07 M02/1B 백엔드 부분 구현:** 매장 설정 B20의 테이블·배치도 저장/발행을 `store_layout` API와 기존 `seating_resources`·`floor_plan_versions`·`floor_plan_placements`·`seat_allocations`에 연결했다. 가상 POS의 테이블 목록은 현재 발행된 배치도만 읽도록 보정했다. [1B 계약](../architecture/store-layout-1b-contract.md)과 [V23](verification-scenarios.md)에 경계와 검증을 기록했다. 새 마이그레이션은 없다. **테스트 DB 검증 통과, CRM/POS 화면 연결 미구현**이다.

**2026-12-07 M01/1A 백엔드 부분 구현:** CRM 설정(B01/B20)의 매장 기본 정보·진행 상태를 `store_settings`의 `GET/PATCH /stores/{store_id}/settings`에 연결했다. 기존 `stores`·`store_staff`·설정 엔터티를 재사용하고 새 마이그레이션은 없다. [1A 계약](../architecture/store-settings-1a-contract.md)과 [V23](verification-scenarios.md)에 요청/응답·권한·검증 경계를 기록했다. **테스트 DB 검증 통과, 프론트/POS 화면 연결 미구현**이며 첫 병합은 1D 완료 후다.

**2026-12-04 다음 단계 사양(작성 당시 기준):** [매장 설정→공개·검색→예약·웨이팅→이용기록→불편 접수·리뷰 사양서](../architecture/crm-customer-next-phase-spec-2026-12-04.md)는 M01~M05·M06·M08~M09·M11, C02~C08·C12, CX02를 1번 화면 흐름과 2번 배치 참고안에 대조한다. `stores`·`menu_items`·`operating_hours`·`operating_policies`·`seating_resources`·`floor_plan_versions`·`reservations`·`waitlist_entries`·`visits`·`complaints`와 리뷰 후보 엔터티, [V23](verification-scenarios.md)을 연결한다. 2026-12-07 현재 설정 1A~1C 백엔드만 부분 구현했고 해당 화면, 공개·불편 접수·리뷰 API/화면은 **미구현**이다. 현재 예약/웨이팅/방문 API의 연결 상태는 아래 기록과 구분한다.
**2026-12-07 고객 하단 내비게이션 통일:** C01·C02·C05~C07의 홈(`customer-pages.tsx`), 검색/예약/웨이팅(`customer-booking-flow.tsx`), 기타 고객 화면(`work-pages.tsx`)이 `customer-bottom-nav.tsx` 공통 푸터와 현재 페이지별 선택 상태를 사용한다. 화면 라우팅만 변경하며 API 모듈·데이터 엔터티는 변경하지 않았다. [V31](verification-scenarios.md)은 미실행이다.

**2026-12-07 고객 로고 통일:** 고객 메인(C01), 검색·매장 상세·예약·웨이팅(C02·C05~C07), 기타 고객 화면이 `customer-brand.tsx`의 같은 EatLog 로고 컴포넌트와 서체·크기 스타일을 사용한다. 화면 표시만 변경하며 API·데이터 엔터티는 변경하지 않았다. [V32](verification-scenarios.md)은 미실행이다.

**2026-12-07 1A~1D 프론트엔드 화면 초안:** `apps/web/src/crm-store-settings.tsx`를 `CrmWorkspace`의 `매장 설정`에 연결해 기본 정보/진행 상태(M01), 테이블·배치도(M02), 메뉴·가격(M01), 영업시간·예외(M01)를 빈 상태의 입력 화면으로 구성했다. 개발 서버의 `?preview=crm-settings`는 인증/API 요청 없이 이 화면을 확인한다. 임의 사업장/메뉴/시간 샘플은 두지 않으며, 입력과 추가 행은 브라우저 상태에만 있고 API 저장은 없다. POS의 수동 메뉴 UUID 입력은 비활성 메뉴 선택 UI로 바꿨다. `stores`, `seating_resources`, `floor_plan_versions`, `floor_plan_placements`, `menu_items`, `operating_hours`, `operating_exceptions`의 기존 엔터티를 대상으로 하나, 이 작업에는 조회·저장 API 연결이 없다. 동규의 계약/API 준비 후 저장→재조회·권한·오류 연결을 진행한다. [검증 시나리오](verification-scenarios.md)의 V24는 미연결 화면 확인 시나리오이며 미실행이다.

**2026-12-04 다음 단계 사양(구현 전):** [매장 설정→공개·검색→예약·웨이팅→이용기록→불편 접수·리뷰 사양서](../architecture/crm-customer-next-phase-spec-2026-12-04.md)는 M01~M05·M06·M08~M09·M11, C02~C08·C12, CX02를 1번 화면 흐름과 2번 배치 참고안에 대조한다. `stores`·`menu_items`·`operating_hours`·`operating_policies`·`seating_resources`·`floor_plan_versions`·`reservations`·`waitlist_entries`·`visits`·`complaints`와 리뷰 후보 엔터티, [V23](verification-scenarios.md)을 연결한다. 신규 설정/공개/불편 접수/리뷰 API·화면은 **미구현**이며 현재 예약/웨이팅/방문 API의 연결 상태는 아래 기록과 구분한다.

**2026-12-04 예약·웨이팅→CRM→POS 화면 연결:** 고객 검색·좌석 선택·예약·웨이팅 신청·본인 예약 목록(C02·C05~C07, CM03·CM08~CM14)을 `customer-booking-flow.tsx`에서 기존 `discovery`·`booking` API에 연결했다. 매장 B02·B03·B04·B35(M04·M05·M06·M08)는 `crm-booking-pages.tsx`에서 앱 예약/웨이팅 자동 목록, 전화 예약 이름·연락처 접수, 현장 익명 웨이팅 접수, 호출·입장 버튼을 `store_reservation_writes`·`store_waitlist_calls`에 연결했다. 예약·호출 자체는 `reservations`·`waitlist_entries`·`seat_allocations`에만 남고, 실제 입장 시 `visits`가 생성되어 `CrmPosPages`의 실방문 목록에 표시된다. POS는 익명 현장 착석을 `store_visit_writes`로 직접 등록할 수도 있다. 전화/익명 접수는 `booked_by_account_id`·`store_customer_id`를 임의 생성하지 않는다. [V22](verification-scenarios.md)에서 API·DB 경계를 검증했다. 브라우저의 실제 고객/직원 계정 왕복 시현과 배치도/메뉴 설정 UI는 추가 확인이 필요하다.

**2026-12-04 M06/B35 POS 진입 보정:** `work-pages.tsx`의 CRM 방문·주문 메뉴를 `가상 POS · 방문/주문`으로 표시하고 대시보드 바로가기와 모바일 가로 메뉴를 추가했다. 같은 `CrmPosPages`와 `visits`·`sales_orders`·`payments` 흐름을 사용하며 웹 빌드로 확인했다. 모바일 브라우저 직접 시현은 남아 있다.

**2026-12-04 A01~A02 로그인 상태 표시 수정:** 1번 공통 진입·고객 홈 C01·C02·C24·C34와 매장 전환 B38에서 `social.callback`→`auth_sessions` HttpOnly 쿠키→`auth/me`→`main.tsx` 세션 라우팅→`customer-pages.tsx` 홈 상단 계정/매장 전환 버튼을 연결했다. 로그인 상태에서 `page=login`·`page=signup`으로 재진입하지 않고 고객 홈으로 돌린다. `store_staff` 소속이 없으면 매장 등록 화면으로, 있으면 접근 검사 뒤 CRM으로 분기한다. [V01](verification-scenarios.md)의 제공자 공통 콜백·세션·매장 접근 통합 테스트와 웹 빌드를 확인했다. 실제 Google·Naver·Kakao 제공자 왕복은 계정별 현장 시현이 남아 있다.

**2026-12-04 CRM·가상 POS 6~7단계 갱신:** 1번 와이어프레임 CM15·B04·B07·B35의 C08·M04·M06~M09·M17을 `store_reservation_writes`·`customer_crm`·`store_crm`·`store_visit_writes`와 `visits`·`visit_customers`·`sales_orders`·`sales_order_items`·`sales_order_events`·`payments`·`payment_customer_attributions`에 연결했다. `0012`는 결제 전 주문 수정·취소 이력을 보존한다. [V21](verification-scenarios.md)에서 예약부터 퇴장까지 같은 방문 ID, 익명·권한·동시 좌석 요청·재시도·첫 결제 후 변경 거부를 API/DB로 검증했다. 화면·환불·직원 기본 역할표는 미구현이다. [팀원 인계서](../team/crm-pos-backend-handoff-2026-12-04.md)에 요청·응답과 실행법을 기록했다.


**2026-12-04 주문·결제 4~5단계:** 1번 B35·CM15·B07 흐름의 M06·M17·C08·M09에서 `store_visit_writes` 주문은 `menu_items`의 같은 매장 활성 가격으로 계산하고 `sales_order_items`에 메뉴·가격 스냅샷을 저장한다. 결제는 `payments`와 `payment_customer_attributions`를 한 트랜잭션에 저장하고, `store_crm`의 방문 전체/개인/미귀속 금액과 `customer_crm`의 본인 금액을 분리한다. `source_key` 재시도·초과·타 방문 고객 거부를 [V21](verification-scenarios.md)에서 검증했다. 주문 수정·취소는 6단계에서 구현했고 환불·화면 연결은 미구현이다.

**2026-12-04 방문·CRM 2~3단계 기록:** 1번 CM15·B04·B07 흐름의 C08·M04·M06·M09에서 예약 입장 `store_reservation_writes`→`store_customers`·`visits`·`visit_customers` 동시 저장, 고객 본인 `customer_crm` 조회, 매장 `store_crm` 방문·고객·메모 조회/쓰기를 연결했다. `0011`은 방문 당시 확인 계정을 보존하며 직원 확인자와 고객 소유자를 분리한다. [V21](verification-scenarios.md)의 방문 ID 일치·권한·노쇼 제외 일부를 API/DB에서 검증했다. 이후 개인 결제 귀속·메뉴 ID 주문은 위 4~5단계에서 연결했다. CRM 화면·환불은 미구현이다.

**2026-12-04 DB 1단계 기록:** C08·M04·M06~M09·M17의 `0010_visit_payment_attribution.sql`에 방문당 대표 고객 유일 제약과 결제별 같은 주문·방문·매장 고객 귀속 FK를 추가했다. 이후 예약 입장·고객 이력·CRM API는 2~3단계, 결제 귀속 API는 4~5단계에서 연결했다. 화면 연결은 **미구현**이다.

**2026-12-04 CRM·POS 공통 계약:** 1번 와이어프레임 CM15·B04·B07·B35 흐름의 C08·M04·M06~M09·M17을 [공통 계약](../architecture/crm-pos-handoff-contract-2026-12-04.md)에 연결한다. 예약 입장 `store_reservation_writes`·고객 이력 `customer_crm`·매장 CRM `store_crm`·주문/결제 `store_visit_writes`와 `store_customers`·`visits`·`visit_customers`·`menu_items`·`sales_orders`·`sales_order_events`·`payments`·`payment_customer_attributions`·`store_staff`를 [V21](verification-scenarios.md)에 함께 대조한다. 직원별 기본 역할표·환불·화면은 후속 범위다.

**2026-12-04 A01~A02 변경:** Google·Naver·Kakao 가입·로그인만 목표로 하고 mock 동일인 확인은 유지한다. 세 제공자 시작·콜백·가입·연결 API와 공통 시작·첫 가입·기존 계정 연결 화면은 연결했으며 전환은 **부분 구현**이다. Kakao 신규 가입 1건을 개발 DB에서 확인했고 Google·Naver 실제 왕복과 기존 로컬 계정 3개의 연결은 남았다. [단계별 사양서](../architecture/social-only-auth-transition.md)에 따라 A01 화면, `auth`·`social` API, `accounts`·`auth_identities`·`account_person_keys`·`auth_sessions`·`store_staff`, [V01](verification-scenarios.md)을 함께 검증한다.

[Notion 유즈케이스](https://app.notion.com/p/42ae13efd56881b3a8f0e5180ea23319)의 ID·이름을 보존하고 [논리 ERD 기능–엔터티 대응표](https://app.notion.com/p/42ae13efd56881c88157d4a728e86bcf)를 연결했습니다. 화면 칸은 [고객 화면](https://app.notion.com/p/42ae13efd568802b8615db080887f46e)과 [매장 화면](https://app.notion.com/p/42ae13efd56880c1bf07e10bb4a2c523)에 대한 **영역 수준 안내**입니다. API 모듈 칸은 도메인 분류이며 실제 라우트·DB 연결 여부는 구현 상태와 계약 문서를 확인합니다. 검증 시나리오는 [시나리오 목록](verification-scenarios.md)을 참조합니다.

A01~A02의 응답·데이터·권한 계약은 [공통 인증 계약](../architecture/auth-contract.md)에 기록했다. [인증 구현 현황](../architecture/auth-implementation.md)에 가상 인물 시드·물리 스키마·API와 검증 범위를 기록했다. 이 학원 프로젝트의 본인확인은 mock만 사용한다. C05~C07·M04~M05의 호출 좌석·상태·화면·DB·검증은 [자리·시간·상태 계약](../architecture/seat-time-state-contract.md)에 연결한다.

| ID | 유즈케이스 | 화면 영역 | API 모듈 제안 | 논리 ERD 주요 엔터티 | 구현 상태 |
| --- | --- | --- | --- | --- | --- |
| A01 | 회원가입·로그인 | 공통 계정·모드 · 로그인/가입 UI 시안 | auth, social | accounts, auth_identities, account_profiles, identity_verifications, auth_mock_people, account_person_keys, auth_sessions | 부분 구현: 웹 시작 화면의 카카오·네이버·구글 버튼을 같은 너비의 세로형 브랜드 버튼과 한글 문구로 구성하고 각 `/auth/{provider}/start`에 연결. 소셜 첫 가입·명시적 연결·세션 API와 개발용 로컬 이전 경로를 제공. [V01](verification-scenarios.md)의 가짜 제공자 통합 테스트와 Kakao 신규 가입 1건을 확인. Google·Naver 실제 왕복과 Kakao 재로그인은 미검증 |
| A02 | 고객·매장 모드 전환 | 공통 계정·모드 → 매장 등록·선택 → CRM | auth, store_onboarding | accounts, stores, store_staff, store_registration_requests | 부분 구현: 신규 계정 매장 등록과 owner 소속 원자적 저장, `/auth/me` 재조회·접근 검사 후 CRM 진입 및 비공개 경계 검증. 직원 합류·공개 전환은 미구현. [사양](../architecture/store-onboarding-crm-contract.md), V20 |
| A03 | 계정·알림 설정 | 고객 알림함 | accounts, notifications | accounts, notifications(0023); 설정 확장은 미구현 | 부분 구현: 본인 알림 조회·읽음 API와 웹 알림함 화면 연결. 알림 설정·브라우저 푸시는 미구현. [V54](verification-scenarios.md)·[V55](verification-scenarios.md) 2026-12-10 마이페이지 UI 개편(활동 요약·메뉴 그룹, 미연결 기능은 `준비 중`) [V63](verification-scenarios.md). |
| C01 | 주변 음식점 탐색 | 고객 메인·검색 화면 | discovery | stores, food_categories, store_food_categories, menu_items | 부분 구현: 고객 홈의 음식 종류·가격대별 75곳은 읽기 전용 고정 목록이다. 지역·현재 위치의 공개 매장 조회와 카카오 장소 검색은 별도 흐름이다. 수원 DB 가상 매장 10곳 시드는 2026-12-11 폐기했다. 실제 등록 매장만 공개·검색·상세·예약 API와 연결한다. [V44](verification-scenarios.md)·[V49](verification-scenarios.md)·[V58](verification-scenarios.md) |
| C02 | 음식점·메뉴 검색 | 고객 홈·검색·매장 상세 | discovery | stores, menu_items | 부분 구현: 공개 활성 매장을 매장명/판매 중 메뉴명으로 검색하고 검색어 전달·검색/빈/오류 상태·상세 이동 연결. 음식 카테고리·위치 기반 검색·행동 이벤트 미구현. [V39](verification-scenarios.md) |
| C03 | 맞춤 추천 확인 | 고객 화면·마이페이지 | discovery | behavior_events, food_preferences, visit_time_preferences, recommendation_runs, recommendation_items, visits, sales_order_items, item_customer_attributions, promotions | 미구현 |
| C04 | 음식점 상세 확인 | 고객 화면·마이페이지 | discovery, store_hours | stores, store_images, menu_items, operating_hours, operating_exceptions, operating_policies | 부분 구현: 공개 매장 상세 API가 1D 영업시간·예외를 읽는다. 고객 상세 화면 `customer-store-detail.tsx`(홈/불편접수/메뉴/사진/리뷰/매장정보 탭, 오늘 영업시간, 공개 리뷰 기반 평점·사진, 하단 예약·웨이팅 바) 연결. 매장 사진(`image_urls`)은 API가 빈 배열을 반환해 대체 화면 표시. [V61](verification-scenarios.md). [1D 계약](../architecture/store-hours-1d-contract.md) |
| C05 | 배치도에서 자리 선택·예약 | 고객 화면·마이페이지 CM08~CM10, 매장 B20 | booking, store_reservation_writes | operating_hours, operating_exceptions, operating_policies, reservations, seating_resources, floor_plan_versions, floor_plan_placements, seat_allocations, seating_blocks | 부분 구현: 설정 기반 시간·테이블 조회, 고객/전화 예약 쓰기·중복 배정 검사, 매장 입장·노쇼 API. 고객 시간 선택 UI·양쪽 브라우저 연속 검증은 후속. [V40](verification-scenarios.md) 2026-12-14 고객 예약 일정 선택(CM08)을 `customer-reservation-picker.tsx`로 분리해 날짜 칩·인원 스테퍼·시간대별 슬롯·하단 요약 바로 정리 [V87](verification-scenarios.md). 브라우저 연속 검증은 여전히 후속. |
| C06 | 예약 내역 관리 | 고객 화면·마이페이지·알림함 | booking, notifications | reservations, reservation_events, notifications | 부분 구현: 예약 조회·변경·취소 API, 취소 UI, 예약 알림함 조회·읽음 연결. 지각 재응대 미구현. [V54](verification-scenarios.md)·[V55](verification-scenarios.md) 2026-12-10 내역 화면을 예정/지난 예약으로 나누고 상태 한국어·D-day·매장 상세 이동 추가 [V63](verification-scenarios.md). 홈 `다가오는 일정` 카드 [V64](verification-scenarios.md). 2026-12-14 예약 내역 `변경`→일정 선택(변경 모드)→좌석 선택→`PATCH /customer/me/reservations/{id}` 화면 연결 [V89](verification-scenarios.md). |
| C07 | 웨이팅 이용 | 고객 화면·마이페이지·알림함 | booking, store_waitlist_calls, notifications | waitlist_entries, waitlist_events, visits, notifications, seat_allocations; 외부 발송은 미구현 | 부분 구현: 고객 신청·조회·취소·명시적 재웨이팅 API, 앱 회원 호출·만료·취소 알림과 알림함 조회·읽음 화면 연결. 호출 응대 UI 미구현. [V54](verification-scenarios.md)·[V55](verification-scenarios.md) 2026-12-10 고객 내역 화면에 웨이팅 취소 버튼(허용 상태만)·매장 상세 이동 연결 [V63](verification-scenarios.md). 홈 `다가오는 일정` 카드 [V64](verification-scenarios.md). 2026-12-15 홈 최상단·내역 상단 매장 호출 강조 알림과 홈 30초 자동 새로고침 [V97](verification-scenarios.md)(브라우저 미확인). 2026-12-16 내역 진행 중/지난 내역 분리, 지난 날짜 입장 건 삭제 허용(booking reservation_reads·waitlist_reads) [V99](verification-scenarios.md). |
| C08 | 방문·이용 음식 이력 확인 | 고객 화면·마이페이지 CM15 | customer_crm, store_reservation_writes | visits, visit_customers, store_customers, item_customer_attributions, payment_customer_attributions | 부분 구현: 예약 입장→확인 앱 계정→`GET /customer/me/visits`→본인 이용기록 화면. 개인 메뉴와 결제는 명시 귀속만 표시하고 빈 결과·조회 오류를 구분한다. 환불 미구현, [V21·V39](verification-scenarios.md) API/DB 일부 검증·웹 빌드 확인 2026-12-10 이용 기록 목록 UI 정리(원화 표시·매장 상세 이동) [V63](verification-scenarios.md). 홈 `리뷰를 기다리는 방문`은 구현 후 홈 배치 보류 [V65](verification-scenarios.md). |
| C09 | 이벤트·쿠폰 이용 | 고객 하단 메뉴 마이 → 마이페이지 → 이벤트·쿠폰 | customer_crm | promotions, coupon_templates, issued_coupons, coupon_redemptions | 진입 화면만 제공. 조회·사용 API는 미구현. 하단 마이에서 이벤트·쿠폰 화면에 진입하고 다시 하단 메뉴로 이동하는지 확인 |
| C10 | 매장 멤버십 가입·연결 | 고객 화면·마이페이지 | customer_crm | store_customers, store_memberships, membership_events, membership_policies, identity_verifications, customer_account_links | 미구현 |
| C12 | 불편 접수·처리 결과 확인 | 고객 화면·마이페이지 | complaints | complaints, complaint_messages, complaint_events | 백엔드 구현: 본인 방문/예약 접수·조회, 공개 답변·처리 상태 조회. 고객 매장 상세 `컴플레인` 탭에서 접수(`request_key` 멱등)·이 매장 내 접수 내역·공개 답변 조회 연결, 방문/예약 연결 접수와 첨부파일은 미구현. [V61](verification-scenarios.md). [V41](verification-scenarios.md) 2026-12-14 마이페이지 `불편 접수 · 처리 결과`의 준비 중 화면을 본인 전체 접수 목록(답변 대기/처리 완료)·본문·공개 답변 펼침(`customer-my-complaints.tsx`)으로 교체 [V92](verification-scenarios.md). |
| C11 | 관심사·홍보 수신 설정 | 고객 화면·마이페이지 | customer_store_interests, store_campaigns, customer_membership_benefits, notifications | customer_store_interests, customer_store_promotion_consents, notifications (0044) | 관심 매장 등록·매장별 홍보 동의·이벤트 공개 알림 백엔드 구현 [V95](verification-scenarios.md). 프론트: 매장 상세 하트·관심 등록/설정 창, 마이페이지 `관심사 · 홍보 수신` 관심 매장 목록·알림 스위치·해제(`customer-store-interest.tsx`), 알림함 이벤트 알림→이벤트 강조(`customer-notifications.tsx`·`customer-benefits.tsx`) 연결, `INTEREST_API_READY=true` [V91](verification-scenarios.md)·[V96](verification-scenarios.md). 실제 브라우저 검증은 로컬 0040~0044 마이그레이션 적용 후. 음식 취향 등 별도 선호 저장은 미구현. |
| C12 | 불편 접수·처리 결과 확인 | 고객 화면·마이페이지 | complaints | complaints, complaint_messages, complaint_events | 백엔드 구현: 본인 방문/예약 접수·조회, 공개 답변·처리 상태 조회. 고객 매장 상세 `컴플레인` 탭에서 접수(`request_key` 멱등)·이 매장 내 접수 내역·공개 답변 조회 연결, 방문/예약 연결 접수와 첨부파일은 미구현. [V61](verification-scenarios.md). [V41](verification-scenarios.md) |
| C13 | 고객 AI 이용 | 고객 AI 진입·대화(1번 와이어프레임 대조표의 고객 AI 흐름) | ai, auth, discovery, booking, customer_crm, complaints | ai_sessions, ai_messages, ai_turns(0019), ai_execution_runs, ai_tool_events(0020); ai_action_confirmations(논리 후보) | 부분 구현: 대화 저장·복원·삭제·재시도, 공개 매장 검색·상세·예약 가능 좌석과 본인 예약·웨이팅·방문·불편 접수 읽기 도구, 30일 실행 메타데이터. 고객 화면·실제 외부 모델 왕복은 미검증. [AI 3~4단계 계약](../architecture/ai-read-tools-and-audit-stage-3-4.md)·[V43](verification-scenarios.md)·[V44](verification-scenarios.md) |
| M01 | 매장 정보·메뉴 관리 | 매장 등록 화면·CRM 설정·대시보드 | store_onboarding, store_settings, store_menu, store_media, store_hours | stores, store_staff, store_registration_requests, media_assets, menu_items, sales_order_items.menu_item_id_snapshot, operating_hours, operating_exceptions | 부분 구현: 매장 등록·CRM 진입, 1A 기본 정보, 1C 메뉴·가격·이미지·판매 중지/재개·영구 삭제, 1D 영업시간·휴무/특별 영업 API. CRM 설정·POS/고객 화면 연결은 미구현. [1A 계약](../architecture/store-settings-1a-contract.md), [1C 계약](../architecture/store-menu-1c-contract.md), [1D 계약](../architecture/store-hours-1d-contract.md) |
| M02 | 테이블·좌석 배치도 구성 | 매장 설정 B20·POS B35 | store_layout, store_visit_writes | seating_resources, floor_plan_versions, floor_plan_placements, seat_allocations | 부분 구현: 1B 테이블/배치도 설정·발행 API와 발행 배치도 기준 POS 테이블 조회. 테스트 DB 검증 통과, CRM 설정·POS 배치 화면 미구현. [1B 계약](../architecture/store-layout-1b-contract.md) |
| M03 | 예약·웨이팅 운영 기준 설정 | 매장 화면·대시보드 | store_hours, store_policies, booking | operating_hours, operating_exceptions, operating_policies, seating_blocks | 부분 구현: 1D 영업시간·예외와 1E 정책 조회·발행은 API 연결. 1E 점주 브라우저 저장·재조회 시현은 남음. [1D 계약](../architecture/store-hours-1d-contract.md), [1E 계약](../architecture/store-policies-1e-contract.md), [V34·V36](verification-scenarios.md) |
| M04 | 예약·좌석·방문 상태 관리 | 매장 B02 예약·좌석·대시보드 | booking, store_reservation_writes, store_waitlist_calls, store_visit_writes, booking_expiry | reservations, reservation_events, seat_allocations, visits, visit_events | 부분 구현: 예약 유예 만료·입장·사유 있는 수동 노쇼를 CRM 목록에 연결하고 처리 후 목록·좌석 재조회. 웨이팅 입장과 현장 착석·퇴장 API 유지. 자동 만료는 DB 통합 검증 완료, 발표 환경과 전체 브라우저 시현은 미검증. [예약 API](../architecture/store-reservation-arrival-api.md), [자동 만료](../architecture/booking-auto-expiry-2026-12-14.md), [V89](verification-scenarios.md) |
| M05 | 웨이팅 운영 | 매장 B03 웨이팅·대시보드 | booking, store_waitlist_calls, booking_expiry | waitlist_entries, waitlist_events, seat_allocations, visits | 부분 구현: 호출·수동/자동 만료·입장 화면에 대기 중 정보 수정과 사유 있는 직원 취소를 연결. 만료는 `call_expired`로 저장돼 고객에게 표시되지만 앱 고객의 실제 재호출은 미완료. QR은 범위에서 제외했고 전체 브라우저 시현은 미검증. [호출·입장 API 계약](../architecture/store-waitlist-call-api.md), [자동 만료](../architecture/booking-auto-expiry-2026-12-14.md) |
| M06 | 방문·주문·결제 내역 기록 | 매장 B35·CRM B07 | store_visit_writes, store_crm | visits, menu_items, sales_orders, sales_order_items, sales_order_events, payments, payment_adjustments, payment_customer_attributions | 부분 구현: 실제 방문 주문·결제·결제 귀속 및 결제별 환불 API와 POS 환불 UI. [V21](verification-scenarios.md)·[V55](verification-scenarios.md) |
| M07 | 매장 멤버십 운영 | 매장 화면·대시보드 | operations | membership_policies, store_memberships, membership_events, store_customers, points_ledger | 미구현 |
| M08 | 익명 방문 건 관리 | 매장 화면·대시보드 | store_visit_writes | visits, sales_orders, sales_order_items, payments | 부분 구현: 익명 현장 착석·퇴장·가상 POS, 계정/매장 고객 자동 생성 없음. [현장 방문·POS 계약](../architecture/rewait-walkin-pos-api.md) |
| M09 | 고객 이력·요청 사항 관리 | 매장 B07 CRM | store_crm | store_customers, visit_customers, visits, customer_notes | 부분 구현: 매장별 방문·고객 조회와 메모 조회·작성·수정 API. `owner`/명시 권한 검사. 요청 사항·화면·역할별 기본표 미구현, [V21](verification-scenarios.md) 일부 검증 |
| M10 | 이벤트·맞춤 홍보·쿠폰 운영 | 매장 화면·대시보드 | customer_crm | campaign_visit_attributions, customer_segments, segment_customers, promotions, promotion_menu_items, coupon_templates, issued_coupons, coupon_redemptions, campaigns, campaign_recipients, customer_consents, notifications, notification_deliveries | 미구현 |
| M11 | 불편 처리·결과 관리 | 매장 화면·대시보드 | complaints | complaints, complaint_messages, complaint_events, store_staff | 백엔드 구현: 매장 소속·권한별 조회, 공개 답변과 내부 메모 분리, 종결. 화면 미연결. [V41](verification-scenarios.md) |
| M12 | 다음 고객관리 행동 확인 | 매장 화면·대시보드의 자리표시자 제거(2026-12-11 사용자 결정) | customer_crm | customer_segments, segment_customers, customer_actions, visits, visit_customers | 현재 대시보드 범위에서 제외. 추천 API·물리 테이블 미구현 |
| M13 | 운영·고객관리 결과 분석 | 매장 B01 대시보드·B14~B17 분석 리포트 | store_crm | visits, sales_orders, payments, payment_adjustments, stores, store_staff; 확장 후보: report_metric_results, metric_definitions, report_runs | 부분 구현: `crm/summary`·`crm/daily-report`에서 결제액·환불액·순매출을 분리해 분석·대시보드 화면에 연결. 예약 전환·재방문 지표와 내보내기는 미구현. [V45](verification-scenarios.md)·[V55](verification-scenarios.md) |
| M14 | 노쇼 현황 분석 | 매장 B14~B17 분석 리포트 | store_crm | reservations, reservation_events, stores, store_staff | 부분 구현: 7/30일 예약·유예 만료·확정 노쇼·취소 건수를 분석 화면에 연결. 노쇼율은 표시하지 않음. [V54](verification-scenarios.md)·[V55](verification-scenarios.md) |
| M15 | 분석 결과 내보내기 | 매장 화면·대시보드 | analytics | report_metric_results, export_jobs, report_runs, media_assets, store_staff, audit_events | 미구현 |
| M16 | 매장 AI 이용 | 매장 AI 진입·대화(1번 와이어프레임 대조표의 매장 AI 흐름) | ai, auth, store_crm, complaints | ai_sessions, ai_messages, ai_turns(0019), ai_execution_runs, ai_tool_events(0020), store_staff; ai_action_confirmations(논리 후보) | 부분 구현: 매장 고정 대화, 권한별 매장·예약·웨이팅·CRM 읽기 도구와 실행 메타데이터. 조회마다 매장 소속·역할을 재검사한다. 화면·실제 외부 모델 왕복은 미검증. [AI 3~4단계 계약](../architecture/ai-read-tools-and-audit-stage-3-4.md)·[V43](verification-scenarios.md)·[V44](verification-scenarios.md) |
| M17 | 가상 POS 기록·입력 | 매장 B35 | store_visit_writes | visits, menu_items, sales_orders, sales_order_items, sales_order_events, payments, payment_customer_attributions | 부분 구현: 가상 POS 주문·수정·취소·결제를 방문 ID에 저장, 서버 가격·분할 결제 귀속·중복 키·첫 결제 후 변경 거부. 외부 POS 연동은 폐기; 환불·후속 화면 검증은 별도. [POS 계약](../architecture/crm-pos-handoff-contract-2026-12-04.md)·[V08](verification-scenarios.md) |

| CX01 | 관심 매장·즐겨찾기 | 고객 매장 상세 관심 버튼·마이페이지 관심 매장 목록(`customer-store-interest.tsx`) | customer_store_interests | customer_store_interests, customer_store_promotion_consents (0044) | 2026-12-14 채택, 관심 등록과 매장별 홍보 동의를 분리. 같은 날 API·DB(0044)와 프론트 연결 완료 [V95](verification-scenarios.md)·[V96](verification-scenarios.md). 브라우저 시현은 로컬 마이그레이션 적용 후. [계약](../architecture/customer-store-interest-promotion-contract-2026-12-14.md) |
| CX02 | 리뷰 | 고객 이용기록 `customer-visit-history.tsx`→작성 `customer-review-write.tsx`, 고객 매장 상세 `customer-booking-flow.tsx`·`customer-review-list.tsx`, 매장 CRM `work-pages.tsx`·`crm-reviews.tsx` | reviews, review_replies | reviews, review_uploads, review_media, review_revisions, review_replies, review_reply_revisions, media_assets, store_staff | 백엔드 구현: 확인된 방문당 1개, 별점·글·영수증·현장 사진 필수, 삭제 후 재작성 거부, 본인 수정/삭제·매장 조회·공개 리뷰 조회. 매장 공개 답변 작성·수정·삭제 및 고객 매장 상세·CRM 리뷰 목록 연결. 2026-12-09 고객 이용기록의 리뷰 작성(사진 업로드·등록) 화면 연결. 2026-12-14 이용기록의 `★ N 내 리뷰`→본인 리뷰 보기(`customer-my-review.tsx`: 별점·글·현장 사진·비공개 영수증·사장님 답글)→수정(작성 창 수정 모드, PUT)·삭제(확인 후 DELETE) 연결 [V88](verification-scenarios.md). 브라우저 연속 시현 미검증. [V53](verification-scenarios.md)·[V59](verification-scenarios.md) |
| CX03 | 알레르기·제외 재료 설정 | 원본 검토 후보 | 구현 대상 제외 | x_dietary_items, x_user_dietary_preferences(원본 논리 ERD에만 존재) | **2026-12-07 폐기 확정:** 항목 사전과 개인 제외 재료 설정 모두 구현하지 않음 |

원본에는 33개 기획 유즈케이스와 3개 검토 후보가 있습니다. 현재 CX03은 폐기, CX02는 채택·백엔드 구현, CX01은 채택·구현 전입니다. `미구현`에는 화면 틀·폴더 생성이 포함되지 않습니다. 기능 착수 시 화면 경로, API 경로, 물리 테이블, 테스트 링크를 행 단위로 추가합니다.

2026-12-09 M06/M17 추가 주문 보정: 매장 B35에서 첫 주문 후 결제 전 추가 메뉴를 같은 `sales_orders.id`에 누적하는 `store_visit_writes` API를 구현했다. `sales_order_items`와 `sales_order_events`에 메뉴·가격 스냅샷 및 전후 변경 이력을 남기고 같은 요청 키의 중복 누적을 막는다. POS `CrmPosPages`는 결제 전 기존 주문이 하나면 추가 메뉴 API를 호출하고, 여러 개면 대상 주문을 선택하게 한다. 서버 응답의 누적 합계와 갱신된 방문 주문을 표시하며 기존 `payments` 입력을 같은 주문에 사용한다. 이미 별도 생성된 주문은 자동 병합하지 않는다. [V57](verification-scenarios.md)은 API/DB를 검증했고 브라우저 수동 시연은 별도 확인이 필요하다.


2026-12-03 고객 UI 시안: A01 로그인·가입 화면과 C01 고객 메인 화면을 apps/web/src/customer-pages.tsx에 구성한다. A01은 서버 인증 API가 일부 구현되어 있으나 프론트 화면·API 연동은 미완료이므로 기존 부분 구현 상태를 유지한다. C01은 예시 화면만 있으며 탐색 API와 실제 매장 데이터가 연결되지 않아 미구현으로 유지한다.

2026-12-03 A01~A02 연동: `apps/web/src/auth-client.ts`·`main.tsx`에서 인증 세션·매장 소속을 확인하고, `customer-pages.tsx` 가입·로그인 요청 및 `work-pages.tsx` 모드 진입·로그아웃을 연결했다. `npm.cmd run build`, 로컬 Vite 프록시 경유 인증 API, `tests/integration_auth.py` 5건을 검증했다. Chrome headless에서 비로그인 CRM 직접 진입 차단, 고객 로그인·새로고침·로그아웃, 매장 로그인·CRM 진입, mock 코드 입력 시 기가입 안내를 확인했다. C05~C07·M04~M05 화면의 예약·웨이팅 데이터는 여전히 시안이며 완료 화면이 DB 저장을 뜻하지 않는다.

## 2026-12-08 AI chatbot frontend (C13, M16)

**2026-12-09 C13·M16 STAGE 04-3:** 매장 M01~M14 READ Tool→권한→서비스→DB→카드→허용 화면의 전수 대조, 현장 고객 이름 검색 카드·전체 건수, 고객/매장 카드 공통 UI, 서버 저장 대화 복원 및 권한 재검사는 [STAGE 04-3 계약](../architecture/ai-merchant-read-stage043.md)에 기록한다. 격리 DB 자동화와 TypeScript·Vite 빌드는 통과했으나 실제 브라우저 클릭/모바일은 검증 대기다. 멤버십·혜택 및 호출 WRITE는 미구현이다.

**2026-12-09 C13·M16 STAGE 04-4:** 다중 조회 카드의 5건 단위 표시, M05 웨이팅 3줄 카드, M04/M05 이름 검색과 서버 추가 조회, C13 매장 검색의 조회 범위, `read-page` 세션·매장 권한 재검증은 [STAGE 04-4 계약](../architecture/ai-merchant-read-stage044.md)에 연결한다. 운영 데이터 쓰기와 호출 승인은 미구현이며 브라우저 클릭/모바일 검증은 대기다.

| Use case / screen | Flow | API modules | Entities | Verification |
| --- | --- | --- | --- | --- |
| C13 / customer home to dedicated chat | Authenticated customer -> server session -> READ answer -> restored messages | `domains/ai/sessions.py`, `agent.py`, `harness.py`, `tools.py`, `apps/web/src/ai-chat*` | `ai_sessions`, `ai_turns`, `ai_messages`, customer READ entities | V44; live browser pending |
| M16 / CRM floating chat | Selected store -> server membership check -> scoped session -> READ answer | Same modules plus store access checks | Conversation entities, authorized merchant READ entities | V44; live browser pending |

At the READ milestone, merchant READ cards and nine WRITE preview cards were implemented. Current customer execution coverage is documented in [STAGE 07-1](../architecture/stage07-customer-confirmations.md). Customer-specific booking/waitlist structured cards still require separate verification. Tailwind setup: 미구현 (npm DNS unavailable); existing MUI rendering retained.

[2026-12-08 AI 화면별 검수](../architecture/ai-frontend-screen-audit-2026-12-08.md): 고객·매장 각 35페이지의 화면 ID별 구현·보류·미검증 상태.

## 2026-12-09 M16 매장 AI READ 확장

M16 질문에서 M04~M13의 예약·웨이팅·실제 방문·가상 POS·CRM·리뷰·불편 접수 READ를 매장 세션, 작업별 권한, 집계 서비스, 응답 카드와 CRM 내부 화면 이동까지 연결했다. 화면/흐름, 도구·API 모듈, 물리 엔터티, 임시 계산 기준과 격리 DB 검증은 [매장 AI READ 계약](../architecture/ai-merchant-read-stage04.md)에 연결한다. 순매출·실시간 예상 대기시간·혜택과 WRITE 승인은 데이터/정책 부족으로 `미구현`이다. 실제 매장·고객 브라우저 연속 시현은 검증 대기다.

## 2026-12-09 M16 매장 AI READ 공통 서비스 연결

M16의 결제·환불·기간 순액(M08/M13), 노쇼(M04), 공개 리뷰 답변(M11), 명시 귀속 고객 분석(M07)을 매장 AI 질문→Tool→공통 서비스/제한된 READ 서비스→DB→카드에 연결했다. API 모듈·물리 엔터티·권한·검증 시나리오는 [STAGE 04-1 계약](../architecture/ai-merchant-read-stage041.md)에 정리했다. 고객 상세 행 자동 선택, 정산 확정 순매출, 실시간 대기시간, 혜택과 AI WRITE는 `미구현` 또는 정책/데이터 미확정이다.
# AI 챗봇 2026-12-08 UX 변경

고객·매장 화면 ID, 실제 API·데이터 엔터티, 검증·미검증 결과는 [AI 챗봇 UX 검수](../architecture/ai-chat-ux-review-2026-12-08.md)에 연결한다. 고객 공개 매장 검색은 `search_public_stores`, 세션은 `ai_sessions`와 `ai_messages`, 진행 이벤트는 세션 스트림 API가 담당한다. 예약 직접 진행은 기존 고객 예약 화면으로 연결하고 AI WRITE 하네스는 비활성으로 유지한다.

## 2026-12-09 M16 매장 AI 고객 조회·진행 UI 보완

M16에서 M04 예약 고객, M05 현장 웨이팅 고객, M06 현재 체류 고객, M07 CRM 이름 후보를 각각의 권한과 기록 범위로 분리했다. 질문→Tool→기존 매장 거래/신규 READ 함수→`reservations`·`waitlist_entries`·`visits`·`store_customers`→권한 확인 카드→M04/M05/M06 화면 이동의 계약과 격리 DB 검증은 [STAGE 04-2 계약](../architecture/ai-merchant-read-stage042.md)에 연결한다. 호출 실행과 이름만으로 고객 기록 합산은 `미구현`이다. 고객이 입력한 이름의 대화 원문·모델 전달 최소화는 기존 30일 보관 정책을 바꾸지 않고 결정 목록의 미결정 사항으로 유지한다.
# 2026-12-09 STAGE 05 AI READ 연결 보충

최신 main의 고객 AI 대화 화면과 매장 이력 페이지·플로팅 대화 흐름을 유지한다. 다음 표는 전체 유즈케이스 완료 판정이 아니라 AI READ 경로의 현재 연결 범위다. 1번 고객 CM03~CM18·매장 B07/B43~B45 흐름과 [와이어프레임 대조](wireframe-reconciliation.md)를 기준으로 하며, 화면 시안의 혜택이나 예약 가능 수치를 실제 데이터로 간주하지 않는다.

| ID·흐름 | AI 화면→도구→공통 API/서비스 | 엔터티 | 검증·남은 범위 |
| --- | --- | --- | --- |
| C05·C13 예약 탐색 | 고객 AI 카드 `reservation_available_times` → `booking.reservation_slots.list_reservation_slots` | `stores`, `operating_hours`, `operating_exceptions`, `seating_resources`, `seat_allocations` | 가용 시간은 조회 시점 스냅샷. 예약 WRITE는 비활성. `tests/test_ai_stage05_reads.py` |
| C05·C07·C13 공개 운영 기준 | 고객 AI 카드 `public_booking_policy` → `booking.reservation_reads.load_booking_policy` | `stores`, `operating_policies` | 공개 매장의 현행 예약 이용/간격·유예와 호출 유예만 조회. 예약 비활성·설정 모호 시 조회 불가. `tests/test_ai_stage05_reads.py` |
| C12·C13 본인 문의 | 고객 AI 카드 `my_complaint_list/detail` → `complaints.list_my_complaints/get_my_complaint` | `complaints`, `complaint_messages` | 본인 계정 조건과 공개 답변만 사용. 내부 메모 제외. `tests/test_ai_stage05_reads.py` |
| A03·C13 본인 알림 | 고객 AI 카드 `my_notifications` → `notifications.list_notifications` | `notifications`, `accounts` | 읽지 않은 전체 건수와 최근 50건. 읽음 WRITE 없음. `tests/test_ai_stage05_reads.py` |
| CX02·C13 리뷰 | 고객 AI 카드 `my_reviews/public_store_reviews` → `reviews.my_reviews/public_reviews` | `reviews`, `review_replies` | 본인·게시 리뷰 분리. 본문은 카드 표시만 하고 모델 도구 결과에서 제외. `tests/test_ai_stage05_reads.py` |
| C01·C13 외부 장소 | 고객 AI 카드 `search_external_places` → `discovery.kakao_places.search_kakao_places` | 외부 API 결과(저장 없음) | Kakao FD6 결과를 EATLOG 예약/웨이팅 대상과 분리. 외부 API 가용성은 환경 의존. `tests/test_ai_stage05_reads.py` |
| C01·C02·C13 지역·카테고리 탐색 | 고객 AI 매장 카드 `discover_public_stores` → `discovery.store_reads.discover_stores` | `stores`, `food_categories`, `store_food_categories`, `menu_items` | 공통 지역/좌표·정확한 카테고리 조회, AI 첫 5건 한정. 메뉴 가격·실시간 영업 가능 필터는 미연결. `tests/test_ai_stage05_reads.py` |
| M07·M16 선택 고객 멤버십 | CRM 고객 선택→매장 플로팅 AI 카드 `store_selected_customer_membership` → `store_memberships.public_member`, `membership_benefits.points_balance` 및 0024 원장 READ | `store_customers`, `store_memberships`, `points_ledger`, `issued_coupons`, `payment_benefits` | 매장 `crm.customers.read`와 선택 고객의 명시적 ID 연결을 재검증. 회원 목록·앱 본인 소유 연결은 미구현. `tests/test_ai_stage05_reads.py`, `tests/test_ai_store_isolated_integration.py` |
| C13 고객 대화 관리 | 고객 메뉴에서 삭제·새 대화·기록 선택, 기록 목록 스크롤 | 기존 대화 세션 및 메시지 | 대화 삭제 후 복원, 계정 분리, 세션 목록 회귀 |
| M16 매장 답변 모드 | 플로팅 챗봇 모드 선택 → 다음 메시지의 `answer_mode` → AI 세션 API 및 기존 READ 도구 | 기존 매장 업무 데이터·대화 세션. 선택값은 화면 메모리에만 유지 | `tests/test_ai_answer_modes.py` 고객 수동 모드 거부, 허용값, 모델 지침 및 Temperature |
| C02·C13 매장 통합 목록 | 고객 챗봇 → 공개 매장 검색 및 예약 정책 조회 → 기존 GET /customer/places/search 페이지 → 상세 및 예약 진입 | stores·operating_policies, 카카오 장소는 현재 화면 메모리에만 조회 | tests/test_ai_stage05_reads.py. 등록 매장 카드 상한 5건, 카카오 다음 페이지 조회, 실제 가능한 슬롯은 별도 확인 |
| C02·C13 / M16 READ 검증 | 고객 검색의 메뉴 가격·지역 조건, 예약 신청일·예정일 필터, 대체 슬롯 정렬. 매장 플로팅의 고객 기록 선택과 기간별 미결제 주문 조회 | 공개 메뉴, 예약, 매장 시간대, 가상 POS 주문 | 격리 DB에서 날짜·소유권·매장 권한 검증. 공개 메뉴의 인기·대표 순위와 등록 검색의 다음 페이지 계약은 없음. |
| C02·C04·C13 챗봇 검색 상세 | 통합 가로 목록 → 등록 매장 기존 상세 / 지도 장소 앱 내부 읽기 전용 상세 → 검색 결과 복귀 | 기존 장소 검색 응답의 선택적 전화·좌표와 출처. 카카오 장소는 화면 메모리에서만 사용 | tests/ai-store-results.test.mjs, tests/customer/test_kakao_place_search.py. 카카오 예약·웨이팅 비활성. |
| C07·C08·C13 본인 기록 | 고객 AI 웨이팅 순번·앞선 팀·등록 후 경과 분, 방문일에 귀속된 결제, 날짜별 리뷰·문의·알림 | 기존 계정 소유 조회와 매장 현지 날짜 사용. 알림 전체 미확인 수와 조회 목록 범위 별도 | 격리 DB에서 타 계정 차단, 방문 귀속 금액, 날짜 경계와 서비스 접수 가능 여부 확인. |
| C04·C13 / M16 웨이팅 가능 여부 및 조회 카드 | 고객·매장 챗봇 → 기존 READ → 답변과 표시 카드 선택. 세션 복원에도 같은 선택 적용 | 영업 정책·좌석 배치·대화 턴. 웨이팅은 DB 시각에서 기존 접수 서비스의 인원별 판정을 재사용 | tests/test_ai_read_presentation.py. 접수 가능·불가·확인 불가·조회 실패와 실행 지원 여부 구분, 복합 조회 카드 및 이전 대화 호환 확인 |
| C04·C13 / M16 이용 조건과 영업시간 | 고객 주간 영업시간·메뉴 상세, 웨이팅 접수 판정과 호출 후 도착 기한. 매장 직원은 기존 운영 정책 카드 사용 | 영업시간·공개 메뉴·영업 정책·좌석 배치. 고객 Tool은 접수 판정을 전달하고 호출 안내에만 기한을 포함. 대화 복원 시 이전 고객용 정책 카드도 제외 | tests/test_ai_stage05_reads.py, tests/test_ai_read_presentation.py, tests/ai-store-results.test.mjs. 요일 강조, 휴게 구간, 메뉴 설명, 고객·매장별 공개 범위 검증 |
| C13 / M16 카드·답변 모드 | 고객 및 매장 챗봇 → READ 응답 → CRM 미리보기·복원 | AI 턴의 response_json 및 기존 조회 결과 | [Luna·카드·모드 검증](../architecture/ai-read-cards-and-answer-modes-2026-12-10.md), test_ai_sessions_db.py, ai-store-results.test.mjs |
| M16 매장 대화 보고서 및 플로팅 챗봇 | 분석 리포트 대화 기록 또는 플로팅 대화 메뉴 → PDF·Word·JSON 저장 | 기존 세션 보고서 API, ai_messages의 저장된 조회 카드 및 출처 | 같은 조건의 최신값·동시각 충돌·기간 비교·파일 권한·캐시·드래그 중 요청 없음·모바일 위치 검증. [보고서 계약](../architecture/ai-conversation-report.md) |
| M16 매장 AI 대화 기록 | 분석 리포트의 AI 대화 기록 검색·미리보기 → 대화 선택 → 플로팅 챗봇에서 이어서 대화 | ai_sessions·ai_turns·ai_messages, 기존 스트림 및 기록 API | 브라우저에서 메인 입력창 0개, 플로팅 입력창 1개, 동일 세션으로 1회 전송 확인 |
| M16 대화 보고서 | 대화 기록·플로팅 메뉴 → 파일로 저장 → PDF·Word·JSON | 기존 세션·메시지·턴, POST /ai/sessions/{session_id}/report/{fmt}. [보고서 계약](../architecture/ai-conversation-report.md) | test_ai_conversation_reports 및 test_ai_sessions_db에서 생성·한글·동시성·매장 범위·권한 회수 확인 |
| C13 / M16 READ 카드 레이아웃 | 고객·매장 채팅과 CRM 이력 → 현황·비교·목록 → 기존 열기·더 보기·접기 | 기존 read_views·store_cards, 세션·집계 계약 유지 | 로그인 매장 기록과 320·768·1200px 폭의 Chromium 비교 렌더링, tests/ai-store-results.test.mjs |
| C02·C04·C13 / M16 | 검색 카드 상세·직접 예약·AI 입력 준비 및 [WRITE 실행 전수검사](../architecture/stage07-write-readiness.md) | 기존 매장·예약·웨이팅·세션 및 업무 API | 로그인 카드 4개 너비, 격리 AI 테스트. 07-0 조사 당시 미리보기까지 구현 |
| C13·C17·C17-1 / 고객 AI 최종 승인 | 시간·좌석 선택 또는 본인 기록 → 승인·철회 → 결과 복원 | `prepare_write_preview`, `POST /ai/sessions/{session_id}/confirmations/{turn_id}`, [기존 업무 서비스 및 ai_turns·ai_messages](../architecture/stage07-customer-confirmations.md) | `tests/test_ai_customer_decisions_db.py` 격리 DB의 승인 전후·재전송·소유권·만료·좌석 변경·롤백 검사 |

고객 예약 C17 → C17-1에서는 확인한 매장·일시·인원으로 공개 배치도를 다시 조회한다. 직접 예약과 AI 카드는 같은 예약 슬롯 서비스와 배치도 렌더러를 사용한다. 테이블 선택은 기존 예약 미리보기까지만 진행한다. `tests/test_ai_store_isolated_integration.py`에서 공개 배치, 좌석 가용성 및 직접 예약 API 일치를, `tests/ai-store-results.test.mjs`에서 조건 카드·대체 시간·좌석 표시를 검증한다.

C17 좌석 클릭은 카드 내부 선택만 바꾸며 ‘이 테이블로 예약하기’에서 C17-1 미리보기를 요청한다. 고객 승인 성공 시 업무 트랜잭션 내에서 별도 완료 메시지를 저장한다. 예약 생성 완료 카드는 기존 예약·웨이팅 내역으로 연결한다. 동시 재전송, 실패 및 기록 복원은 `tests/test_ai_customer_decisions_db.py`에서 검증한다.

| M16 / 매장 AI 업무 승인 | 메인·플로팅 → 준비 → 직원 승인·철회 → 결과 복원 | 기존 매장 서비스·ai_turns·ai_messages. [기능별 경로와 권한](../architecture/stage07-merchant-progress.md) | 격리 DB 승인·재전송, 만료 팀 재호출 차단, 갤러리 SSR 및 Chromium 검사 |

### M16 매장 CRM 외부 정보 조회

매장 AI 메인·플로팅 대화에서 최신 외식업 사례, 공개 가격, 정책과 지원사업을 조회한다. 사용자 질문과 서버 대화 문맥으로 검색 범위를 정하고 `agent.py` → `harness.py` → `external_search.py`를 거친다. 매장 소속과 `reports.read` 권한을 확인하고, 외부 조사 턴에는 공개 검색과 허용된 매장 READ만 제공한다. 기존 `store_staff`, AI 대화 및 감사 엔터티를 사용한다.

서버에 `TAVILY_API_KEY`를 설정하고 API 프로세스를 재시작한다. 무료 요금제로 운용하려면 Tavily 대시보드에서 Pay-as-you-go가 꺼져 있어야 한다. Basic 검색은 질문당 최대 한 번이며 오류 응답을 재시도하지 않는다. 직원·매장별 메모리 캐시는 15분이다. 자체 사용량 저장소와 추가 패키지는 필요 없다.

검증은 `tests/test_ai_external_search.py`의 도구 접근, 외부 전송 데이터, 중복 요청, 오류 및 권한 재확인 시나리오와 `tests/ai-gallery-browser.test.mjs`의 CRM 진행 상태 표시를 사용한다.

M16 외부 검색은 자동·데이터·분석·전략·현실·균형·창의 모드에서 동일한 조건으로 동작한다. 외부 전용 질문의 도구 목록에는 공개 검색만 포함한다. 맞춤 질문은 요청한 매장 지표와 연결한다. 대표 검수 사례는 카페 이벤트, 지역별 메뉴 가격, 매장 맞춤 이벤트, 신청 가능한 지원사업이다.

고객·매장 채팅 시간은 기존 ai_turns의 created_at과 completed_at을 사용한다. 실제 승인 발급 뒤 안내 문구와 저장 메시지를 일치시키고, 매장 영업시간 변경 완료 카드에는 같은 업무 트랜잭션에서 읽은 최신 설정을 담는다. 저장된 설정 카드는 복원 시 매장 설정 조회 권한을 다시 확인한다. 검증 위치는 tests/test_ai_customer_decisions_db.py, tests/test_ai_external_search.py, tests/ai-gallery-browser.test.mjs다.

매장 CRM AI 외부 검색은 해당 턴의 공개 근거를 참고한 외부 자료 카드로 저장한다. 출처별 인용 연결이 없는 응답에는 검색된 자료임을 명시한다. 기존 ai_turns.response_json 및 세션 메시지 API를 사용하며 메인·플로팅·이력은 MerchantReadView를 공유한다. 검증은 test_ai_external_search.py, test_ai_sessions_db.py 및 ai-gallery-browser.test.mjs를 참조한다.

M16 매장 플로팅 헤더는 기존 대화를 불러와도 `EatLog 매장 AI`로 표시한다. 제목·카테고리는 분석 리포트의 대화 기록에서 관리한다. `tests/ai-gallery-browser.test.mjs`에서 기록 제목 변경, 세션 복원 및 플로팅 메뉴 순서를 검증한다.

M16 매장 플로팅 창은 네이비 헤더를 클릭하여 대화 본문을 접거나 펼친다. 헤더 드래그는 위치만 이동하며 기본 크기 복원은 접힌 창도 펼친다. 활성 대화와 승인 카드는 마운트 상태를 유지한다. 기존 브라우저 회귀에서 메뉴 분리와 입력창 보존을 확인한다.

M16 분석 산출물은 매장 AI의 기존 파일 저장에서 생성하고, 분석 리포트의 대화 카드에서 조회한다. 기존 세션 보고서 POST가 `crm_ai_saved_reports`와 `crm_ai_saved_report_files`에 판본과 선택 형식을 저장한다. CRM 대화 기록의 `records/{record_id}/artifacts` GET은 목록을, 하위 `{report_id}/{fmt}` GET은 저장한 파일 또는 미리보기를 반환한다. 원문 만료·삭제 후 보관, 재저장, 동시 요청, 권한 회수는 `tests/test_ai_sessions_db.py`, 대화 카드별 표시와 형식별 미리보기는 `tests/ai-gallery-browser.test.mjs`에서 검증한다.

M16 매장 채팅의 명시적 보고서 저장 요청은 서버 세션의 분석 메시지만 대상으로 삼는다. 형식 선택 메시지와 저장 안내는 분석 스냅샷에서 제외한다. 형식 선택은 마지막 대화 카드에 바인딩하며 저장 결과는 0039 산출물과 기존 권한별 목록·미리보기·원본 API를 사용한다. tests/test_ai_sessions_db.py에서 형식별 저장, 재시도, 만료된 선택 및 접근 차단을 검증한다.

M16 보고서 재저장 — 매장 채팅·저장 메뉴 → 세션 보고서 저장 → crm_ai_saved_reports 및 crm_ai_saved_report_files. 분석 내용 변경은 새 ID, 생성 버전 변경은 기존 ID에서 저장 형식 전체 원자적 갱신. 동일 버전 재사용·오프라인 갱신·롤백·읽기 무변경은 세션 DB 회귀 테스트에서 확인한다.

M16 분석 보고서 — 0039의 명시적 저장과 산출물 조회 경로 재사용. 대화 근거 → 공통 보고서 JSON → PDF·DOCX, 저장 완료 카드 → CRM 대화·파일 선택. 결제 구성 검증, 근거 불충분 처리, 주제별 지표 및 출력 일관성은 test_ai_conversation_reports에서 검증한다.

- M16 매장 챗봇 보고서 후속 저장은 세션 대화와 저장 영수증을 Function Calling에 제공하고 서버에서 참조 판본·잔여 형식을 확인한다. 0039 저장본과 파일을 한 트랜잭션으로 처리한다. 검증은 `tests/test_ai_sessions_db.py`의 복수 형식·반복 요청 시나리오를 사용한다.

- M16 보고서 저장 → 분석 턴·도구 근거 → 공통 보고서 내용 검증 → 0039 저장 및 세 형식 렌더링. 주제별 원문 보존·수치 충돌·자료 부족 검증은 tests/test_ai_report_content.py에서 수행한다.

- M16 매장 맞춤 상담의 내부 READ·공개 검색 선택 및 보고서 근거 범위는 [도구별 보고서 대조표](../architecture/ai-report-tool-coverage.md) 참조. 외부 자료 카드는 실제 검색 결과를 저장하고 동일한 근거를 0039 산출물에 사용한다.

### C13·M16 에이전트 복합 실행 및 재전송

매장 채팅의 조회 → 공개 근거 확인 → 보고서 저장 → 기존 출처 확인 흐름과 고객·매장 승인 경로는 [0040 실행 구조·검증](../architecture/ai-agent-harness-audit-1211.md) 및 [모델 도구 목록](../architecture/ai-agent-tool-inventory-0040.md)을 참조한다. 서버 세션 메시지 API, ai_turns·ai_messages 및 crm_ai_saved_reports·crm_ai_saved_report_files의 연결과 두 탭 재전송은 tests/test_ai_sessions_db.py에서 검증한다.

M16 매장 AI 승인 카드에서 캠페인 쿠폰 발급, 앱 공개, 멤버십 적립 기준 변경을 기존 업무 서비스로 실행한다. 고객 웨이팅과 매장 승인, 외부 출처 재사용, 기간별 산출물 표 검증은 [실행 검증 기록](../architecture/ai-agent-live-validation-1211.md)을 참조한다.

M16 매장 AI 상담에서 공개 검색과 내부 조회를 결합할 때 agent.py → harness.py → research_evidence.py·external_search.py가 필수 조사 대상과 출처를 검증한다. 기존 ai_turns·ai_messages의 검증된 조회 카드와 시험가별 조건을 conversation_reports.py가 산출물 근거로 재사용한다. 검색 제한, POS 보존, 대안별 매출 유지 조건은 tests/test_ai_research_evidence.py에서 검증한다.

C07·C13 고객 AI 웨이팅 후속 질문 → public_waitlist_policy → GET /customer/stores/{store_id}/waitlist-eligibility와 공통 판정 → 안내·상세보기. ai_messages와 ai_turns에서 대상·인원만 복원하고 operating_hours, operating_policies, seat_allocations, seating_blocks, reservations를 재확인한다. tests/test_ai_waitlist_live.py와 tests/customer/test_booking_storage.py에서 신청 없이 판정·재조회·예약 준비시간을 검증한다.

## 2026-12-14 · M01/M04/M06/M08/M16 및 고객 예약 알림

직원 초대 철회·피드백 읽음 승인, POS 접수 및 요일·시간대 주문, CRM 전화예약·익명 방문, 고객 본인의 예약 시작 알림을 기존 AI 채팅에 연결한다. [화면·업무 API·데이터 엔터티·검증 시나리오 대조표](../architecture/ai-main-sync-0042.md).


## 2026-12-14 · M16 공개 자료 조사와 인용

매장 AI → 공개 조사 → 참고자료 접힘 카드 → 분석 산출물. 기존 화면과 승인 정책을 유지하고 agent·harness·research_loop에서 조사 단위별로 검증한다. ai_execution_runs, ai_messages, crm_ai_saved_reports를 기존 계약으로 사용한다. test_ai_research_loop.py가 회귀·부분 근거·권한 재검사·출처 전달을 검사한다. [동기화 및 검증 범위](../architecture/ai-public-research-023.md)

M16 매장 채팅 공개 조사 → research_loop.gather·public_provider.request → ai_execution_runs 및 ai_messages의 기존 출처 카드. 승인된 동적 검색 한도, 근거 채택과 고객용 차단은 tests/test_ai_research_activation.py 및 [운영 정책](../architecture/ai-public-research-023.md)에서 검증한다.

M16 매장용 AI 공개 조사와 출처 검증 → 매장 채팅 참고자료 및 분석 산출물 → harness.dispatch, research_evidence.build, research_loop.gather, public_provider, external_search → ai_execution_runs, ai_tool_events, ai_messages와 기존 보고서 데이터. 복합 필드·개인정보·검색 깊이·원표 인용은 tests/test_ai_research_depth.py와 [STAGE 02-3A 실험](../architecture/ai-public-research-023a.md)에 기록했다. 화면 및 DB 계약 변경 없음.

M16 외부 조사 개인정보 보호 → 매장 채팅·재작성·보고서 생성 → privacy.ModelBoundary, research_evidence.build, public_provider._validate → 기존 ai_messages와 ai_tool_events, 요청별 메모리 내 링크 → tests/test_ai_research_privacy.py. [전송 범위 및 제한](../architecture/ai-public-research-023a.md) 참조.

C05 · M01 · M16 STAGE 02-4 → 고객 예약 시간 재조회·좌석 선택, 매장 POS·캠페인·대화 분류 승인 → ai.agent, harness, merchant_records, operations_reads → pos_arrivals, crm_ai_conversation_records, crm_ai_categories 및 기존 예약·주문 → test_ai_orchestration_024.py, test_ai_customer_decisions_db.py, test_ai_benefit_reads_db.py, ai-schedule-browser.test.mjs. [실행과 검증](../architecture/ai-agent-024.md) · [업무 대조표](../architecture/ai-agent-024-matrix.md)

C05·C06·M01·M16 및 기존 AI 업무 → 예약 조건 카드·정보 수정·전화예약·리뷰 폼과 전체 조회 및 승인 도구 → ai.slots, agent, sessions, presentation → ai_turns.response_json 내부 조건과 기존 승인 기록 → tests/test_ai_slots.py, tests/ai-schedule-browser.test.mjs, 기존 격리 승인 회귀. [기능별 필수·선택 조건과 검증 범위](../architecture/ai-slot-filling-024.md)

C05·C06·M16 | 챗봇 예약 조건 수정과 매장 대안 선택 → ai.workflow·business_decision·decision_metrics → ai_turns, POS 항목, 캠페인 승인 및 보고서 근거 → test_ai_workflow·test_ai_customer_decisions_db·test_ai_decision_support·ai-schedule-browser. [02-4 보완 및 02-5 검증](../architecture/ai-decision-025.md)

C05·C06·M16 | 기존 챗봇 → ai.agent·privacy에서 모델 요청 최소화 → 매장용 Harness의 research_evidence·research_loop·public_provider에서 현재 질문의 공개 조사 범위와 Search·Extract 전송 검증. 기존 ai_turns 및 보고서 근거 재사용, 신규 저장 항목 없음. [02-6A 데이터 경계와 검증](../architecture/ai-research-privacy-026a.md)

M16 | 매장 상담 → agent·business_decision·specialist → 대안 비교 카드 → conversation_reports. 기존 ai_turns의 답변과 read_views를 사용한다. 보류·현행 유지·시험안 선택, 근거 누락과 위임 실패, 보고서 추천안 일치를 검증한다. [02-6D 판단 통합](../architecture/ai-evidence-review-026d.md)

M16 | 매장 상담 → agent·harness → research_evidence·research_loop·external_search → 답변과 참고자료. 공개 매장 프로필의 시·군·구 수준 지역과 질문에서 검증한 조사 대상만 검색에 사용한다. test_ai_research_recovery·depth·market에서 복합 지표 누락, 상세 주소 차단, 공식 원문 확인, 외부 근거 부족 시 조언 보존을 검증한다.

M16 | 메뉴 가격 상담 → agent·business_decision → 매장 채팅·DecisionCard. 메뉴 등록가와 같은 메뉴 POS 수량으로 판매량 한 단위 감소 시 매출 유지 단가를 역산한다. ai_turns의 기존 답변과 대안 카드를 보존하고 같은 판단 문구는 화면에 한 번만 표시한다. test_ai_decision_reassessment·test_ai_research_market에서 미지정 가격, 표본 부족, 외부 서비스 장애를 검증한다.

M16 | 가격 인상·인하·비교·의견 → DecisionPlan → 매장 채팅·대안 카드·대화 보고서. 현재 상품의 조건부 가치 평가와 실행안 선택을 분리해 ai_turns의 기존 답변·카드에 반영한다. review는 실행 없는 검토안이다. test_ai_research_market·test_ai_decision_reassessment에서 외부 조회 실패, 제안가 초기화, 동일 가격 재계산 방지, 카드 마스킹을 검증한다.

M16 | 매장 가격 후속 상담 → market_comparison.offer_context → 공개 검증 → agent·presentation → 대안 카드. 연속된 ai_turns의 동일 대상과 이전 사용자 발화 및 현재 권한으로 조회한 판매 중 메뉴를 대조한다. test_ai_research_recovery·market·decision_reassessment에서 생략된 공개 명칭, 개인정보 분리, 등록가 포함 판단 보존, 검토안과 유지안 구분을 검사한다.

**2026-12-15 고객 예약·알림함·메뉴:** C04 매장 상세 메뉴는 동일한 `menu_items`의 대표 메뉴를 상단과 원래 카테고리에서 표시한다. C05·C06 예약 확인 및 예약·웨이팅 취소는 기존 예약 API를 유지하고 공통 확인창을 사용한다. C11 알림함은 `notifications.dismissed_at`과 고객 본인 범위의 단건·전체 삭제 API를 사용하며 원본 이벤트를 유지한다. 검증은 `tests/test_customer_store_interests.py`와 `scripts/verify_demo_reservation_stores.py`를 사용한다.

**2026-12-15 M16 경영 상담의 등록가 비교와 판단 보존.** 매장 AI 채팅 → 권한이 확인된 store_menu_settings → business_decision.Decision.observe → market_comparison.catalog_reference → 모델 종합 → 대안 카드와 EatLog 비교 카드. stores, menu_items의 다른 공개 영업 매장 활성 메뉴만 집계하며 등록 설명·단위 일치, 동명, 유사명을 구분한다. 테스트 주소 표기가 있는 표본은 가상 자료로 표시하고 실제 시장 근거에 넣지 않는다. 미확보 시에도 현재 가격과 대체재를 검토한다. test_ai_store_isolated_integration과 test_ai_advice_synthesis에서 비공개 제외, 비교 대상 부재, 판단 보존과 수치 검증을 확인한다.


**2026-12-16 C05·C06·C08·C11·C12·CX02 시드 예약과 응대** — 고객 매장 상세 → 예약·변경·취소 → 예약 내역 → 이용기록·리뷰, 불편 접수 → 공개 답변·알림. customer-booking-flow가 is_demo로 경로를 선택한다. booking_writes와 booking_storage에서 매장·본인·시간·좌석을 재검사한다. 0049 demo_reservation_stores, reservations, seat_allocations, visits, visit_customers, review_replies, review_reply_revisions, complaint_messages, notifications를 사용한다. booking_expiry와 demo_visits가 시각을 처리하고 demo_feedback이 등록 트랜잭션에서 답변을 저장한다. [V98](verification-scenarios.md).

**2026-12-16 C01·C02·C05–C07·C12·CX02 고객 AI** — 채팅에서 매장·예약·웨이팅·개인 기록을 조회하고 변경은 카드에서 승인한다. ai.agent → customer.routing → harness 및 write_preview가 ai_sessions, ai_turns, reservations, waitlist_entries, notifications와 연결된다. test_ai_customer_routing과 [격리 검증](customer-ai-optimization-verification.md) 참조.
**M16 매출 보고서 저장** — 매장 채팅의 저장된 일별 운영·결제 집계 → report_analysis 및 report_content → report_files의 PDF·Word·JSON. 기간 합계와 일별 합계가 일치할 때만 그래프로 요약하고 개선 과제의 순위와 권장 시점을 분리한다. test_ai_report_content의 test_daily_sales_and_action_schedule에서 누락 날짜, 전체 내역 요청, 환불 중복과 출력 형식을 확인한다.
**M16 보고서 공통 서식과 이동 강조** — 매장 채팅 → 분석 리포트 → 분석 산출물. report_files가 저장된 보고서 지표로 PDF와 Word를 구성한다. crm-ai-history와 crm-report-artifacts는 대화 기록과 산출물 ID·형식이 맞는 카드로 이동한 뒤 바깥 클릭 시 강조만 해제한다. test_ai_report_content에서 날짜와 출력 형식을, Chrome에서 카드 내부·외부 클릭과 재렌더링을 확인한다.
**M16 Word 보고서 편집** — 분석 산출물 다운로드 시 report_files.word와 report_word_chart가 저장된 지표에서 차트별 내장 통합 문서, 방문 달력, 실행 과제 표를 생성한다. test_ai_report_content에서 차트 계열·셀 범위와 원본 수치 일치를 검증한다.

**M16 매장 AI 요청 최적화** — 매장 채팅 → agent.respond → merchant_routing.Plan → 기존 Harness 조회·승인 경로. 대화의 미완료 입력과 승인 상태를 유지하고, 모델이 요청한 도구 범위 확대는 ai_tool_events에 기록한다. 업무 데이터·권한·DB 스키마는 변경하지 않는다. tests/test_ai_merchant_routing.py에서 실제 요청 본문을 모의 전송으로 점검한다.

**M16 매장 AI 중복 호출 방지** — agent.respond가 단독 인사의 첫 호출에 최종 설정을 적용한다. merchant_routing.Plan.covers_sales는 store_sales_summary와 store_recorded_payments의 조회 기간과 집계 반환 여부를 확인한다. visits, sales_orders, payments의 기존 연결 기준과 채팅 카드 흐름은 유지한다. tests/test_ai_merchant_routing.py에서 모드별 호출 수와 조회 종료 조건을 검증한다.

**M16 누적 보고서** — 매장 채팅 저장 → report_artifacts.save_request → crm_ai_saved_reports 및 crm_ai_saved_report_files → 분석 산출물. 기존 대화가 새 분석의 앞부분과 일치하고 권한이 유지될 때 기존 형식도 함께 갱신한다. report_content와 report_files에서 검증된 지표, 목표 시나리오, 실행안을 구분한다. test_ai_sessions_db 및 test_ai_report_content로 검증한다.

**M16 매장 AI 업무별 도구와 판단 근거** — 매장 채팅 4개 모드 → agent.respond / merchant_routing.Plan → 기존 Harness READ 및 승인 미리보기. business_decision과 report_content가 payments의 기간별 금액에 같은 목표 계산을 사용한다. ai_execution_runs, ai_tool_events로 호출 수를 점검한다. 검증은 test_ai_merchant_routing, test_ai_answer_modes, test_ai_decision_support, test_ai_advice_synthesis 및 test_ai_report_content에서 수행한다.

**M16 경영 상담 호출 최적화** — agent._collect_decision_reads에서 Harness 권한을 재검증하여 visits, payments, sales_orders, sales_order_items 집계를 수집한다. decision_metrics와 business_decision이 기간별 관측값을 전달하고 최종 모델이 답변을 작성한다. test_ai_merchant_routing으로 중복 조회 방지, 상세 도구 복구, 검증 오류 처리 및 근거 전달을 확인한다.
**M16 매장 상담 판단 보존** — 매장 채팅에서 외부 검색이 실패해도 research_evidence.local_clauses가 자사 등록가와 모델 의견을 분리해 검증한다. 메뉴 등록가와 POS 항목 금액·건당/개당 계산값을 구분하고 ai_turns 답변에 검증된 근거와 독립 의견을 남긴다. test_ai_advice_synthesis에서 동일 가격의 표기 차이, 외부 근거 누락, 불완전한 POS 집계를 검증한다. 화면 및 저장 계약 변경 없음.
**M16 매장 상담 동적 위임** — 매장 채팅 → agent.respond → specialist.Specialist → ai_turns의 analysis_trace. 검색 보완·후보 평가·경제 또는 보고서 검토를 질문당 최대 3회로 관리한다. 기존 화면과 권한, DB 구조를 유지한다. test_ai_research_market과 test_ai_research_specialist에서 복합 위임, 근거 부재, 시간 부족, 중복 차단 및 429 복귀를 확인한다.
**M16 등록 매장 가격 비교** — 매장 채팅 → market_comparison.catalog_reference → business_decision → ai_turns의 decision_options → ai-decision-card 및 conversation_reports. 새 비교는 공개 비교 매장당 한 가격의 산술평균을 사용한다. test_ai_judgment_flow와 ai-store-results.test.mjs에서 평균과 중앙값이 다른 표본의 배수·매출 유지 수량·보고서와 이전 판본을 검증한다.
**M16 분석 산출물 최신본** — 채팅과 저장 메뉴 모두 report_artifacts.save_request로 같은 대화의 누적 분석을 저장한다. crm_ai_saved_reports와 crm_ai_saved_report_files의 기존 판본은 영수증 링크용으로 보존한다. store_ai_conversation_categories.visible_files와 crm-report-artifacts는 대화별로 열람 가능한 최신 판본만 표시한다. test_ai_sessions_db에서 형식 동기화, 제목·파일명 변경, 중복 저장, 실패 시 복구와 권한을 검증한다.
**M16 매장 성장 상담** — 매장 채팅 → agent._collect_decision_reads → 기간별 결제·환불과 sales_orders 집계 → decision_metrics.payment_goal → ai_turns의 decision_options. test_ai_merchant_routing에서 기간 불일치, 주문 수 고정·건당 순액 고정 시나리오와 검색 실패를 검증한다. test_ai_research_market에서 중간 검색 요청과 최종 판단의 정보 범위를 구분하고 ai-store-results.test.mjs에서 목표 카드를 확인한다.
**M16 누적 보고서** — 매장 채팅 → agent 및 sessions의 분석·저장 → report_artifacts.save_request → crm_ai_saved_reports와 crm_ai_saved_report_files. conversation_reports.edition_groups에서 권한과 대화 접두 이력을 확인한 판본을 보존하고 후속 분석을 분리한다. test_ai_sessions_db, test_ai_research_market, test_ai_report_content에서 재저장·실패·기간 혼용을 검사한다.

- C01·C02 | 고객 챗봇 매장 검색 → 더보기 → 상세·예약. discovery/store_reads와 ai/customer/store_reads가 stores, menu_items, 예약 정책에서 최대 20곳을 조회하고 모델에는 5곳만 제공한다.

- C05·C06·C07 | 고객 채팅 → 내 대기 순서 → 즉시 입장 확인. ai/agent.current_queue_reply, ai/customer/waitlist_reads, booking/waitlist_reads는 로그인 계정의 waitlist_entries만 조회하고 좌석은 기존 적격성 API로 검증한다.


**M16 매장 경영 상담 1차** — 매장 AI 상담에서 agent._finalize_decision은 모델의 판단을 보존한다. business_decision과 decision_metrics가 산출한 근거를 최종 모델 입력과 ai-decision-card에 전달한다. ai_turns 저장 계약은 유지한다.

**M16 검색 실패 시 경영 상담** — 매장 상담 응답(agent, external_search, research_evidence)은 검색 실패 시에도 내부 지표의 주체·단위·기간을 구분한다. specialist는 분석 응답 거절 사유를 제한된 상태 코드로 ai_turns의 기존 분석 기록에 전달한다.

**C06 고객 AI 예약 카드** — 고객 AI 내 예약 목록(ai-chat-parts.tsx)은 my_reservations 결과의 매장명·일시·인원과 예약 상태를 분리 표시한다. 취소하기는 기존 selected_booking_ref로 본인 예약 취소 확인 흐름을 연다.

**M16 매장 상담의 수치와 해석 분리** — 매장 AI 경영 상담 → agent._prepare_offers → decision_metrics.answer_values → presentation.render_decision → 기존 ai_turns·카드·보고서. OpenAI는 해석과 추천을 작성하고 서버는 해당 턴 수치·단위와 외부 인용을 분리 검증한다.

**M16 경영 상담 추천과 실행 구분** — 매장 AI 상담 → agent._prepare_offers → business_decision.resolve_choice → ai_turns의 대안 카드와 보고서 근거. 최종 모델은 기존 대안 하나를 선택하거나 추천을 보류하거나 새 검토안을 제안할 수 있다. decision_metrics는 기각된 안의 계산 근거도 제공한다. workflow.campaign_draft는 선행 검증이 필요한 안을 실행 준비에 사용하지 않는다. test_ai_decision_reassessment, test_ai_research_market, test_ai_advice_synthesis에서 표본 상한 초과, 공헌이익 유지 조건, 손실안 차단, 재설계와 기존 응답 호환을 검사한다.

**M16 경제 분석 근거 전달** — 매장 상담 → agent._model_request → business_decision.reasoning_input 및 decision_metrics.answer_values → ai_turns 분석 기록과 카드. 마지막 조회가 중복이어도 동일한 평가에서 8단계 근거와 수치 목록을 구성한다. test_ai_decision_support, test_ai_judgment_flow, test_ai_advice_synthesis에서 메뉴·구간 목표, 매출과 공헌이익 유지 문턱, 이전 반론 보존, 개인정보 제거 및 모의 HTTP 요청을 확인한다.

**M16 복합 상담 도구 선택** — 매장 채팅 → merchant_routing.route·Plan.extend → agent._plan_evidence → 기존 권한별 조회와 ai_turns. test_ai_merchant_routing에서 여러 영역을 묻는 조회, 평일 판촉과 인력 비교, 선택적 집계 확장, 조회 예산과 목표 도달 여부를 검사한다. test_ai_judgment_flow에서 대안 비교 문구와 인명 보호를 함께 검사한다.

**M16 경영 대안 독립 평가** — 매장 상담 → business_decision.Decision.evaluate·economic_analysis.PromotionAnalysis.evaluate → agent 최종 요청 → ai_turns 및 대안 카드. 현행 유지의 기회비용은 추천 후보 유무와 독립적으로 평가한다. test_ai_judgment_flow·test_ai_decision_support·test_ai_research_market에서 대안 순서 변경, 단일 제안, 명시적 유지안과 판단 보류를 검증한다. test_ai_economic_analysis에서 판촉별 공헌이익 유지 조건과 수용 한도를 검증한다.

**M16 상담 문장 보존** — 매장 상담 본문·대안 카드 → presentation.decision_display → privacy.ModelBoundary.display → 기존 ai_turns. test_ai_judgment_flow에서 병렬 명사구 보존과 명시된 인명·이전 문맥의 이름·외부 전송 보호를 각각 검사한다.

**M16 매장 대화 도구 선택** — 매장 채팅 → sessions.send_message / stream_message → agent.respond → merchant_routing.Plan → harness.dispatch → 기존 ai_turns·매장 조회 카드. 단독 인사는 도구 없이 응답한다. 업무별 최초 후보에서 모델이 필요한 영역을 추가 요청할 수 있다. 월간 비교는 모델이 선택한 주문·방문 범위로 기존 권한 검사와 공통 조회 예산을 사용한다. test_ai_merchant_routing, test_ai_merchant_stage04, test_ai_customer_decisions_db, test_ai_external_search, test_ai_economic_analysis에서 도구 수·선택·확장·월별 집계·CRM·승인 및 검색 실패 경로를 확인한다.

- M16 매장 경영 상담 · agent.respond → decision_options / 대화·보고서 근거. 선택·표시 필드 오류를 본문과 분리하고 추천은 WRITE 권한을 부여하지 않는다. test_ai_advice_synthesis 및 test_ai_judgment_flow에서 검색 실패, 부분 응답, 수치 단위, 추천과 승인 분리, 원문 없는 문장 변경 집계를 검증한다.

- M16 매장 경영 상담 · evaluate_business_decision의 선택적 economic_focus와 evidence_tools → Decision.evaluate → reasoning_input → synthesis_evidence → OpenAI 최종 요청. AI 대화·대안 카드·저장 근거에 기존 데이터 구조를 유지한다. test_ai_judgment_flow와 test_ai_advice_synthesis에서 단계 연결, 불확실성, 수치 동일성, 모의 요청을 검증한다.

- M16 매장 AI 개인정보 경계 · ModelBoundary.responses와 report_input에서 서버 집계 기준·도구 계획·개별 고객 자료를 구분한다. test_ai_privacy 및 test_ai_research_market에서 가상 개인정보 혼합, 역할 호칭, 지표 보존, 최종 분석 근거와 하위 모델 전송 범위를 확인한다.
- M16 매장 상담 → 분석 근거·보고서 · report_fields.fixed_text는 서버 집계 항목의 정의와 일치하는 고정 문구에만 적용한다. 고객 레코드와 동적 입력은 별도로 검증한다. public_provider._validate에서 Tavily 검색어와 해당 조사에서 반환된 추출 링크를 전송 전에 재검사한다. test_ai_privacy 및 test_ai_research_privacy에서 변조된 필드·검색어·URL 차단과 정상 요청 전달을 검증한다. DB 스키마 및 화면 변경 없음.
- M16 매장 상담 → 성장 목표 카드 → 분석 산출물 · conversation_reports.evidence가 AI 메시지의 decision_options에서 검증된 목표와 선택안을 읽는다. report_content와 report_files가 메뉴·구간·매장 기준을 구분한다. test_ai_report_content에서 매장과 메뉴 실적을 함께 담은 PDF·Word·JSON의 목표액과 수량을 대조하고 test_ai_sessions_db에서 조사와 동시 저장을 검증한다. 기존 메시지와 산출물 엔터티를 사용한다.
- M16 매장 상담 → 도구 응답 → 후속 분석 · privacy.ModelBoundary에서 명시된 이름 및 고객 필드와 비개인 도구 문구에서 추정한 후보를 구분한다. test_ai_privacy에서 가상 연락 대상의 노출 차단, 중복 가명 치환 방지, 명시적 인명 우선 적용을 검증한다. 기존 ai_messages와 카드·산출물의 데이터 구조를 유지한다.
- M16 매장 AI 상담 → 공개 조사 및 의사결정 → 최종 답변. API의 research_evidence, public_provider, research_loop, external_search에서 공개 지역·품목만 전송하고 복합 메뉴명은 요청 내 해시로 대조한다. 지정 기관 검색과 월 요금 귀속, 연도 경계의 기준월, 미충족 사유 분리를 test_ai_research_scopes와 test_ai_research_depth로 확인한다. business_decision과 agent의 대안별 대체 가능성·미산출 손익분기 정보는 test_ai_decision_support로 검증한다. 기존 매장·메뉴·POS와 AI 대화 엔터티를 유지한다.
- M16 매장 AI → 전송 전 확인에서 CRM 고객 찾기 → /ai/sessions/{id}/read-page → 고객 선택. sessions.send_message와 router.chat은 모호한 이름을 저장·모델 요청 전에 보류한다. store_customers, ai_sessions, ai_turns, ai_messages 구조 유지. test_ai_privacy와 test_ai_sessions_db에서 입력 수정, 동명이인, 미등록 고객, 타 계정 차단과 미저장을 확인한다.
**M16 매장 AI · 현재 요청 우선**  `ai-chat.tsx` → 세션 메시지 → `agent.respond` → `merchant_routing.Plan.request`. 초기 업무 후보가 없으면 OpenAI가 직접 답하거나 현재 발화에서 요청을 인용해 필요한 업무 영역을 선택한다. 기존 도구 실행 권한 및 승인 검사를 거치고 ai_sessions, ai_messages, ai_turns, ai_tool_events를 그대로 사용한다. test_ai_merchant_routing에서 대시보드, 이전 조회, 현재 요청 인용, 추가 영역 선택을 검증한다.

**M16 매장 AI · 경영 상담과 표시 보호**  매장 채팅 → 기존 메시지 API → agent.respond → 판단 본문과 대안 카드. 화면·데이터 엔터티 변경 없음. merchant_routing은 허용된 업무 후보만 제시하고 OpenAI가 도구와 대안 유형 및 대체 가능성을 지정한다. business_decision은 8단계 근거와 계산을 연결한다. privacy는 모델이 새로 쓴 일반 역할 표현을 원본 범위와 대조하며 외부 전송에는 표시 규칙을 적용하지 않는다. specialist와 research_loop의 거부·검색 단계는 기존 분석 기록에 비식별 분류로 남긴다. test_ai_merchant_routing, test_ai_privacy, test_ai_decision_reassessment, test_ai_judgment_flow, test_ai_research_specialist에서 권한 범위, 표시, 기간, 모델 선택, 공개 검색과 오류 복귀를 검증한다.

**M16 매장 AI · 양식과 조회 범위**  매장 채팅에서 모델이 `open_campaign_form`을 선택하면 `agent.respond`와 `workflow.campaign_draft`가 미제출 양식을 표시한다. 캠페인·쿠폰 변경은 기존 확인과 승인 경로에서만 실행한다. 매출·POS 조회는 분석 계획의 날짜 쌍을 검증하며 외부 조사 의사는 `Decision.needs_market`에서 확인한다. `test_ai_customer_decisions_db`, `test_ai_merchant_routing`, `test_ai_privacy`에서 양식 수정·승인, 기간·조사 선택, 역할 표현과 개인정보를 검증한다.

**M16 매장 경영 상담 · 개인정보 표시 경계**  agent._finalize_decision과 presentation.decision_display는 모델이 작성한 본문과 대안 필드를 한 번에 privacy.ModelBoundary.display로 전달한다. 대화·조회 결과·외부 자료의 신원 단서는 보호하며 모델의 별도 역할 신고를 받지 않는다. 기존 대화 메시지와 카드의 표시 결과를 저장하고 보고서용 외부 전송 검사는 분리한다. test_ai_privacy, test_ai_advice_synthesis, test_ai_merchant_routing에서 원문 재생, 출처 혼합, 출력 형식과 전송 보호를 검증한다.

**M16 매장 AI · 직원 명단 조회**  점주가 매장 채팅에서 명단을 요청하면 store_staff_summary(show_roster=true)가 표시용 카드 표식만 만든다. sessions._crm_display는 응답·재조회 시 store_staff.staff_rows에서 점주 권한을 재검증하고 store_staff와 accounts의 활성 소속 이름·역할·허용 권한을 연결한다. 직원 이름 검색은 카드 안에서만 처리한다. test_ai_customer_decisions_db.test_owner_staff_roster_display_only에서 모델 입력, 저장본, 분석 입력, 접근 종료와 권한 거부를 검증한다.
**M16 매장 채팅 · 분석 산출물 제목**  `report_artifacts._edition`은 새 판본의 분석 문단·지표·성장 목표를 `conversation_reports.edition_title`에 전달한다. 전체 보고서 작성 경로는 기존 OpenAI 제목을 재사용한다. `crm_ai_saved_reports.report_title`과 파일을 판본별로 공유한다. `test_ai_sessions_db`와 `test_ai_conversation_reports`에서 누적 범위, 제목 검증, 형식 추가 시 재호출 방지를 확인한다.
**M16 매장 AI · 인명과 일반 표현 구분**  매장 채팅의 `privacy._strong_identity`와 `contacts.Contacts`에서 이름 항목과 일반 요청을 구분한다. 계정·매장 고객 등록명 일치 위치를 개별 확인한다. `test_ai_contacts`에서 대화 간 가명 전파 방지, 카드와 보고서의 일반 표현 유지, 명시적 이름 필드 보호를 확인한다.
등록명과 겹친 복합어·지명의 글자별 판정, 불완전한 인식 구간과 개인 기록 조회의 보호도 같은 테스트에서 검증한다.
**M16 매장 AI · 보고서 재저장**  `report_artifacts.save`는 구버전이 질문을 복사한 제목만 갱신한다. `test_ai_sessions_db`에서 같은 판본의 `crm_ai_saved_reports`와 `crm_ai_saved_report_files` 제목·파일명 일치와 기존 ID 유지를 검증한다.
**M16 매장 AI · 예약 후속 조회**  `sessions._reservation_reference`는 직전 당일 예약 카드의 유일한 이름 일치를 예약 관리 권한 재검증 후 위치로 바꾼다. `reservations`의 매장 현지 시각을 사용한다. `test_ai_sessions_db`, `test_ai_agent`에서 동명이인, 불완전 목록, 모델 입력과 채팅 기록의 이름 보호를 확인한다.
매장 채팅의 `MerchantReadView`에서 동명이인 두 행을 각각 선택하여 서로 다른 `selected_booking_ref`가 기존 예약 상세 조회 흐름으로 전달되는지 검증한다. 별도 고객명 검색 양식은 제거한다.
**M16 매장 AI · 후속 질문**  `sessions.send_message`는 매장 권한 확인 후 `ai_messages`와 `ai_turns`에서 이력을 복원한다. `harness.recent_evidence`는 보고서와 같은 집계 근거를 추출하고 `agent.respond`가 이전 답변에 연결해 모델에만 전달한다. `test_ai_sessions_db`와 `test_ai_merchant_routing`에서 기간 전환, 기록 없음과 0원, 추천 근거, 개인정보·승인 제외 및 도구 없는 재설명을 검증한다.

**M16 예약 호출 · C07 웨이팅 신청**  선택한 예약은 `agent.respond` → `merchant_records` → 승인 → `store_visit_writes.call_pos_arrival`로 연결한다. `reservations`와 `seat_allocations`의 매장·배정 좌석을 확인하고 `pos_arrivals`와 `reservation_events`에 호출을 기록한다. 고객 채팅은 같은 매장의 신청 요청에 인원이 보충되면 `public_waitlist_policy`로 다시 확인하고 `submit_waitlist` 승인 후 `waitlist_entries`에 접수한다. `test_ai_customer_decisions_db`에서 승인 전 무변경과 재승인 시 단일 처리, `test_ai_customer_routing`에서 단순 조회 분리를 검증한다.

**M16 매장 분석 산출물 제목**  매장 채팅 → 분석 산출물 저장 시 report_analysis.title_subjects와 conversation_reports.edition_title이 질문별 조회 지표에서 주제명을 추출하여 crm_ai_saved_reports와 파일의 공통 제목에 반영한다. test_ai_conversation_reports에서 요약 후 주제 유지와 부수 설명 제목 대체를 검증한다.

**M16 매장 AI · 주간 영업시간 변경**  매장 채팅 → replace_weekly_hours → merchant_settings.weekly_patch → 승인 → store_hours.replace_weekly_hours. operating_hours의 기존 영업일과 월~금·토~일 범위를 적용하고 operating_exceptions는 유지한다. test_ai_customer_decisions_db에서 정기휴무, 오픈만 변경, 평일 브레이크 및 토요일 마감 동시 변경, 완료 카드와 중복 승인을 검증한다.

**M16 가격 상담**  금액을 포함한 경영 후속 질문에서도 evaluate_business_decision을 선택할 수 있다. 제안가의 원화 환산값을 원문과 대조하고 POS 항목 수량으로 매출 유지 조건을 계산한다. ai_turns의 price_binding 진단 및 test_ai_decision_support·test_ai_merchant_routing에서 제안가·원가·현행가 구분과 후속 상담을 검증한다.

**M16 경영 상담**  evaluate_business_decision의 8단계 관측·가설·계산 결과를 검색 계획과 최종 답변 요청에 보존한다. OpenAI가 분석 관점과 핵심 근거를 고른다. ai_tool_events 및 기존 POS 조회를 유지하며 test_ai_judgment_flow와 test_ai_research_market에서 요청별 근거 보존과 외부 공개 범위를 검증한다.

**M16 웨이팅 호출 상태**  매장 채팅 수동 호출은 도구·승인·실행에서 제외한다. 관리 화면 호출 후 입장과 POS 배치도 표시는 유지한다.  매장 채팅에서 store_active_waitlist로 waitlist_entries의 대기·호출 중 상태를 확인한다. store_recall_candidates는 만료 정책만 제공한다. 호출 뒤 정책을 조회해도 만료로 오안내하거나 추가 실행하지 않는지 test_waitlist_card_name_call_approval에서 확인한다.

**M16 좌석 현황**  매장 AI store_current_seats·store_pos_tables는 floor_plan_versions·floor_plan_placements의 조회 당시 배치를 카드에만 전달한다. 회전 좌표, 권한, 모델 입력 제외, 좁은 창에서 목록 전환과 배치도 크기를 검증한다.

**M16 매장 AI · 웨이팅 호출 및 요일 대조**  일부 조회 실패 시 agent가 성공 카드와 모델의 설명을 보존하고 audit가 ai_tool_events에 고정 오류 분류만 기록한다. test_partial_read_keeps_summary_and_model_explanation으로 확인한다.  웨이팅 상세와 함께 조회된 좌석은 승인 카드가 없으면 presentation.visible에서 좌석 현황 또는 POS 테이블 카드로 표시한다. test_ai_merchant_routing에서 표시 누락과 중복을 검증한다.  store_current_waiting 요약 → 오른쪽 목록 보기 → 세션에 새 READ 응답 저장(queue_list, 동일 request_key 재사용 검증) → store_active_waitlist에서 상태 필터 적용 후 페이지 조회(혼합 24팀 검증). waitlist_reads.queue_counts는 매장별 활성 waitlist_entries의 대기·호출 팀 수와 인원을 집계한다. 현재 좌석 카드에서 예약 관리 권한이 있으면 집계를 함께 표시하고 POS로 이동한다. test_ai_merchant_stage04에서 페이지별 총인원을 확인한다.  웨이팅 상세를 포함한 목록의 호출하기(대기 중인 팀에만 표시) 또는 직전 목록의 단일 고객명 → sessions._waitlist_call_reference → 선택한 waitlist_entries 대상 확인 → call_waitlist 승인. test_ai_customer_decisions_db에서 동명이인·부분 목록·상태 변경·중복 승인을 검사한다. operating_hours 변경 전 merchant_settings.verify_weekly_scope가 단일 요일과 제안 범위를 대조하며 test_ai_merchant_routing에서 불일치를 검사한다.

**M16 매장 AI 경영 상담**  매장 채팅 → agent.respond → business_decision의 조회·계산 근거로 OpenAI가 잠정 판단 → specialist.review의 비식별 독립 검토 → OpenAI 최종 선택과 대안 카드. 위임과 여유 호출이 있는 경우에만 잠정 판단을 요청한다. ai_turns.response_json의 내부 analysis_trace에 판단 코드와 선택 번호를 남기며 원문은 기록하지 않는다. test_ai_research_specialist, test_ai_research_market, test_ai_judgment_flow에서 위임 순서, 비식별화, 실패 복귀, 대안 교체와 실행 권한 분리를 검증한다.

**C06·M16 고객 및 매장 AI**  ai-chat.tsx 공통 대화창에서 최신 메시지와 75px 이상 떨어지면 하단 중앙에 이동 버튼을 표시한다. 클릭 후 끝으로 이동하고 버튼이 사라지는지 확인한다. 드래그 선택 중 가장자리 자동 스크롤을 유지하며 Chrome에서 막대만 4px로 표시한다. 매장 창은 우측 하단 장식 없이 크기 조절을 유지한다. API와 데이터 변경은 없다.

**M16 매장 AI 가격 상담**  agent와 business_decision은 자사 제공 단위를 일괄적으로 가설로 지정하지 않는다. specialist는 비식별 상품 유형을 받아 검토한다. 비교 매장과의 동등성 검증, POS 단가 대조, 기존 화면과 저장 구조를 유지한다. test_ai_research_market, test_ai_research_specialist, test_ai_advice_synthesis로 확인한다.


**M16 매장 경영 상담 · 근거 확인 후 대안 생성**  매장 채팅에서 evaluate_business_decision은 목표와 조회 조건을 수집한다. agent.py와 business_decision.py는 매장 메뉴와 POS 주문 조회 후 경제 분석을 바탕으로 대안을 설계하고 시뮬레이션한다. specialist.py의 선택적 반론과 최종 선택은 권한이나 업무 실행을 생성하지 않는다. test_ai_judgment_flow.py와 test_ai_research_specialist.py에서 계획 스키마, 독립 대안 검증, 수치 가정과 반론 전달을 확인한다.

**M16 한국어 개인정보 검사**  매장 채팅·직접 호출의 agent.respond와 privacy.ModelBoundary에서 사용자 입력, 카드, 보고서, 공개 검색의 로컬 인명 검사를 통합한다. store_customers와 store_staff의 등록명 조회 권한을 유지한다. test_ai_contacts.py와 test_ai_privacy.py에서 문장 보존, 인명 차단, 검사 실패 시 중단을 검증한다.

M16의 `contacts`는 요청별 등록명과 개인 기록 문맥을 대조한다. `privacy`에서 공개 검색용 기밀 금액 보호를 유지한다. `test_ai_contacts`에서 매출·인건비가 들어간 분석과 개인 호칭이 섞인 문장의 보호 범위를 확인한다. 기존 화면과 데이터 엔터티를 유지한다.

**M16 매장 채팅 표시**  앱 호칭과 뒤따르는 개인정보를 분리 검사한다. agent와 presentation은 즉시 응답과 복원 시 가명 코드를 숨기고 sessions는 매장 권한과 store_customers 단일 대상 확인 후 화면에만 등록명을 표시한다. test_ai_contacts와 test_ai_merchant_stage04에서 인사, 혼합 입력, 동명이인과 타 매장을 검증한다. 화면 및 DB 구조는 유지한다.

M16 매장 채팅 · agent.respond → jev.classify → merchant_routing.Plan. 기존 ai_sessions, ai_turns와 매장별 업무 엔터티를 유지한다. test_ai_jev 및 test_ai_merchant_routing에서 업무별 후보, 미전송, 장애 복귀와 후보 확장을 검사한다. [Jev 설정 및 검증](../team/merchant-jev.md)

**M16 매장 AI · 역할별 검증과 실행 그래프**  매장 채팅과 분석 산출물에서 `agent.respond`, `turn_graph`, `role_agents`, `conversation_reports`가 요청별 도구 권한, 분석 초안, 독립 검토 및 편집을 연결한다. 기존 대화·메시지·보고서·승인 데이터를 사용한다. `test_ai_turn_graph`, `test_ai_merchant_routing`, `test_ai_research_specialist`, `test_ai_conversation_reports`로 검증한다. [흐름과 설치](../team/merchant-graph.md)
**M16 매장 채팅 · 분류와 추천 검증**  `agent.stage_classify`에서 Jev가 채택된 경우 업무 후보를 한 번만 분류하고, OpenAI가 도구와 독립 검토를 선택한다. `business_decision`은 기존 매장·메뉴·POS 근거로 시뮬레이션하며 외부 자료 부족만으로 조언을 배제하지 않는다. `test_ai_jev`, `test_ai_merchant_routing`, `test_ai_judgment_flow`에서 역할 분리 및 카드 일관성을 검사한다.
**M16 매장 채팅 · 분석과 캠페인 양식**  `agent.respond`와 `workflow.campaign_draft`에서 선택된 도구로 초안과 분석을 연결한다. 기존 대화 메시지·캠페인·쿠폰·승인 기록을 사용한다. `test_ai_merchant_routing`, `test_ai_workflow`, `test_ai_customer_decisions_db`로 혼합 요청, 인용 검증, 승인 전 미실행을 확인한다. [실행 경계](../team/merchant-graph.md)
**M16 매장 채팅 · 근거 선택**  `agent._plan_evidence`와 `merchant_routing`에서 대화·매장 집계·공개 조사 근거를 연결한다. `test_ai_merchant_routing`과 `test_ai_research_evidence`에서 내부 조회 순서, 외부 조사 생략, 실행 예산을 검증한다. [진행표](../team/merchant-graph.md#python-개입-정리-진행표)
**M16 매장 채팅 · 최종 답변 보존**  `agent.stage_publish`와 `_finalize_decision`에서 경영 상담 본문과 대안 카드 선택을 분리한다. 기존 `ai_turns`와 분석 산출물에 같은 표시용 분석을 전달한다. 화면·권한·데이터 구조 변경은 없다. `test_ai_judgment_flow`, `test_ai_advice_synthesis`, `test_ai_merchant_routing`에서 구형 응답 혼입, 외부 근거 부족 안내 및 보고서 저장 문구를 검증한다.

**M16 매장 채팅 · 경제 분석과 역할별 검증**  일별 조회·대안 카드·캠페인 초안·보고서 저장은 기존 화면과 승인 흐름을 사용한다. `agent`, `role_agents`, `economic_analysis`, `business_decision`, `workflow`에서 모델이 지정한 범위와 근거를 검증한다. 기존 매장 방문·메뉴·대화·보고서 엔터티를 유지한다. `test_ai_economic_analysis`, `test_ai_decision_reassessment`, `test_ai_turn_graph`, `test_ai_workflow`, `test_ai_merchant_routing`에서 판촉 계산, 대안 순서, 재시도 제한, 승인과 저장 범위를 확인한다.

**M16 매장 채팅 · 개발 관측**  `scripts/dev_langfuse.py`는 `role_agents.request`의 교정 인자를 전달한다. `test_dev_langfuse`와 `test_ai_merchant_routing`에서 업무 그룹 확장 전후 교정 횟수, 비식별 기록과 실패 시 실행 차단을 검증한다. 기존 대화 엔터티와 화면, 승인 흐름은 동일하다.

**M16 업무 확인** 매장 채팅에서 JEV가 분류를 유보하면 기존 말풍선으로 한 가지를 묻고 사용자 답변을 받아 JEV로 역추적한다. 새 화면 없이 agent와 merchant_routing이 실행 도구를 비우고 ai_turns의 _slots와 ai_messages에서 직전 확인 문맥을 복원한다. test_ai_merchant_routing과 test_ai_sessions_db에서 재분류와 상태 종료를 검증한다.

**M16 매장 채팅 업무 후보 검증** 기존 말풍선과 ai_turns·ai_messages를 유지한다. jev와 role_agents에서 정방향과 역추적 결과가 일치하는 조회·분석을 도구 후보로 복구한다. agent는 직전 대안 순서와 POS 주문 기간을 참고로 제공하고 OpenAI가 사용할 도구와 조회 기간을 선택한다. test_ai_jev와 test_ai_merchant_routing에서 잘못된 점수, 불일치, 변경 차단, 도구 없는 응답과 후속 확장을 검증한다. [세부 기준](../team/merchant-jev.md)

**M16 매장 분석 계획 교정** 단독 계획이 스키마 검증에서 탈락하고 다른 조회나 보고서·승인 처리가 없는 경우, 기존 한 번의 교정 기회에서 OpenAI가 계획 수정 또는 누락 정보 질문을 선택한다. role_agents와 agent가 질문과 도구의 혼합을 차단하고 기존 채팅 말풍선과 ai_turns의 확인 상태를 재사용한다. test_ai_turn_graph와 test_ai_merchant_routing에서 추가 실행 없이 질문으로 종료하는 경로와 임의 도구 거부를 확인한다.

**M16 분석 근거와 확인 질문** 매장 채팅의 기존 본문과 카드, ai_turns·ai_messages를 사용한다. business_decision은 가격·성장 등 계산에 필요한 조회와 모델이 요청한 조회를 구분한다. agent는 남은 선택 조회를 건너뛸 수 있게 하고, presentation은 구형 분리 응답의 지표를 현재 분석의 메뉴·POS·비교 표본에 대조한다. test_ai_decision_reassessment와 test_ai_merchant_routing, test_ai_jev에서 잘못된 단위, 누락된 출처, 임의 조회 방지와 다중 확인 문맥을 확인한다.

**M16 매장 채팅 업무 분류** JEV 비활성 시 agent.stage_classify와 merchant_routing.Plan.openai에서 OpenAI가 직접 답변 또는 업무 그룹을 선택한다. ai_turns와 예약, 매장 POS 데이터의 접근 범위는 유지한다. test_ai_merchant_routing에서 인사와 예약·대기·매출·상담의 도구 범위를 검사하고 test_ai_store_isolated_integration에서 실행과 승인 흐름을 확인한다.
**A03 회원 탈퇴** 고객 마이페이지에서 로그아웃 옆 탈퇴하기 → 재확인 → 예정일 표시 → 신청 취소 또는 만료. auth.py의 /auth/withdrawal GET·PUT·DELETE는 본인 계정에만 적용한다. 0050 accounts.withdrawal_due_at과 auth_sessions를 사용한다. tests/integration_auth.py에서 중복 신청, 취소, 만료, 로그인 차단과 세션 폐기를 검증한다.

**M16 경제 분석과 보고서 작성** 매장 채팅의 agent와 business_decision에서 OpenAI가 필요한 조회와 사용자 수치의 용도를 결정한다. 이전 조건은 같은 메뉴의 후속 질문에서 reuse_inputs로 선택한다. 계산과 권한 검증은 서버에 남는다. conversation_reports와 manus_report가 비식별 근거로 제목과 본문을 작성한다. 기존 crm_ai_saved_reports와 crm_ai_saved_report_files 저장 및 다운로드 흐름은 유지한다. test_ai_decision_support, test_ai_judgment_flow, test_ai_research_privacy, test_ai_conversation_reports, test_ai_sessions_db로 검증한다.
**A03 안내 검증** 마이페이지에서 /auth/me의 available_stores 유무별 탈퇴 신청·취소 문구를 확인한다. accounts.withdrawal_due_at 처리에는 변경이 없다.

**M16 경영 상담 및 쿠폰 미리보기** 매장 채팅에서 agent와 merchant_routing이 선택된 예약·CRM 참조에 맞는 도구를 제시하고 모델이 사용 여부를 결정한다. business_decision과 economic_analysis는 원문 수치와 손실·회수 조건을 검증하고 대안 카드에 비용 경고를 남긴다. workflow에서 미확인 금액으로 쿠폰을 준비하지 않는다. ai_turns, ai_messages 및 기존 승인·보고서 저장 구조를 유지한다. test_ai_merchant_routing, test_ai_decision_reassessment, test_ai_economic_analysis, test_ai_workflow, test_ai_customer_decisions_db에서 검증한다.

**2026-12-18 A01 소셜 첫 가입 화면·API 변경:** 1번 공통 진입 흐름에서 OAuth 미등록 제공자 ID의 `signup_required` 화면은 이름·첫 이용 유형·동의만 받으며 기존 EatLog 로고를 표시한다. `customer-pages.tsx`·`auth-client.ts`에서 mock 코드 입력을 제거하고 `social.py`의 `/auth/social/complete`는 `auth_pending_social` 쿠키를 검증해 `accounts`·`account_profiles`·`auth_identities`·`auth_sessions`를 트랜잭션으로 만든다. `account_person_keys`·`identity_verifications`에 소셜 가입의 가짜 확인 기록을 만들지 않는다. 같은 제공자 ID 유일성·재로그인·명시적 연결은 [V01](verification-scenarios.md)로 검증한다. 다른 제공자 간 동일인 자동 판별은 미구현이며 와이어프레임의 mock 가입 설명은 [대조표](wireframe-reconciliation.md)의 이 변경으로 대체한다.

**2026-12-18 M06·M17 POS 메뉴 분류:** CRM POS 주문 입력의 메뉴 선택 영역을 전체·음식·사이드·음료·주류 탭으로 구분한다. 기존 GET /stores/{store_id}/pos/menu의 menu_kind와 menu_items를 사용하며 주문 생성·결제 API 및 DB 구조는 변경하지 않는다. 검증: V109, 웹 빌드 통과; 실제 POS 화면 확인은 미검증.


**2026-12-22** M01·M03 / CRM 매장 설정 1D~1F — CrmStoreSettings에서 영업·휴게·특별 영업 시각을 30분 단위로 선택한다. 정책 확인란과 점주 공개 미리보기는 기존 store_hours, settings/policies, publication-readiness 및 publication API를 사용한다. operating_hours, operating_exceptions, operating_policies, stores 구조 변경 없음. 검증 V110.


**2026-12-23 C01·C02·C05·C06 / V111·V112** 고객 검색 → 매장 상세 → 예약 일정. discovery의 kakao_places와 store_reads는 공개 stores와 menu_items 검색 결과 및 카카오 주소를 선택 지역으로 제한한다. store_detail과 booking/reservation_slots는 operating_policies, operating_hours, operating_exceptions, seat_allocations를 바탕으로 예약 안내를 구분한다. 기존 좌석 선택과 예약 생성·변경 트랜잭션은 유지한다.

**2026-12-23 C01·C02 / V113** 검색 결과 정렬 선택 → customer-booking-flow.tsx → POST /customer/discovery/store-order (discovery/store_reads.py). 공개 활성 매장의 reviews 공개 평균, visits 최근 30일 실제 방문, store_publication_events 최초 공개 시각을 사용한다. 공개 이벤트가 없는 매장은 생성일을 사용한다. 조회 전용이며 응답에는 정렬된 공개 매장 ID만 담는다. 정렬할 때 고객 위치를 요청하지 않는다.

**2026-12-23 A01·C11·M01·C01·C02·C04 / V114** 고객 가입 직후와 마이 → 관심매장 · 홍보 수신에서 GET/PUT /customer/me/visit-purposes를 사용한다. 매장 설정 1A는 GET/PATCH /stores/{store_id}/settings로 visit_purposes를 관리한다. 0051의 visit_purposes를 기준으로 account_visit_purposes와 store_visit_purposes를 분리한다. discovery의 공개 매장 검색·상세에 매장 방문 목적을 제공한다.

**2026-12-23 M07·M10·C09·C10 / V115** POS 매장 멤버십 등록 → POST /stores/{store_id}/memberships → store_memberships, membership_events. 가입 시 issued_coupons 자동 발급과 welcome_coupon_id 응답을 제거했다. 이벤트 발행은 store_campaigns에서 처리한다.
