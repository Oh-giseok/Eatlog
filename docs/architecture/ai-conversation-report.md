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
