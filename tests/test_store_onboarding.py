"""A02/M01 registration flow against a dedicated *_test PostgreSQL database."""

import hashlib
import os
import secrets
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))


class StoreOnboardingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn or not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
            raise RuntimeError("EATLOG_TEST_DATABASE_URL must name a dedicated *_test database")
        os.environ.update({
            "DATABASE_URL": dsn, "EATLOG_AUTH_DEV_MODE": "1", "EATLOG_COOKIE_SECURE": "0",
            "EATLOG_PERSON_KEY_SECRET": "test-only-secret-value-never-use-in-production",
        })
        from eatlog_api.main import app
        cls.app, cls.dsn = app, dsn

    def social_account(self):
        client = TestClient(self.app)
        proof = secrets.token_urlsafe(32)
        pending = secrets.token_urlsafe(32)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO auth_mock_people(id,label,proof_hash,status) VALUES (%s,%s,%s,'active')",
                (uuid4(), "onboarding-" + uuid4().hex, hashlib.sha256(proof.encode()).hexdigest()),
            )
            conn.execute(
                """INSERT INTO auth_pending_social(token_hash,provider,provider_subject,expires_at)
                   VALUES (%s,'kakao',%s,%s)""",
                (hashlib.sha256(pending.encode()).hexdigest(), "onboarding-" + uuid4().hex,
                 datetime.now(timezone.utc) + timedelta(minutes=10)),
            )
        client.cookies.set("eatlog_pending_social", pending, path="/auth")
        ticket = client.post("/auth/identity/mock", json={"proof_code": proof}).json()["verification_ticket"]
        response = client.post("/auth/social/complete", json={
            "display_name": "가상 매장 소유자", "preferred_mode": "customer", "verification_ticket": ticket,
        })
        self.assertEqual(response.status_code, 201, response.text)
        return client, response.json()["account_id"]

    def test_registration_to_crm_access_and_private_customer_boundary(self):
        owner, account_id = self.social_account()
        self.assertEqual(owner.get("/auth/me").json()["available_stores"], [])
        self.assertEqual(owner.get("/auth/me").json()["account"]["preferred_mode"], "customer")
        self.assertEqual(owner.post("/stores", json={"name": "무인증", "address": "테스트"}).status_code, 422)
        self.assertEqual(TestClient(self.app).post("/stores", json={"name": "비로그인", "address": "테스트"}, headers={"Idempotency-Key": uuid4().hex}).status_code, 401)
        key = uuid4().hex
        body = {"name": "가상 등록 매장 " + uuid4().hex[:8], "address": "서울시 테스트로 1"}
        created = owner.post("/stores", json=body, headers={"Idempotency-Key": key})
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        self.assertEqual(created.json()["role_code"], "owner")
        repeated = owner.post("/stores", json=body, headers={"Idempotency-Key": key})
        self.assertEqual(repeated.status_code, 201, repeated.text)
        self.assertEqual(repeated.json(), created.json())
        conflict = owner.post("/stores", json={**body, "name": "다른 매장"}, headers={"Idempotency-Key": key})
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["error"]["code"], "IDEMPOTENCY_CONFLICT")
        with psycopg.connect(self.dsn) as conn:
            store = conn.execute("SELECT is_published FROM stores WHERE id=%s", (store_id,)).fetchone()
            self.assertEqual(store, (False,))
            self.assertEqual(conn.execute("SELECT count(*) FROM store_staff WHERE store_id=%s AND account_id=%s AND role_code='owner'", (store_id, account_id)).fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM store_registration_requests WHERE store_id=%s", (store_id,)).fetchone()[0], 1)
        own_stores = owner.get("/auth/me").json()["available_stores"]
        self.assertEqual([row["store_id"] for row in own_stores], [store_id])
        self.assertEqual(owner.get("/auth/me").json()["account"]["preferred_mode"], "customer")
        self.assertEqual(owner.get(f"/auth/stores/{store_id}/access").status_code, 200)
        self.assertEqual(owner.get(f"/customer/stores?q={body['name']}").json(), [])
        self.assertEqual(owner.get(f"/customer/stores/{store_id}").status_code, 404)
        other, _ = self.social_account()
        self.assertEqual(other.get(f"/auth/stores/{store_id}/access").status_code, 403)
        self.assertEqual(other.post("/stores", json=body, headers={"Idempotency-Key": key}).status_code, 201)
        self.assertEqual(owner.post("/auth/logout").status_code, 204)
        self.assertEqual(owner.get(f"/auth/stores/{store_id}/access").status_code, 401)

    def test_concurrent_retry_creates_one_store(self):
        owner, account_id = self.social_account()
        key = uuid4().hex
        body = {"name": "동시 등록 " + uuid4().hex[:8], "address": "서울시 테스트로 2"}
        cookie = owner.cookies.get("eatlog_session")
        self.assertIsNotNone(cookie)

        def send():
            client = TestClient(self.app)
            client.cookies.set("eatlog_session", cookie)
            return client.post("/stores", json=body, headers={"Idempotency-Key": key})

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: send(), range(2)))
        self.assertEqual([result.status_code for result in responses], [201, 201])
        self.assertEqual(responses[0].json(), responses[1].json())
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM store_registration_requests WHERE account_id=%s AND request_key=%s",
                (account_id, key),
            ).fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
