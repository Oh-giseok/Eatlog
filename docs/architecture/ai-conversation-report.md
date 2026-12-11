# M16 매장 대화 보고서

매장 대화 기록 또는 플로팅 챗봇의 대화 메뉴에서 **파일로 저장**을 선택한다. PDF는 배포·인쇄용, Word는 편집용, JSON은 구조화 데이터 전달용이다. 갤러리의 **매장 대화 · 보고서 파일 저장**은 합성 예시를 사용한다. 개발 서버 주소는 http://localhost:5173/dev/ai-card-gallery 이다.

## 팀원 설치

저장소 루트에서 기존 가상환경에 프로젝트 의존성을 설치한다.

```powershell
apps/api/.venv/Scripts/python.exe -m pip install -e "apps/api[test]"
apps/api/.venv/Scripts/python.exe -m pip check
```

API 실행만 필요한 환경은 `-e apps/api`로 설치한다. reportlab 4.5.1 및 python-docx 1.2.0은 런타임 의존성이며, pypdf 7.3.1은 test extra다. 기존 Pillow 제약을 유지한다. PDF는 API 패키지에 동봉한 NanumGothic-Regular.ttf(OFL)의 사용 글자를 임베딩한다. 새 환경변수와 Node 패키지는 필요 없다. 기존 서버의 OpenAI 모델 및 서버 키 설정을 사용한다. 설치 후 기존 API 서버를 재시작한다.

## 다운로드 계약

`POST /ai/sessions/{session_id}/report/{pdf|docx|json}?store_id={현재 매장}`은 기존 직원 세션 쿠키를 사용한다. 웹 프록시는 /api를 앞에 붙인다. 정상 응답은 attachment 및 RFC 5987 UTF-8 파일명, Cache-Control private, no-store를 포함한다. 범위가 다른 세션은 404, 권한 회수는 403, 보고서 생성·변환 실패는 503이다. 어떤 형식도 대화 메시지를 추가하지 않는다.

## JSON 1.0

루트는 UTF-8 객체다. 소비자는 schema_version을 확인하고 알 수 없는 필드를 건너뛴다. 누락된 지표를 0으로 바꾸지 않는다.

| 필드 | 타입 및 의미 |
|---|---|
| schema_version, report_type | 문자열 1.0 및 merchant_conversation |
| store_id, store_name | 서버에서 확인한 매장 ID 및 이름 |
| created_at | 보고서 최초 생성 시각, UTC 오프셋 포함 ISO 8601 |
| report_title, summary | 편집된 제목과 핵심 요약 |
| analysis_periods | 집계 카드의 기간 객체 배열. date는 단일 날짜, end_exclusive는 미포함 종료 경계다. 기존 start_date/end_date, start/end 및 period_start/period_end는 원본 경계를 보존한다. |
| metrics | name, value, unit, period, recorded_at, basis, source, classification, message를 가진 배열. value는 원본 숫자 또는 정밀도를 보존한 금액 문자열이다. recorded_at은 메시지 저장 시각이다. |
| analysis_sections | category, heading, body 및 근거 메시지 순번 messages(1부터). 사용자 요청·가정, AI 분석, 운영 제안, 실행 계획, 분석 한계, 외부 자료 검토를 구분한다. |
| sources | 저장된 외부 자료의 title, publisher, url, excerpt, published_date. 게시일을 알 수 없으면 null이다. |

실제 수치 표의 대상은 운영 현황, 방문 기간 비교, 방문·결제 집계, 기간별 예약·방문, 미방문, 대기, 리뷰·고객·재방문 집계, 메뉴 판매량 및 미결제 주문 카드다. 그래프는 같은 조회 카드에 속하는 두 기간의 방문 인원만 비교한다. 개인별 상세 카드·승인 입력값은 수치 표의 대상에서 제외한다. 대화 산문에서 거론된 숫자를 DB 지표로 승격하지 않는다. 원문 링크는 저장된 출처에서만 선택한다.

파일 형식과 관계없이 동일 직원·매장·세션의 같은 입력은 프로세스 내 최종 64개 캐시에서 재사용한다. 퇴출이나 서버 재시작, 다중 워커에서는 새 생성이 가능하다. 개인정보를 줄인 전체 대화와 허용된 조회 근거만 모델에 전달한다. 입력 한계를 초과하거나 구조화 응답 검증이 실패하면 불완전한 보고서 대신 실패 상태를 반환한다. 보고서에는 업무 실행 도구가 없다.

