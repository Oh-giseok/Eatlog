"""Fast checks that do not require a running PostgreSQL service."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))

from fastapi.testclient import TestClient

from eatlog_api.main import app


class AuthContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_unconfigured_identity_proof_is_not_accepted(self):
        with patch.dict(os.environ, {"EATLOG_AUTH_DEV_MODE": "0"}):
            result = self.client.post("/auth/identity/mock", json={"proof_code": "fake-person-code-long-enough"})
        self.assertEqual(result.status_code, 404)
        self.assertEqual(result.json()["error"]["code"], "NOT_FOUND")

    def test_auth_required_for_current_account_and_linking(self):
        self.assertEqual(self.client.get("/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/auth/local/link", json={"email": "x@example.com", "password": "password123"}).status_code, 401)

    def test_provider_without_credentials_does_not_redirect(self):
        with patch.dict(os.environ, {"EATLOG_GOOGLE_CLIENT_ID": "", "EATLOG_GOOGLE_CLIENT_SECRET": ""}):
            result = self.client.get("/auth/google/start")
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()["error"]["code"], "PROVIDER_NOT_CONFIGURED")

    def test_local_credentials_are_unavailable_without_migration_flag(self):
        with patch.dict(os.environ, {"EATLOG_AUTH_DEV_MODE": "1", "EATLOG_LEGACY_AUTH_ENABLED": "0"}):
            result = self.client.post("/auth/local/login", json={"email": "x@example.com", "password": "password123"})
            self.assertEqual(result.status_code, 404)
            self.assertEqual(result.json()["error"]["code"], "NOT_FOUND")

    def test_cross_site_cookie_write_rejected(self):
        result = self.client.post("/auth/logout", headers={"Origin": "https://untrusted.example"})
        self.assertEqual(result.status_code, 403)
        self.assertEqual(result.json()["error"]["code"], "CSRF_REJECTED")


if __name__ == "__main__":
    unittest.main()
