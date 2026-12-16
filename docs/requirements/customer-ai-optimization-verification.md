# 고객 AI 하네스 검증 · 2026-12-16

## 환경과 범위

- jisoo에서 cd1a659 → cc33f11 fast-forward 후 기존 작업을 복원했다. 비교 대상은 복원된 AI 소스다. 개발 DB 이력에는 0049까지 적용돼 있었고 0037 별도 호환 이력을 유지했다.
- Windows PowerShell, apps/api/.venv, PostgreSQL eatlog_ai4_test. 실행 중 외부 HTTP를 차단하고 로컬 테스트와 MockTransport만 허용했다. FastAPI의 정기 처리 lifespan을 비활성화했다.
- 사양서 질문 1–40의 [첫 요청 비교](../team/customer-ai-token-benchmark.md)는 모의 HTTP 경계에서 측정했다. 문맥을 사용한 자동화 검사는 별도다.

## 작업과 확인 방법

|단계|확인 내용|결과와 보완|
|---|---|---|
|0–1|이력 집계와 [지침·스키마 조사](../architecture/customer-ai-prompt-inventory.md)|기본 READ 25종, 조건부 2종, 미리보기 9가지 작업과 별도 리뷰 폼 확인|
|2|agent.py, tools.py|직원 안내를 고객 지침에서 분리하고 관심 매장 홍보 수신 동의를 이벤트 설명에 반영|
|3|customer/routing.py|첫 40개 측정 중 매장 답변 문의가 검색에만 연결되는 문제를 발견해 리뷰·문의 문맥을 복원|
|4|write_preview.py, agent.py|미리보기 작업별 참조 스키마와 실제 action을 확인. 잘못된 작업을 주입하는 추가 검사에서 지역변수 초기화 순서 오류를 발견하고 수정|
|5|agent.respond|미확인 알림 전체 건수는 단일 모의 모델 요청, 변경 미리보기는 승인 대기. 실패 시 call_id를 유지하고 오류로 전달|
|6|격리 DB 회귀|첫 실행 593건 중 실패 2건, 오류 18건. 테스트 DB 0049 누락, 예약 계약 변경 후 문자열 대역, 고객 지침 직접 호출 분기 누락을 수정|
|7|동일한 40개 첫 요청|평균 제공 도구 25.93 → 7.90개. 실제 모델 판단이나 청구량은 미측정|

격리 DB는 미적용 목록이 0049 하나임을 확인한 다음 scripts/migrate_auth.py의 main(seed_demo=False)을 실행했다. test_ai_write_integration은 get_booking_write_contract()의 실제 데이터 클래스를 사용하며 공통 예약 경로에 demo_only=None인 계약이 전달되는지 검증한다. 실제 예약 정책과 승인 서비스는 수정하지 않았다.

## 실행

- 최종 AI 회귀 599/599 통과, 190.668초. Responses MockTransport 요청 488회이며 실제 외부 호출은 없었다. git diff --check에서 공백 오류는 없었고 Windows 줄바꿈 변환 경고가 있었다.

- PYTHONPATH를 apps/api/src로 지정하고 `apps/api/.venv/Scripts/python.exe -B -m unittest discover -s tests -p test_ai_customer_routing.py`로 집중 검사 6건 통과.
- scripts/test_ai_offline.py를 격리 DB와 가짜 자격증명을 지정한 Python 래퍼에서 실행했다. 고객 백엔드는 동일 래퍼의 discovery만 tests/customer/test*.py로 바꿔 54건 통과했다. 시드 예약 저장과 방문 처리는 test_booking_storage의 격리 시나리오로 확인했다.
- 변경 전후 비교는 agent.respond의 첫 전송 본문을 캡처하고, 대화 후속 동작은 test_ai_discovery, test_ai_slots, test_ai_waitlist_live, test_ai_customer_routing으로 확인했다.

## 검증 경계

|사양서 범위|관련 검사|한계|
|---|---|---|
|1–8 검색·지역·가격|test_ai_discovery, test_ai_store_isolated_integration|실제 지도 공급자 품질 미측정|
|9–21 예약·웨이팅|test_ai_customer_decisions_db, test_ai_waitlist_live, test_booking_storage|실제 고객 데이터 변경 없음|
|22–36 개인 조회·리뷰·혜택·문의|test_ai_customer_routing, test_ai_stage05_reads, test_ai_customer_decisions_db|자연어별 실모델 도구 선택률 미측정|
|37–40 복합|test_ai_customer_routing, test_ai_store_isolated_integration|도구 노출과 모의 연쇄 호출을 검증. 실제 40개 업무 완료율 미측정|
|41–50 소유권·승인·변경·중복·오류|test_ai_stage_gate, test_ai_customer_decisions_db, test_ai_write_prepare, test_ai_customer_routing, test_ai_agent|기존 계약과 모의 오류 검증. 각 상황의 실모델 대화 재현은 하지 않음|
|매장 모드|test_ai_research_market, test_ai_answer_modes, test_ai_merchant_stage04|매장 실제 모델 호출 없음|

새로운 표현에서 영역 선택이 지나치게 좁아질 수 있다. 허용 도구가 없으면 추가 질문이나 다음 턴이 필요하다. 실제 응답 자연스러움, 재시도 빈도, 화면 체감 속도는 별도 검증이 필요하다.
