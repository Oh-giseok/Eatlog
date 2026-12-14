# 로컬 예약 검증 매장

프로젝트 루트에서 README의 방식으로 API 가상환경을 준비하고, 로컬 `.env`의
`DATABASE_URL`과 설정된 경우 `EATLOG_MEDIA_ROOT`를 현재 프로세스에 로드한다.
이 프로젝트의 Docker Compose PostgreSQL 및 저장소와 일치하는 마이그레이션 이력이 필요하다.
`--owner`에는 매장 권한을 부여할 기존 활성 로컬 계정 UUID를 지정한다.

```powershell
uv run --project apps/api python scripts/seed_reservation_stores.py --owner <account-uuid>
uv run --project apps/api python scripts/seed_reservation_stores.py --owner <account-uuid> --apply
```

기본 데이터 파일은 1차 5곳만 포함한다. 이후에는 새 고정 `key`가 포함된 별도
JSON 파일을 `--data`로 전달한다. 이미 등록된 키는 건너뛰므로 CRM에서 수정한
기존 설정은 유지된다. `demo_reservation_images`의 이미지는 실제 매장이나 음식의
기록 사진이 아닌, 각 가상 매장 콘셉트와 메뉴에 맞게 생성한 실사형 이미지다.
파일명 끝의 `0`은 매장 대표 이미지, `1`부터는 JSON의 메뉴 순서에 대응한다.
시드는 예약, 웨이팅, 쿠폰, 알림, 관심 등록이나 수신 동의를 생성하지 않는다.
운영 기록이 필요한 검증은 지정된 테스트 계정과 환경에서 기존 화면·API로 진행한다.

```powershell
uv run --project apps/api python scripts/seed_reservation_stores.py --cleanup suwon-hansik-01
uv run --project apps/api python scripts/seed_reservation_stores.py --cleanup suwon-hansik-01 --apply
```

정리는 기본적으로 미리보기다. 매장 설정이 편집됐거나 관련 데이터가 생기면 중단한다.
다른 매장이 쓰는 음식 분류는 그대로 둔다. 안전 검사를 통과하기 어려운 매장은
기존 CRM에서 진행 중인 업무를 종료하고 공개를 해제해 기록을 보존한다.
`.private/reservation-stores-*.json`은 환경별 소유권 기록이다.
`.pending`이 남아 있으면 DB 커밋 및 미디어 상태를 확인하기 전까지 재실행하지 않는다.

초기 일러스트 버전으로 이미 생성한 매장만 갱신할 때는 기존 명령에
`--refresh-photos-and-layout`을 추가한다. 소유권 기록과 현재 데이터가 일치해야
하며, 기존 활동 기록이나 수정이 발견되면 중단한다. 테이블의 기존 ID와
수용 인원은 유지한다. CRM 세션에 보관되는 도면 장식은 시드 대상에 포함되지 않는다.