## 검증

프로젝트 루트에서 아래 명령으로 한글 PDF 추출, 실제 글꼴 임베딩, Word 표 수정 및 숫자 일치, 동시 생성 검사를 실행한다.

```powershell
$env:PYTHONPATH = 'apps/api/src;tests'
apps/api/.venv/Scripts/python.exe -m unittest -v test_ai_conversation_reports
```

격리 PostgreSQL 환경에서 test_ai_sessions_db.AISessionDBTests.test_report_full_history_scope_cache_and_revocation을 추가로 실행한다. 개발 DB 또는 운영 DB를 테스트 대상으로 지정하지 않는다.

## 2026-12-11 보고서와 플로팅 대화 메뉴

M16 대화 보고서는 지표의 출처·필드·단위·집계 기준·시간대·기간 경계·비교 역할을 대조한다. 같은 조건에서는 저장 시각이 가장 최근인 결과를 사용한다. 저장 시각은 메시지가 보존된 시점이다. 동일 시각에 서로 다른 값이 있으면 각각 표에 남기고 한계를 표시한다. 기간이 없는 집계는 현재 방문 스냅샷 외에는 다른 메시지와 합치지 않는다.

JSON 1.0 원본 필드와 값 타입은 유지한다. 각 지표에 정규화한 기간 경계 `period_bounds`, 기간 구분 `period_role`, 시점별 근거 `observations`, 충돌 표시 `conflict`를 추가했다. `strategies`는 제안의 우선순위·근거·실행 방법·기대 효과·확인 지표와 근거 메시지를 담는다. `limitations`는 집계 해석의 제한이다. 외부 출처는 보존된 공개 URL을 재사용하며 게시일과 대화 저장일을 구분한다. 대화 보고서 다운로드에는 검색 도구가 없다.

갤러리의 보고서 예시는 같은 합성 데이터에서 생성한다. 데스크톱과 태블릿에서는 매장 챗봇 상단을 끌어 이동하며 열린 CRM 화면에서 마지막 위치를 유지한다. 600px 미만에서는 기존 모바일 배치를 사용한다. 삭제 확인과 파일 저장은 기존 서버 경로를 따른다.

플로팅 헤더의 고정 제목은 `EatLog 매장 AI`다. 기존 `crm_ai_conversation_records.title`에는 직원이 제목 변경을 저장한 값만 있다. 권한이 있는 본인의 매장 대화 기록을 불러올 때 이 값을 `session.custom_title`로 제공한다. 제목과 카테고리는 분석 리포트에서 관리한다. 플로팅 메뉴에는 현재 대화 삭제, 새 대화 시작, 파일로 저장을 순서대로 표시한다. 열린 메뉴는 바깥 클릭·헤더 드래그 시작·ESC로 닫히고, 다시 열 때 파일 형식 목록은 접힌다.

M16의 실제 다운로드는 사용자·매장·대화·스냅샷과 생성 버전에 따라 서버 프로세스 안에서 정제 결과를 공유한다. JSON의 `generation_revision`은 편집·정제·렌더러 버전을 나타낸다. 서버 코드 변경 후에는 API 워커를 다시 시작하거나 개발용 자동 재시작을 사용한다. 원본 메시지와 기존 파일은 보존한다. 여러 기간이 섞인 보고서는 표지에 역할별 구간 수를 표시하고 실제 날짜는 지표 표에서 확인한다.

플로팅 창의 테두리와 모서리로 크기를 조절하고 헤더의 복원 버튼으로 기본 크기와 위치로 돌아간다. 위치·크기는 현재 브라우저에 저장한다. 승인·대화 상태와 독립적이며 모바일에서는 기존 배치를 사용한다.

편집 응답에서 검증할 수 없는 수치 문장은 제외한다. 외부 모델 오류가 발생했지만 저장된 지표가 있으면, 저장 자료로 작성한 판본임을 분석 한계에 표시한다. 다운로드가 503으로 실패하면 같은 대화의 다음 파일 요청은 `use_saved_evidence=true`로 재시도하여 모델 호출 없이 보존된 지표를 사용한다. 세 형식은 동일한 캐시 결과를 공유하며 직원 권한 검사는 매번 수행한다.
