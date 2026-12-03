"""Local PostgreSQL + in-process HTTP contract test, rolled back after each test.

Requires DATABASE_URL explicitly pointing at a loopback PostgreSQL development DB
with migrations 0001-0006 applied. Creates no migrations and commits no data.
Test roles and statuses below are fixtures, not approved production policy.
"""
import os
import unittest
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from fastapi import FastAPI
from fastapi.testclient import TestClient

from eatlog_api.auth import current_account
from eatlog_api.domains.booking.customer_reservations import ReservationSummary, create_reservation_history_router
from eatlog_api.domains.store_operations import create_store_operations_router


class CustomerStoreDbIntegration(unittest.TestCase):
    def setUp(self):
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            self.skipTest("DATABASE_URL is not set")
        details = conninfo_to_dict(dsn)
        if details.get("host") not in {"localhost", "127.0.0.1", "::1"} or not details.get("dbname"):
            self.skipTest("DATABASE_URL must explicitly use a loopback host and database")
        self.conn = psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.account, self.customer, self.store, self.other_store, self.policy, self.reservation = (uuid4() for _ in range(6))
        for store in (self.store, self.other_store):
            self.conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,%s,%s,%s,%s)",
                              (store, "integration-test", "test", "Asia/Seoul", "active"))
        for account in (self.account, self.customer):
            self.conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','integration-test')", (account,))
        self.conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'integration-test','active')",
                          (uuid4(), self.store, self.account))
        self.conn.execute("INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,effective_from) VALUES (%s,%s,1,true,true,'test','table',now())", (self.policy, self.store))
        self.conn.execute("INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,now(),now()+interval '1 hour','integration-test')",
                          (self.reservation, self.store, self.customer, self.policy))

        @contextmanager
        def connection():
            yield self.conn

        def get_reservation_lookup():
            def lookup(account_id):
                rows = self.conn.execute("SELECT r.id,r.store_id,s.name AS store_name,r.scheduled_start,r.scheduled_end,r.party_size,r.status FROM reservations r JOIN stores s ON s.id=r.store_id WHERE r.booked_by_account_id=%s", (account_id,)).fetchall()
                return [ReservationSummary(**row) for row in rows]
            return lookup

        def require_customer():
            return self.customer

        app = FastAPI()
        app.include_router(create_reservation_history_router(require_customer, get_reservation_lookup))
        app.include_router(create_store_operations_router(lambda role, permissions, action: role == "integration-test" and action == "reservations.read", connection))
        app.dependency_overrides[current_account] = lambda: {"id": self.account}
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_customer_and_store_share_reservation_id_and_status(self):
        customer = self.client.get("/customer/me/reservations")
        store = self.client.get(f"/stores/{self.store}/reservations/{self.reservation}")
        self.assertEqual(customer.status_code, 200)
        self.assertEqual(store.status_code, 200)
        record = next(item for item in customer.json() if item["id"] == str(self.reservation))
        self.assertEqual(record["id"], store.json()["id"])
        self.assertEqual(record["store_id"], store.json()["store_id"])
        self.assertEqual(record["status"], store.json()["status"])

    def test_cross_store_is_denied(self):
        response = self.client.get(f"/stores/{self.other_store}/reservations/{self.reservation}")
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
