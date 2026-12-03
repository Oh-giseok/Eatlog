# 검증

A01~A02의 인증·권한 계약을 `test_auth_contract.py`와 `integration_auth.py`로 검증합니다. 저장소 루트에서 `uv run --project apps/api python -m unittest discover -s tests -p test_auth_contract.py -v`를 실행합니다. 실제 DB 검증은 별도의 `*_test` PostgreSQL 데이터베이스에 마이그레이션을 적용하고 `EATLOG_TEST_DATABASE_URL`을 지정한 뒤 `uv run --project apps/api python tests/integration_auth.py -v`를 실행합니다. 통합 테스트는 가상 계정·매장 행을 해당 테스트 DB에 남깁니다. 자세한 결과는 [인증 구현 현황](../docs/architecture/auth-implementation.md)을 참조합니다.
