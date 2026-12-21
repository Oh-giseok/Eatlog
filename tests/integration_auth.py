"""PostgreSQL-backed A01/A02 checks in an explicitly named test database."""

import os
import sys
import unittest
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timedelta, timezone
import secrets
import hashlib
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))


class AuthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn or not dsn.rsplit("/", 1)[-1].endswith("_test"):
            raise RuntimeError("EATLOG_TEST_DATABASE_URL must point to a dedicated *_test database")
        os.environ["DATABASE_URL"] = dsn
        os.environ["EATLOG_AUTH_DEV_MODE"] = "1"
        os.environ["EATLOG_LEGACY_AUTH_ENABLED"] = "1"
        os.environ["EATLOG_COOKIE_SECURE"] = "0"
        os.environ["EATLOG_PERSON_KEY_SECRET"] = "test-only-secret-value-never-use-in-production"
        from eatlog_api.main import app
        cls.client = TestClient(app)
        cls.dsn = dsn
        cls.codes = {}

    def ticket(self, alias):
        if alias not in self.codes:
            code = secrets.token_urlsafe(32)
            with psycopg.connect(self.dsn) as conn:
                conn.execute("INSERT INTO auth_mock_people(id,label,proof_hash,status) VALUES (%s,%s,%s,'active')",
                             (uuid4(), alias, hashlib.sha256(code.encode()).hexdigest()))
            self.codes[alias] = code
        result = self.client.post("/auth/identity/mock", json={"proof_code": self.codes[alias]})
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()["verification_ticket"]

    def test_withdrawal_grace_cancel_and_expiry(self):
        from eatlog_api import auth
        client = TestClient(self.client.app)
        path = "/auth/withdrawal"
        self.assertEqual(client.put(path).status_code, 401)
        key = uuid4().hex
        credentials = dict(email=f"{key}@example.test", password="test-withdrawal-password")
        signup = client.post("/auth/local/signup", json=dict(
            **credentials, display_name="가상 회원", preferred_mode="store",
            verification_ticket=self.ticket(key)))
        self.assertEqual(signup.status_code, 201, signup.text)
        account = signup.json()["account_id"]
        self.assertIsNone(client.get(path).json()["withdrawal_due_at"])
        due = client.put(path).json()["withdrawal_due_at"]
        self.assertTrue(due)
        self.assertEqual(client.put(path).json()["withdrawal_due_at"], due)
        self.assertEqual(client.delete(path, headers={"Origin":"https://example.invalid"}).status_code, 403)
        self.assertEqual(client.get(path).json()["withdrawal_due_at"], due)
        self.assertEqual(client.get("/auth/me").status_code, 200)
        self.assertIsNone(client.delete(path).json()["withdrawal_due_at"])
        self.assertIsNone(client.get(path).json()["withdrawal_due_at"])
        self.assertEqual(client.put(path).status_code, 200)
        with psycopg.connect(self.dsn) as conn:
            self.assertTrue(conn.execute(
                """SELECT abs(extract(epoch FROM ((withdrawal_due_at AT TIME ZONE 'Asia/Seoul') -
                    ((now() AT TIME ZONE 'Asia/Seoul') + interval '1 month')))) < 60
                    FROM accounts WHERE id=%s""", (account,)).fetchone()[0])
            conn.execute("UPDATE accounts SET withdrawal_due_at=now() WHERE id=%s", (account,))
        self.assertEqual(client.get("/auth/me").status_code, 401)
        self.assertEqual(client.delete(path).status_code, 401)
        self.assertEqual(client.post("/auth/local/login", json=credentials).status_code, 403)
        auth.finalize_withdrawals()
        auth.finalize_withdrawals()
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT status FROM accounts WHERE id=%s", (account,)).fetchone()[0], "disabled")
            self.assertFalse(conn.execute("SELECT 1 FROM auth_sessions WHERE account_id=%s AND revoked_at IS NULL", (account,)).fetchone())

    def test_unseeded_person_cannot_issue_ticket(self):
        result = self.client.post("/auth/identity/mock", json={"proof_code": secrets.token_urlsafe(32)})
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.json()["error"]["code"], "INVALID_MOCK_PROOF")
        old_shape = self.client.post("/auth/identity/mock", json={"person_alias": "someone"})
        self.assertEqual(old_shape.status_code, 422)

    def test_mock_person_remains_unique_after_local_secret_change(self):
        suffix = uuid4().hex
        alias = f"fictional-stable-{suffix}"
        first = self.client.post("/auth/local/signup", json={
            "email": f"stable-{suffix}@example.test", "password": "stable-test-password-123",
            "display_name": "가상 고정 인물", "preferred_mode": "customer", "verification_ticket": self.ticket(alias),
        })
        self.assertEqual(first.status_code, 201, first.text)
        with patch.dict(os.environ, {"EATLOG_PERSON_KEY_SECRET": "another-long-local-secret-value-for-test"}):
            duplicate = self.client.post("/auth/local/signup", json={
                "email": f"changed-secret-{suffix}@example.test", "password": "stable-test-password-456",
                "display_name": "가상 고정 인물", "preferred_mode": "customer", "verification_ticket": self.ticket(alias),
            })
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        self.assertEqual(duplicate.json()["error"]["code"], "PERSON_ALREADY_REGISTERED")

    def test_account_uniqueness_session_and_store_access(self):
        suffix = uuid4().hex
        alias = f"fictional-{suffix}"
        email = f"fictional-{suffix}@example.test"
        first = self.client.post("/auth/local/signup", json={
            "email": email, "password": "long-test-password-123", "display_name": "가상 회원",
            "preferred_mode": "store", "verification_ticket": self.ticket(alias),
        })
        self.assertEqual(first.status_code, 201, first.text)
        account_id = first.json()["account_id"]
        self.assertEqual(self.client.get("/auth/me").json()["account"]["id"], account_id)
        self.assertEqual(self.client.get("/auth/me").json()["available_stores"], [])

        duplicate = self.client.post("/auth/local/signup", json={
            "email": f"other-{suffix}@example.test", "password": "another-test-password-123",
            "display_name": "가상 회원 2", "preferred_mode": "customer", "verification_ticket": self.ticket(alias),
        })
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        self.assertEqual(duplicate.json()["error"]["code"], "PERSON_ALREADY_REGISTERED")

        allowed_store, denied_store = uuid4(), uuid4()
        with psycopg.connect(self.dsn) as conn:
            for store_id in (allowed_store, denied_store):
                conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,%s,'synthetic','Asia/Seoul','active')", (store_id, f"가상 매장 {store_id.hex[:5]}"))
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')", (uuid4(), allowed_store, account_id))
            self.assertEqual(conn.execute("SELECT count(*) FROM accounts WHERE id=%s", (account_id,)).fetchone()[0], 1)
        self.assertEqual(len(self.client.get("/auth/me").json()["available_stores"]), 1)
        self.assertEqual(self.client.get(f"/auth/stores/{allowed_store}/access").status_code, 200)
        self.assertEqual(self.client.get(f"/auth/stores/{denied_store}/access").status_code, 403)

        self.assertEqual(self.client.post("/auth/logout").status_code, 204)
        self.assertEqual(self.client.get("/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/auth/local/login", json={"email": email, "password": "wrong-password"}).status_code, 401)
        self.assertEqual(self.client.post("/auth/local/login", json={"email": email, "password": "long-test-password-123"}).status_code, 200)
        self.assertEqual(self.client.get("/auth/me").json()["account"]["id"], account_id)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET status='inactive', ended_at=now() WHERE account_id=%s AND store_id=%s", (account_id, allowed_store))
        self.assertEqual(self.client.get("/auth/me").json()["available_stores"], [])
        self.assertEqual(self.client.get(f"/auth/stores/{allowed_store}/access").status_code, 403)

    def test_social_first_signup_uses_same_verified_person_key(self):
        suffix = uuid4().hex
        alias = f"fictional-social-{suffix}"

        def pending(provider):
            token = secrets.token_urlsafe(32)
            with psycopg.connect(self.dsn) as conn:
                conn.execute("INSERT INTO auth_pending_social(token_hash,provider,provider_subject,expires_at) VALUES (%s,%s,%s,%s)",
                             (hashlib.sha256(token.encode()).hexdigest(), provider, f"synthetic-{provider}-{suffix}", datetime.now(timezone.utc) + timedelta(minutes=10)))
            self.client.cookies.set("eatlog_pending_social", token, path="/")

        pending("naver")
        first = self.client.post("/auth/social/complete", json={
            "display_name": "가상 소셜 회원", "preferred_mode": "customer", "verification_ticket": self.ticket(alias),
        })
        self.assertEqual(first.status_code, 201, first.text)
        account_id = first.json()["account_id"]
        pending("google")
        duplicate = self.client.post("/auth/social/complete", json={
            "display_name": "가상 중복 회원", "preferred_mode": "customer", "verification_ticket": self.ticket(alias),
        })
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        self.assertEqual(duplicate.json()["error"]["code"], "PERSON_ALREADY_REGISTERED")
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM auth_identities WHERE account_id=%s", (account_id,)).fetchone()[0], 1)

        # The provider network exchange is mocked; state, current-session binding,
        # and explicit account linking still run through the real database.
        state = secrets.token_urlsafe(32)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO auth_oauth_flows(state_hash,provider,purpose,account_id,expires_at) VALUES (%s,'google','link',%s,%s)",
                         (hashlib.sha256(state.encode()).hexdigest(), account_id, datetime.now(timezone.utc) + timedelta(minutes=10)))
        self.client.cookies.set("eatlog_oauth_state", state, path="/auth")
        with patch("eatlog_api.social.credentials", return_value=("test-client", "test-secret", "http://localhost:8000/auth/google/callback")), \
             patch("eatlog_api.social.provider_subject", return_value=f"synthetic-google-{suffix}"):
            linked = self.client.get(f"/auth/google/callback?code=test-code&state={state}", follow_redirects=False)
        self.assertEqual(linked.status_code, 307, linked.text)
        self.assertIn("status=linked", linked.headers["location"])
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM auth_identities WHERE account_id=%s", (account_id,)).fetchone()[0], 2)

    def test_all_social_callbacks_restore_session_and_store_access(self):
        for provider in ("google", "naver", "kakao"):
            with self.subTest(provider=provider):
                suffix = uuid4().hex
                subject = f"synthetic-{provider}-{suffix}"
                pending = secrets.token_urlsafe(32)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute(
                        "INSERT INTO auth_pending_social(token_hash,provider,provider_subject,expires_at) "
                        "VALUES (%s,%s,%s,%s)",
                        (hashlib.sha256(pending.encode()).hexdigest(), provider, subject,
                         datetime.now(timezone.utc) + timedelta(minutes=10)),
                    )
                self.client.cookies.set("eatlog_pending_social", pending, path="/")
                created = self.client.post("/auth/social/complete", json={
                    "display_name": f"가상 {provider} 회원", "preferred_mode": "customer",
                    "verification_ticket": self.ticket(f"social-session-{suffix}"),
                })
                self.assertEqual(created.status_code, 201, created.text)
                account_id = created.json()["account_id"]
                store_id = uuid4()
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("INSERT INTO stores(id,name,address,timezone,status) "
                                 "VALUES (%s,%s,'synthetic','Asia/Seoul','active')",
                                 (store_id, f"가상 매장 {suffix[:6]}"))
                    conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) "
                                 "VALUES (%s,%s,%s,'owner','active')",
                                 (uuid4(), store_id, account_id))
                self.assertEqual(self.client.post("/auth/logout").status_code, 204)
                state = secrets.token_urlsafe(32)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("INSERT INTO auth_oauth_flows(state_hash,provider,purpose,expires_at) "
                                 "VALUES (%s,%s,'login',%s)",
                                 (hashlib.sha256(state.encode()).hexdigest(), provider,
                                  datetime.now(timezone.utc) + timedelta(minutes=10)))
                self.client.cookies.set("eatlog_oauth_state", state, path="/auth")
                with patch("eatlog_api.social.credentials", return_value=(
                    "test-client", "test-secret", f"http://localhost:8000/auth/{provider}/callback",
                )), patch("eatlog_api.social.provider_subject", return_value=subject):
                    callback = self.client.get(
                        f"/auth/{provider}/callback?code=test-code&state={state}",
                        follow_redirects=False,
                    )
                self.assertEqual(callback.status_code, 307, callback.text)
                self.assertIn("status=authenticated", callback.headers["location"])
                current = self.client.get("/auth/me")
                self.assertEqual(current.status_code, 200, current.text)
                self.assertEqual(current.json()["account"]["id"], account_id)
                self.assertEqual(current.json()["available_stores"][0]["store_id"], str(store_id))
                self.assertEqual(self.client.get(f"/auth/stores/{store_id}/access").status_code, 200)
                self.assertEqual(self.client.post("/auth/logout").status_code, 204)

    def test_concurrent_signup_creates_one_account(self):
        suffix = uuid4().hex
        alias = f"fictional-race-{suffix}"
        tickets = [self.ticket(alias), self.ticket(alias)]

        def signup(index):
            with TestClient(self.client.app) as client:
                return client.post("/auth/local/signup", json={
                    "email": f"race-{index}-{suffix}@example.test", "password": "race-test-password-123",
                    "display_name": "가상 동시 가입", "preferred_mode": "customer", "verification_ticket": tickets[index],
                })

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(signup, range(2)))
        self.assertEqual(sorted(result.status_code for result in results), [201, 409])
        self.assertEqual([result.json()["error"]["code"] for result in results if result.status_code == 409], ["PERSON_ALREADY_REGISTERED"])


if __name__ == "__main__":
    unittest.main()
