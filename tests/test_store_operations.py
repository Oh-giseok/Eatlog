"""In-process HTTP tests with fake SQL responses; no database is modified."""
import unittest
from contextlib import contextmanager
from uuid import uuid4

from fastapi import FastAPI
from fastapi import HTTPException

from eatlog_api.auth import current_account
from eatlog_api.domains.store_operations import create_store_operations_router


class Result:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return self.value


class StoreOperationsTest(unittest.TestCase):
    def setUp(self):
        self.account, self.store, self.other, self.record = (uuid4() for _ in range(4))
        self.staff = {"role_code": "test_role", "permissions": {"read": True}}
        self.record_data = {"id": self.record, "store_id": self.store, "status": "example"}
        self.calls = []
        outer = self

        class FakeConnection:
            def execute(self, query, params):
                outer.calls.append((query, params))
                if "FROM store_staff" in query:
                    return Result(outer.staff if params == (outer.account, outer.store) else None)
                return Result(outer.record_data if params == (outer.store, outer.record) else None)

        @contextmanager
        def fake_connection():
            yield FakeConnection()

        self.app = FastAPI()
        self.router = create_store_operations_router(
            lambda role, permissions, action: role == "test_role" and permissions.get("read") is True,
            fake_connection,
        )
        self.app.include_router(self.router)
        self.app.dependency_overrides[current_account] = lambda: {"id": self.account}
    def invoke(self, kind, store, record):
        path = {"reservations": "/stores/{store_id}/reservations/{reservation_id}",
                "waitlist": "/stores/{store_id}/waitlist/{entry_id}",
                "visits": "/stores/{store_id}/visits/{visit_id}"}[kind]
        route = next(r for r in self.router.routes if getattr(r, "path", None) == path)
        return route.endpoint(store, record, {"id": self.account})

    def test_authorized_shared_id(self):
        for kind in ("reservations", "waitlist", "visits"):
            response = self.invoke(kind, self.store, self.record)
            self.assertEqual(response["id"], self.record)

    def test_other_store_denied_before_data_query(self):
        with self.assertRaises(HTTPException) as error:
            self.invoke("reservations", self.other, self.record)
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(len(self.calls), 1)

    def test_permission_denied_before_data_query(self):
        self.staff["permissions"] = {}
        with self.assertRaises(HTTPException) as error:
            self.invoke("visits", self.store, self.record)
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(len(self.calls), 1)

    def test_foreign_or_missing_record_not_found(self):
        with self.assertRaises(HTTPException) as error:
            self.invoke("reservations", self.store, uuid4())
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(self.calls[-1][1][0], self.store)

    def test_no_policy_rejected(self):
        with self.assertRaises(ValueError):
            create_store_operations_router(None)


if __name__ == "__main__":
    unittest.main()
