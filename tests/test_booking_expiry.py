"""Automatic deadlines, manual retries, and concurrent expiry in PostgreSQL."""

import os
import secrets
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from eatlog_api import auth  # noqa: E402
from eatlog_api.domains.booking_expiry import call_due_batch, expire_due_batch  # noqa: E402
from eatlog_api.main import app  # noqa: E402


class BookingExpiryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn or not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
            raise RuntimeError("EATLOG_TEST_DATABASE_URL must name a dedicated *_test database")
        cls.schema = "booking_expiry_test_" + uuid4().hex
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
            conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(cls.schema)))
            for migration in sorted((ROOT / "database" / "migrations").glob("[0-9]*.sql")):
                conn.execute(migration.read_text(encoding="utf-8"))
        cls.dsn = psycopg.conninfo.make_conninfo(dsn, options=f"-c search_path={cls.schema},public")

    @classmethod
    def tearDownClass(cls):
        dsn = os.environ["EATLOG_TEST_DATABASE_URL"]
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(cls.schema)))

    def setUp(self):
        self.env = patch.dict(os.environ, {"DATABASE_URL": self.dsn, "EATLOG_COOKIE_SECURE": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.store, self.owner, self.customer, self.policy, self.plan, self.table_res, self.table_wait = (uuid4() for _ in range(7))
        self.now = datetime.now(UTC)
        token = secrets.token_urlsafe(32)
        customer_token = secrets.token_urlsafe(32)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Expiry test','Test','UTC','active')", (self.store,))
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Owner')", (self.owner,))
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Customer')", (self.customer,))
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
                         (uuid4(), self.store, self.owner))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                         (auth.digest(token), self.owner, self.now + timedelta(hours=1)))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                         (auth.digest(customer_token), self.customer, self.now + timedelta(hours=1)))
            conn.execute("""INSERT INTO operating_policies
                (id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,
                 no_show_grace_minutes,waitlist_call_grace_minutes,occupancy_minutes,effective_from)
                VALUES (%s,%s,1,true,true,'test','table',7,3,30,%s)""",
                         (self.policy, self.store, self.now - timedelta(days=1)))
            conn.execute("""INSERT INTO floor_plan_versions
                (id,store_id,version,status,canvas_width,canvas_height,effective_from)
                VALUES (%s,%s,1,'published',100,100,%s)""",
                         (self.plan, self.store, self.now - timedelta(days=1)))
            for table, label in ((self.table_res, "R"), (self.table_wait, "W")):
                conn.execute("""INSERT INTO seating_resources
                    (id,store_id,resource_kind,label,min_capacity,max_capacity)
                    VALUES (%s,%s,'table',%s,1,4)""", (table, self.store, label))
                conn.execute("""INSERT INTO floor_plan_placements
                    (id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
                    VALUES (%s,%s,%s,%s,0,0,10,10,0,'rectangle')""",
                             (uuid4(), self.store, self.plan, table))
        self.client = TestClient(app)
        self.client.cookies.set(auth.COOKIE, token)
        self.customer_client = TestClient(app)
        self.customer_client.cookies.set(auth.COOKIE, customer_token)
        self.addCleanup(self.client.close)
        self.addCleanup(self.customer_client.close)

    def create_due_pair(self, *, due=True):
        reservation, waitlist = uuid4(), uuid4()
        start = self.now - timedelta(minutes=8) if due else self.now + timedelta(minutes=5)
        called = self.now - timedelta(minutes=4) if due else self.now - timedelta(minutes=1)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""INSERT INTO reservations
                (id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status)
                VALUES (%s,%s,%s,2,%s,%s,'confirmed')""",
                         (reservation, self.store, self.policy, start, start + timedelta(minutes=30)))
            conn.execute("""INSERT INTO waitlist_entries
                (id,store_id,requested_by_account_id,policy_id,service_date,queue_number,party_size,status,is_active,registered_at,called_at)
                VALUES (%s,%s,%s,%s,%s,1,2,'called',true,%s,%s)""",
                         (waitlist, self.store, self.customer, self.policy, self.now.date(), called - timedelta(minutes=2), called))
            for table, reservation_id, waitlist_id in ((self.table_res, reservation, None), (self.table_wait, None, waitlist)):
                conn.execute("""INSERT INTO seat_allocations
                    (id,store_id,resource_id,floor_plan_id,reservation_id,waitlist_entry_id,starts_at,ends_at,status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                             (uuid4(), self.store, table, self.plan, reservation_id, waitlist_id,
                              start if reservation_id else called, self.now + timedelta(minutes=30),
                              "allocated" if reservation_id else "called_hold"))
        return reservation, waitlist

    def assert_expired_once(self, reservation, waitlist):
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation,)).fetchone()["status"], "grace_expired")
            self.assertEqual(conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (waitlist,)).fetchone()["status"], "call_expired")
            for kind, item in (("reservation", reservation), ("waitlist_entry", waitlist)):
                self.assertEqual(conn.execute(f"SELECT count(*) AS n FROM seat_allocations WHERE {kind}_id=%s AND is_blocking", (item,)).fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s AND event_type='reservation_grace_expired'", (reservation,)).fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s AND event_type='waitlist_call_expired'", (waitlist,)).fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM visits WHERE reservation_id=%s OR waitlist_entry_id=%s", (reservation, waitlist)).fetchone()["n"], 0)

    def test_automatic_expiry_uses_store_policy_and_is_idempotent(self):
        reservation, waitlist = self.create_due_pair()
        self.assertEqual(expire_due_batch(), {"reservation": 1, "waitlist": 1})
        self.assertEqual(expire_due_batch(), {"reservation": 0, "waitlist": 0})
        self.assert_expired_once(reservation, waitlist)

    def test_not_due_remains_unchanged(self):
        reservation, waitlist = self.create_due_pair(due=False)
        self.assertEqual(expire_due_batch(), {"reservation": 0, "waitlist": 0})
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation,)).fetchone()["status"], "confirmed")
            self.assertEqual(conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (waitlist,)).fetchone()["status"], "called")

    def test_api_lifespan_expires_without_staff_request(self):
        reservation, waitlist = self.create_due_pair()
        with patch.dict(os.environ, {"EATLOG_EXPIRY_POLL_SECONDS": "1"}), TestClient(app):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
                    statuses = (
                        conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation,)).fetchone()["status"],
                        conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (waitlist,)).fetchone()["status"],
                    )
                if statuses == ("grace_expired", "call_expired"):
                    break
                time.sleep(0.1)
            else:
                self.fail(f"background expiry did not run: {statuses}")
        self.assert_expired_once(reservation, waitlist)
        customer_status = self.customer_client.get(f"/customer/me/waitlist/{waitlist}")
        self.assertEqual(customer_status.status_code, 200, customer_status.text)
        self.assertEqual(customer_status.json()["status"], "call_expired")
        self.assertFalse(customer_status.json()["is_called"])

    def test_manual_and_automatic_expiry_race_produces_one_event(self):
        reservation, waitlist = self.create_due_pair()
        barrier = Barrier(2)

        def automatic():
            barrier.wait()
            return expire_due_batch()

        def manual():
            barrier.wait()
            return (self.client.post(f"/stores/{self.store}/reservations/{reservation}/grace-expire"),
                    self.client.post(f"/stores/{self.store}/waitlist/{waitlist}/call-expire"))

        with ThreadPoolExecutor(max_workers=2) as pool:
            auto_future = pool.submit(automatic)
            manual_future = pool.submit(manual)
            auto_future.result(timeout=20)
            responses = manual_future.result(timeout=20)
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text)
        self.assert_expired_once(reservation, waitlist)

    def test_start_reminder_and_free_table_call_are_automatic_and_once(self):
        reservation, waitlist = uuid4(), uuid4()
        start = self.now - timedelta(minutes=1)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""INSERT INTO operating_hours
                (id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                VALUES (%s,%s,%s,'open','00:00','23:59',false)""",
                         (uuid4(), self.store, self.now.weekday()))
            conn.execute("""INSERT INTO reservations
                (id,store_id,policy_id,booked_by_account_id,party_size,scheduled_start,scheduled_end,status)
                VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
                         (reservation, self.store, self.policy, self.customer, start, start + timedelta(minutes=30)))
            conn.execute("""INSERT INTO seat_allocations
                (id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
                         (uuid4(), self.store, self.table_res, self.plan, reservation,
                          start, start + timedelta(minutes=30)))
            conn.execute("""INSERT INTO waitlist_entries
                (id,store_id,requested_by_account_id,policy_id,service_date,queue_number,
                 party_size,status,is_active,registered_at)
                VALUES (%s,%s,%s,%s,%s,1,2,'waiting',true,%s)""",
                         (waitlist, self.store, self.customer, self.policy, self.now.date(),
                          self.now - timedelta(minutes=2)))
        self.assertEqual(call_due_batch(), {"reservation": 1, "waitlist": 1})
        self.assertEqual(call_due_batch(), {"reservation": 0, "waitlist": 0})
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation,)).fetchone()["status"], "called")
            self.assertEqual(conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (waitlist,)).fetchone()["status"], "called")
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (waitlist,)).fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT resource_id FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (waitlist,)).fetchone()["resource_id"], self.table_wait)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s AND event_type='reservation_start_called'", (reservation,)).fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s AND event_type='waitlist_called'", (waitlist,)).fetchone()["n"], 1)
            events = conn.execute("SELECT event_type FROM notifications WHERE account_id=%s", (self.customer,)).fetchall()
            self.assertEqual({item["event_type"] for item in events}, {"reservation_start_called", "waitlist_called"})
        crm = self.client.get(f"/stores/{self.store}/reservations")
        self.assertEqual(crm.status_code, 200, crm.text)
        self.assertEqual(next(item for item in crm.json() if item["reservation_id"] == str(reservation))["status"], "called")
        mine = self.customer_client.get(f"/customer/me/reservations/{reservation}")
        self.assertEqual(mine.status_code, 200, mine.text)
        self.assertEqual(mine.json()["status"], "called")
        cancelled = self.customer_client.post(f"/customer/me/reservations/{reservation}/cancel")
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE reservation_id=%s AND is_blocking", (reservation,)).fetchone()["n"], 0)

    def test_on_site_waiting_party_is_called_automatically_but_admitted_by_staff(self):
        reservation = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""INSERT INTO operating_hours
                (id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                VALUES (%s,%s,%s,'open','00:00','23:59',false)""",
                         (uuid4(), self.store, self.now.weekday()))
            start = self.now + timedelta(minutes=10)
            conn.execute("""INSERT INTO reservations
                (id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status)
                VALUES (%s,%s,%s,2,%s,%s,'confirmed')""",
                         (reservation, self.store, self.policy, start, start + timedelta(minutes=30)))
            conn.execute("""INSERT INTO seat_allocations
                (id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
                         (uuid4(), self.store, self.table_res, self.plan, reservation,
                          self.now - timedelta(minutes=1), start + timedelta(minutes=30)))
        created = self.client.post(f"/stores/{self.store}/waitlist", json={
            "request_key": str(uuid4()), "party_size": 2, "contact_name": "현장 대기 고객",
        })
        self.assertEqual(created.status_code, 201, created.text)
        entry_id = created.json()["id"]
        self.assertEqual(call_due_batch(), {"reservation": 0, "waitlist": 1})
        self.assertEqual(call_due_batch(), {"reservation": 0, "waitlist": 0})
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            entry = conn.execute("SELECT status,requested_by_account_id FROM waitlist_entries WHERE id=%s", (entry_id,)).fetchone()
            self.assertEqual(entry["status"], "called")
            self.assertIsNone(entry["requested_by_account_id"])
            allocated = conn.execute(
                "SELECT resource_id FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (entry_id,),
            ).fetchone()
            self.assertEqual(allocated["resource_id"], self.table_wait)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s AND event_type='waitlist_called'", (entry_id,)).fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM notifications WHERE store_id=%s AND event_type='waitlist_called'", (self.store,)).fetchone()["n"], 0)
        admitted = self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()[0], 1)

    def test_called_reservation_expires_after_store_grace(self):
        reservation, waitlist = self.create_due_pair()
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE reservations SET status='called' WHERE id=%s", (reservation,))
        self.assertEqual(expire_due_batch(), {"reservation": 1, "waitlist": 1})
        self.assert_expired_once(reservation, waitlist)

    def test_pos_visit_status_removes_expired_reservation(self):
        reservation, _ = self.create_due_pair()
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE reservations SET status='called' WHERE id=%s", (reservation,))
        live = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertEqual(live.status_code, 200, live.text)
        arrival = next(item for item in live.json() if item["reservation_id"] == str(reservation))
        self.assertEqual(arrival["status"], "called")
        self.assertTrue(arrival["can_expire"])
        expired = self.client.post(f"/stores/{self.store}/visits/arrivals/{arrival['arrival_id']}/call-expire")
        self.assertEqual(expired.status_code, 200, expired.text)
        self.assertEqual(expired.json()["status"], "grace_expired")
        live_after = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertEqual(live_after.status_code, 200, live_after.text)
        self.assertFalse(any(item["reservation_id"] == str(reservation) for item in live_after.json()))
        crm = self.client.get(f"/stores/{self.store}/reservations")
        self.assertEqual(next(item for item in crm.json() if item["reservation_id"] == str(reservation))["status"], "grace_expired")

    def test_pos_can_admit_automatically_called_reservation(self):
        reservation, _ = self.create_due_pair(due=False)
        start = self.now - timedelta(minutes=1)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE reservations SET status='called',scheduled_start=%s,scheduled_end=%s WHERE id=%s",
                         (start, start + timedelta(minutes=30), reservation))
            conn.execute("UPDATE seat_allocations SET starts_at=%s,ends_at=%s WHERE reservation_id=%s",
                         (start, start + timedelta(minutes=30), reservation))
        live = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertEqual(live.status_code, 200, live.text)
        arrival = next(item for item in live.json() if item["reservation_id"] == str(reservation))
        self.assertEqual(arrival["status"], "called")
        self.assertTrue(arrival["can_admit"])
        admitted = self.client.post(f"/stores/{self.store}/visits/arrivals/{arrival['arrival_id']}/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertEqual(admitted.json()["status"], "admitted")
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation,)).fetchone()["status"], "admitted")


if __name__ == "__main__":
    unittest.main()
