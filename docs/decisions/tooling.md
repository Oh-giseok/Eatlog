# 개발 도구 선택

| 구분 | 상태 | 이유·범위 |
| --- | --- | --- |
| Python, FastAPI, PostgreSQL, React, TypeScript, MUI | 사용자 확정 | 핵심 기술 스택 |
| Vite | 초기 구성 채택 | 단일 React 앱의 개발 서버와 빌드. 앱 경계나 배포 방식은 결정하지 않음 |
| uv | 초기 구성 채택 | Python 가상환경·잠금 파일 관리. 팀원은 `uv sync`로 재현 |
| Docker Compose | 선택형 로컬 보조 | PostgreSQL만 실행. 현재 API는 DB를 쓰지 않음 |
| SQLAlchemy·Alembic | 미채택 | 물리 모델과 동기/비동기 DB 접근 방식을 정한 뒤 검토 |
| TanStack Query | 미채택 | 실제 원격 데이터 흐름과 캐싱 요구를 확인한 뒤 검토 |
| OpenAPI 기반 TS 타입 생성 | 보류 | 업무 API가 생길 때 FastAPI OpenAPI를 원본으로 생성 스크립트 선택 |

웹 `package.json`은 호환 범위를, Python `pyproject.toml`은 지원 범위를 선언합니다. 2026-12-02에 패키지를 설치해 `package-lock.json`과 `uv.lock`을 생성했습니다. 팀원은 잠금 파일을 기준으로 `npm.cmd ci`와 `uv sync --locked`를 사용할 수 있습니다. 의존성을 바꾸면 잠금 파일도 함께 갱신합니다.

공식 참고: [Vite 시작 가이드](https://vite.dev/guide/), [MUI 설치](https://mui.com/material-ui/getting-started/installation/), [FastAPI 시작](https://fastapi.tiangolo.com/tutorial/first-steps/), [uv 프로젝트](https://docs.astral.sh/uv/guides/projects/).
