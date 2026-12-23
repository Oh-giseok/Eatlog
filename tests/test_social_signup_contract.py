"""A01 social signup checks that do not touch a live database."""

import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))

from eatlog_api.social import SocialSignup, social_complete


class FakeConnection:
    def __init__(self):
        self.queries = []

    def execute(self, query, params):
        self.queries.append((query, params))
        return self

    def fetchone(self):
        return {"provider": "kakao", "provider_subject": "verified-provider-id"}


class SocialSignupContractTests(unittest.TestCase):
    def test_oauth_pending_signup_needs_no_mock_ticket(self):
        conn = FakeConnection()

        @contextmanager
        def connection():
            yield conn

        response = Response()
        with patch("eatlog_api.social.connection", connection), patch("eatlog_api.social.set_session") as session:
            result = social_complete(SocialSignup(display_name="  고객  ", preferred_mode="customer"), response, pending="pending-token")

        sql = "\n".join(query for query, _ in conn.queries)
        self.assertIn("INSERT INTO accounts", sql)
        self.assertIn("INSERT INTO account_profiles", sql)
        self.assertIn("INSERT INTO auth_identities", sql)
        self.assertIn("UPDATE auth_pending_social", sql)
        self.assertNotIn("account_person_keys", sql)
        self.assertNotIn("identity_verifications", sql)
        self.assertEqual(conn.queries[1][1][-1], "고객")
        self.assertEqual(conn.queries[3][1][-2:], ("kakao", "verified-provider-id"))
        session.assert_called_once()
        self.assertEqual(result["account_id"], session.call_args.args[2])

    def test_missing_pending_cookie_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            social_complete(SocialSignup(display_name="고객", preferred_mode="customer"), Response(), pending=None)
        self.assertEqual(error.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
