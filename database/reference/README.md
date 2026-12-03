# 논리 ERD 참조

[Notion ERD 원본](https://app.notion.com/p/42ae13efd56881c88157d4a728e86bcf)은 논리 설계 v1.0 초안입니다. 본 설계 78개 엔터티와 검토 후보 5개, FK 196개를 설명하며 물리 PostgreSQL 스키마나 MVP 범위를 확정하지 않습니다.

2026-12-02에 Notion의 `eatlog-erd-package.zip`을 다운로드하고 원본 ZIP을 보존했습니다. SHA-256: `33e013490fa23aeba201a1a5a403394f84e2fea16ad967c1812d724b3d96e1f9`. ZIP에서 `eatlog-erd.dbml`, `eatlog-schema.json`, `eatlog-erd-catalog.txt`, `eatlog-erd-overview.svg`를 추출했습니다. 패키지의 다른 PNG·SVG·DOT 파일은 ZIP 안에 보존됩니다.

JSON을 파싱해 본 설계 78개 + 검토 후보 5개, FK 196개, 유즈케이스 33개 + 후보 3개를 확인했습니다. DBML의 `Table` 정의는 83개입니다. 이 확인은 파일 구조·개수 확인이며 DBML 전용 파서 검증이나 PostgreSQL 마이그레이션 검증이 아닙니다. 원본 JSON의 `dbms`는 `undecided`이지만, 이 저장소의 구현 대상 DBMS는 사용자 지시에 따라 PostgreSQL입니다.
