import os
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from eatlog_api.auth import current_account
from eatlog_api.main import app
from eatlog_api import auth
from eatlog_api.domains import store_visit_writes


class StoreOperationsRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.account, self.store, self.record = uuid4(), uuid4(), uuid4()
        self.staff = {"role_code": "owner", "permissions": {}}
        self.calls = []
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def tearDown(self):
        app.dependency_overrides.clear()

    def request(self, kind="reservations", *, store=None, record=None):
        return self.client.get(f"/stores/{store or self.store}/{kind}/{record or self.record}")

    def mock_database(self):
        outer = self

        class Cursor:
            def __init__(self, row): self.row = row
            def fetchone(self): return self.row

        class Connection:
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def execute(self, query, params):
                outer.calls.append((query, params))
                if "FROM store_staff" in query:
                    row = outer.staff if params == (outer.account, outer.store) else None
                else:
                    row = {"id": outer.record, "store_id": outer.store} if params == (outer.store, outer.record) else None
                return Cursor(row)

        return patch.object(auth.psycopg, "connect", return_value=Connection())

    def test_registered_paths_and_other_routes_remain(self):
        schema = app.openapi()["paths"]
        for path in ("/stores/{store_id}/reservations/{reservation_id}",
                     "/stores/{store_id}/waitlist/{entry_id}",
                     "/stores/{store_id}/visits/{visit_id}"):
            self.assertIn("get", schema[path])
        self.assertIn("get", schema["/stores/{store_id}/crm/visits/{visit_id}"])
        self.assertIn("post", schema["/ai/chat"])
        self.assertIn("get", schema["/customer/stores/{store_id}"])
        pairs = [(method, route.path) for included in app.routes
                 for route in getattr(getattr(included, "original_router", None), "routes", [included])
                 for method in getattr(route, "methods", ())]
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_anonymous_denied(self):
        for kind in ("reservations", "waitlist", "visits"):
            self.assertEqual(self.request(kind).status_code, 401)

    def test_owner_and_explicit_staff_permissions(self):
        app.dependency_overrides[current_account] = lambda: {"id": self.account}
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://example/unused"}), self.mock_database():
            for kind in ("reservations", "waitlist"):
                with self.subTest(kind=kind):
                    self.assertEqual(self.request(kind).status_code, 200)
            self.staff = {"role_code": "hall", "permissions": {"reservations.manage": True, "visits.read": True}}
            for kind in ("reservations", "waitlist"):
                with self.subTest(kind=kind):
                    self.assertEqual(self.request(kind).status_code, 200)

    def test_scope_role_permission_and_missing_record(self):
        app.dependency_overrides[current_account] = lambda: {"id": self.account}
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://example/unused"}), self.mock_database():
            self.assertEqual(self.request(store=uuid4()).status_code, 403)
            self.assertEqual(len(self.calls), 1)
            self.staff = None
            self.assertEqual(self.request().status_code, 403)
            self.staff = {"role_code": "unknown", "permissions": {"reservations.manage": True, "visits.read": True}}
            self.assertEqual(self.request().status_code, 403)
            for role in ("manager", "kitchen", "finance"):
                self.staff = {"role_code": role, "permissions": {"reservations.manage": True}}
                self.assertEqual(self.request("reservations").status_code, 200)
            self.staff = {"role_code": "hall", "permissions": {"reservations.manage": True}}
            self.assertEqual(self.request("reservations").status_code, 200)
            self.staff = {"role_code": "hall", "permissions": {"visits.read": True}}
            self.assertEqual(self.request("waitlist").status_code, 403)
            self.staff = {"role_code": "owner", "permissions": {}}
            self.assertEqual(self.request(record=uuid4()).status_code, 404)

    def test_existing_visit_route_keeps_visits_read_guard(self):
        app.dependency_overrides[current_account] = lambda: {"id": self.account}
        checked = []

        class Connection:
            def execute(self, *_): return self
            def fetchall(self): return []

        @contextmanager
        def operation(store, account, permission):
            checked.append((store, account, permission))
            yield Connection(), datetime.now(timezone.utc)

        with patch.object(store_visit_writes, "operation", operation), \
                patch.object(store_visit_writes, "visit_for_store", return_value={"id": self.record}), \
                patch.object(store_visit_writes, "visit_state", return_value={"visit_id": self.record}):
            response = self.request("visits")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(checked, [(self.store, self.account, "visits.read")])


if __name__ == "__main__":
    unittest.main()
