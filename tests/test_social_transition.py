"""A01 social signup and legacy account linking against a dedicated test DB.

The provider code exchange is mocked; OAuth state, cookies, transactions, and
account ownership use the real API and PostgreSQL schema.
"""

import hashlib
import os
import secrets
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))


class SocialTransitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn or not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
            raise RuntimeError("EATLOG_TEST_DATABASE_URL must point to a dedicated *_test database")
        os.environ.update({
            "DATABASE_URL": dsn,
            "EATLOG_AUTH_DEV_MODE": "1",
            "EATLOG_LEGACY_AUTH_ENABLED": "0",
            "EATLOG_COOKIE_SECURE": "0",
            "EATLOG_PERSON_KEY_SECRET": "test-only-secret-value-never-use-in-production",
        })
        from eatlog_api.main import app
        cls.app = app
        cls.dsn = dsn

    def setUp(self):
        self.client = TestClient(self.app)
        self.code = secrets.token_urlsafe(32)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO auth_mock_people(id,label,proof_hash,status) VALUES (%s,%s,%s,'active')",
                (uuid4(), "social-transition-" + uuid4().hex, hashlib.sha256(self.code.encode()).hexdigest()),
            )

    def ticket(self):
        response = self.client.post("/auth/identity/mock", json={"proof_code": self.code})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["verification_ticket"]

    def callback(self, provider, purpose, subject):
        endpoint = f"/auth/{provider}/{'link' if purpose == 'link' else 'start'}"
        with patch("eatlog_api.social.credentials", return_value=("test-client", "test-secret", f"http://localhost:8000/auth/{provider}/callback")), \
             patch("eatlog_api.social.provider_subject", return_value=subject):
            start = self.client.get(endpoint, follow_redirects=False)
            self.assertEqual(start.status_code, 307, start.text)
            state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
            result = self.client.get(f"/auth/{provider}/callback?code=test-code&state={state}", follow_redirects=False)
        self.assertEqual(result.status_code, 307, result.text)
        return result

    def test_first_social_signup_and_returning_login(self):
        subject = "synthetic-google-" + uuid4().hex
        first = self.callback("google", "login", subject)
        self.assertIn("status=signup_required", first.headers["location"])
        self.assertTrue(any(
            cookie.startswith("eatlog_pending_social=") and "path=/;" in cookie.lower()
            for cookie in first.headers.get_list("set-cookie")
        ), "pending cookie must be sent to the web /api/auth proxy path")
        created = self.client.post("/auth/social/complete", json={
            "display_name": "가상 소셜 가입자", "preferred_mode": "customer",
        })
        self.assertEqual(created.status_code, 201, created.text)
        account_id = created.json()["account_id"]
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM account_person_keys WHERE account_id=%s", (account_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM identity_verifications WHERE account_id=%s", (account_id,)).fetchone()[0], 0)
        self.assertEqual(self.client.get("/auth/me").json()["account"]["id"], account_id)
        self.assertEqual(self.client.post("/auth/logout").status_code, 204)
        returned = self.callback("google", "login", subject)
        self.assertIn("status=authenticated", returned.headers["location"])
        self.assertEqual(self.client.get("/auth/me").json()["account"]["id"], account_id)

    def test_existing_local_account_links_social_without_losing_store(self):
        email = "legacy-" + uuid4().hex + "@eatlog.test"
        with patch.dict(os.environ, {"EATLOG_LEGACY_AUTH_ENABLED": "1"}):
            created = self.client.post("/auth/local/signup", json={
                "email": email, "password": "test-only-legacy-password", "display_name": "가상 매장 계정",
                "preferred_mode": "store", "verification_ticket": self.ticket(),
            })
        self.assertEqual(created.status_code, 201, created.text)
        account_id = created.json()["account_id"]
        store_id = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'가상 이전 매장','synthetic','Asia/Seoul','active')",
                (store_id,),
            )
            conn.execute(
                "INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
                (uuid4(), store_id, account_id),
            )
        subject = "synthetic-kakao-" + uuid4().hex
        linked = self.callback("kakao", "link", subject)
        self.assertIn("status=linked", linked.headers["location"])
        self.assertEqual(self.client.post("/auth/logout").status_code, 204)
        returned = self.callback("kakao", "login", subject)
        self.assertIn("status=authenticated", returned.headers["location"])
        me = self.client.get("/auth/me").json()
        self.assertEqual(me["account"]["id"], account_id)
        self.assertEqual(me["available_stores"][0]["store_id"], str(store_id))
        self.assertEqual(self.client.get(f"/auth/stores/{store_id}/access").status_code, 200)


if __name__ == "__main__":
    unittest.main()
