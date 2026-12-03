"""M04 store reservation arrival writes against a rolled-back local PostgreSQL fixture."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

from eatlog_api import auth
from eatlog_api.main import app


class StoreReservationWriteTests(unittest.TestCase):
    def setUp(self):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn:
            self.skipTest("EATLOG_TEST_DATABASE_URL is not set")
        self.conn = psycopg.connect(dsn, row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.enterContext(patch.object(auth, "connection", side_effect=lambda: nullcontext(self.conn)))
        self.client = self.enterContext(TestClient(app))
        self.store, self.other_store, self.owner, self.customer, self.policy, self.plan, self.table = (
            uuid4() for _ in range(7)
        )
        self.now = datetime.now(UTC)
        for store_id in (self.store, self.other_store):
            self.conn.execute(
                "INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Test','Test','UTC','active')",
                (store_id,),
            )
        for account_id in (self.owner, self.customer):
            self.conn.execute(
                "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Test')",
                (account_id,),
            )
        self.conn.execute(
            "INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
            (uuid4(), self.store, self.owner),
        )
        self.conn.execute(
            """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                   confirmation_mode,booking_unit,no_show_grace_minutes,occupancy_minutes,effective_from)
               VALUES (%s,%s,1,true,true,'test','table',10,30,%s)""",
            (self.policy, self.store, self.now - timedelta(days=1)),
        )
        self.conn.execute(
            """INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height,effective_from)
               VALUES (%s,%s,1,'published',100,100,%s)""",
            (self.plan, self.store, self.now - timedelta(days=1)),
        )
        self.conn.execute(
            "INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity) VALUES (%s,%s,'table','T1',1,4)",
            (self.table, self.store),
        )
        self.conn.execute(
            """INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
               VALUES (%s,%s,%s,%s,0,0,10,10,0,'rectangle')""",
            (uuid4(), self.store, self.plan, self.table),
        )
        opened = self.now - timedelta(hours=1)
        closes = self.now + timedelta(hours=2)
        self.conn.execute(
            """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
               VALUES (%s,%s,%s,'open',%s,%s,%s)""",
            (uuid4(), self.store, opened.weekday(), opened.time().replace(tzinfo=None),
             closes.time().replace(tzinfo=None), opened.date() != closes.date()),
        )
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(token), self.owner, self.now + timedelta(hours=1)),
        )
        self.client.cookies.set(auth.COOKIE, token)

    def add_reservation(self, minutes_late=20):
        reservation_id = uuid4()
        start = self.now - timedelta(minutes=minutes_late)
        end = self.now + timedelta(minutes=40)
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (reservation_id, self.store, self.customer, self.policy, start, end),
        )
        allocation_id = uuid4()
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                   starts_at,ends_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (allocation_id, self.store, self.table, self.plan, reservation_id, start, end),
        )
        return reservation_id, allocation_id

    def url(self, reservation_id, action, store_id=None):
        return f"/stores/{store_id or self.store}/reservations/{reservation_id}/{action}"

    def test_grace_expiry_releases_seat_once_without_a_visit_or_no_show(self):
        reservation_id, allocation_id = self.add_reservation()
        for _ in range(2):
            result = self.client.post(self.url(reservation_id, "grace-expire"))
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["status"], "grace_expired")
            self.assertIsNone(result.json()["visit_id"])
        row = self.conn.execute(
            "SELECT is_blocking,released_at FROM seat_allocations WHERE id=%s", (allocation_id,),
        ).fetchone()
        self.assertFalse(row["is_blocking"])
        self.assertIsNotNone(row["released_at"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s", (reservation_id,)).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE reservation_id=%s", (reservation_id,)).fetchone()["n"], 0)

    def test_grace_cannot_expire_early(self):
        reservation_id, allocation_id = self.add_reservation(minutes_late=1)
        result = self.client.post(self.url(reservation_id, "grace-expire"))
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json()["error"]["code"], "RESERVATION_GRACE_NOT_ELAPSED")
        self.assertTrue(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE id=%s", (allocation_id,)).fetchone()["is_blocking"])

    def test_late_admission_rechecks_table_and_keeps_original_reservation(self):
        reservation_id, old_allocation = self.add_reservation()
        result = self.client.post(self.url(reservation_id, "admit"), json={"table_id": str(self.table)})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "admitted")
        visit_id = result.json()["visit_id"]
        self.assertIsNotNone(visit_id)
        self.assertFalse(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE id=%s", (old_allocation,)).fetchone()["is_blocking"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE reservation_id=%s AND visit_id=%s AND is_blocking", (reservation_id, visit_id)).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s", (reservation_id,)).fetchone()["n"], 2)
        again = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["visit_id"], visit_id)

    def test_unavailable_late_table_rolls_back_expiry_and_visit(self):
        reservation_id, old_allocation = self.add_reservation()
        other_reservation = uuid4()
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (other_reservation, self.store, self.customer, self.policy,
             self.now, self.now + timedelta(minutes=30)),
        )
        self.assertEqual(self.client.post(self.url(reservation_id, "grace-expire")).status_code, 200)
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                   starts_at,ends_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (uuid4(), self.store, self.table, self.plan, other_reservation,
             self.now, self.now + timedelta(minutes=30)),
        )
        result = self.client.post(self.url(reservation_id, "admit"), json={"table_id": str(self.table)})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json()["error"]["code"], "TABLE_UNAVAILABLE")
        self.assertEqual(self.conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation_id,)).fetchone()["status"], "grace_expired")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE reservation_id=%s", (reservation_id,)).fetchone()["n"], 0)
        self.assertFalse(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE id=%s", (old_allocation,)).fetchone()["is_blocking"])

    def test_failed_late_admission_still_expires_and_releases_reservation(self):
        reservation_id, allocation_id = self.add_reservation()
        result = self.client.post(self.url(reservation_id, "admit"), json={"table_id": str(uuid4())})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json()["error"]["code"], "TABLE_UNAVAILABLE")
        self.assertEqual(self.conn.execute("SELECT status FROM reservations WHERE id=%s", (reservation_id,)).fetchone()["status"], "grace_expired")
        self.assertFalse(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE id=%s", (allocation_id,)).fetchone()["is_blocking"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE reservation_id=%s", (reservation_id,)).fetchone()["n"], 0)

    def test_on_time_admission_reuses_existing_allocation(self):
        reservation_id, allocation_id = self.add_reservation(minutes_late=1)
        result = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "admitted")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE reservation_id=%s", (reservation_id,)).fetchone()["n"], 1)
        row = self.conn.execute("SELECT visit_id,is_blocking,occupied_at FROM seat_allocations WHERE id=%s", (allocation_id,)).fetchone()
        self.assertEqual(str(row["visit_id"]), result.json()["visit_id"])
        self.assertTrue(row["is_blocking"])
        self.assertIsNotNone(row["occupied_at"])
        self.assertEqual(self.client.post(self.url(reservation_id, "no-show"), json={"reason": "오류"}).status_code, 409)

    def test_no_show_requires_reason_and_records_actor_and_time(self):
        reservation_id, allocation_id = self.add_reservation()
        self.assertEqual(self.client.post(self.url(reservation_id, "no-show"), json={"reason": "  "}).status_code, 422)
        result = self.client.post(self.url(reservation_id, "no-show"), json={"reason": "연락 불가"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "no_show")
        row = self.conn.execute("SELECT no_show_assessed_at FROM reservations WHERE id=%s", (reservation_id,)).fetchone()
        self.assertIsNotNone(row["no_show_assessed_at"])
        event = self.conn.execute("SELECT actor_account_id,reason FROM reservation_events WHERE reservation_id=%s AND to_status='no_show'", (reservation_id,)).fetchone()
        self.assertEqual((event["actor_account_id"], event["reason"]), (self.owner, "연락 불가"))
        self.assertFalse(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE id=%s", (allocation_id,)).fetchone()["is_blocking"])
        self.assertEqual(self.client.post(self.url(reservation_id, "no-show"), json={"reason": "재시도"}).status_code, 200)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s AND to_status='no_show'", (reservation_id,)).fetchone()["n"], 1)

    def test_foreign_store_and_inactive_staff_cannot_change_reservation(self):
        reservation_id, allocation_id = self.add_reservation()
        foreign = self.client.post(self.url(reservation_id, "grace-expire", self.other_store))
        self.assertEqual(foreign.status_code, 403)
        self.conn.execute("UPDATE store_staff SET status='inactive' WHERE store_id=%s AND account_id=%s", (self.store, self.owner))
        inactive = self.client.post(self.url(reservation_id, "grace-expire"))
        self.assertEqual(inactive.status_code, 403)
        self.assertTrue(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE id=%s", (allocation_id,)).fetchone()["is_blocking"])

    def test_concurrent_late_admissions_serialize_one_table(self):
        schema = "reservation_race_" + uuid4().hex
        identifier = sql.Identifier(schema)
        with psycopg.connect(os.environ["EATLOG_TEST_DATABASE_URL"], autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        def cleanup():
            with psycopg.connect(os.environ["EATLOG_TEST_DATABASE_URL"], autocommit=True) as admin:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(identifier))
        self.addCleanup(cleanup)
        dsn = os.environ["EATLOG_TEST_DATABASE_URL"]
        options = f"-c search_path={schema},public"
        def connect():
            return psycopg.connect(dsn, options=options, row_factory=dict_row)
        store, owner, customer, policy, plan, table, first, second = (uuid4() for _ in range(8))
        token = uuid4().hex
        now = datetime.now(UTC)
        with connect() as conn:
            migrations = Path(__file__).resolve().parents[1] / "database" / "migrations"
            for migration in sorted(migrations.glob("[0-9]*.sql")):
                conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Test','Test','UTC','active')", (store,))
            for account_id in (owner, customer):
                conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Test')", (account_id,))
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')", (uuid4(), store, owner))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)", (auth.digest(token), owner, now + timedelta(hours=1)))
            conn.execute(
                """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                       confirmation_mode,booking_unit,no_show_grace_minutes,occupancy_minutes,effective_from)
                   VALUES (%s,%s,1,true,true,'test','table',10,30,%s)""",
                (policy, store, now - timedelta(days=1)),
            )
            conn.execute("INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height,effective_from) VALUES (%s,%s,1,'published',100,100,%s)", (plan, store, now - timedelta(days=1)))
            conn.execute("INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity) VALUES (%s,%s,'table','T1',1,4)", (table, store))
            conn.execute("INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code) VALUES (%s,%s,%s,%s,0,0,10,10,0,'rectangle')", (uuid4(), store, plan, table))
            opened, closes = now - timedelta(hours=1), now + timedelta(hours=2)
            conn.execute(
                """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,%s,'open',%s,%s,%s)""",
                (uuid4(), store, opened.weekday(), opened.time().replace(tzinfo=None),
                 closes.time().replace(tzinfo=None), opened.date() != closes.date()),
            )
            for reservation_id in (first, second):
                conn.execute(
                    """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                           scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'grace_expired')""",
                    (reservation_id, store, customer, policy, now - timedelta(minutes=20), now + timedelta(minutes=40)),
                )
        barrier = Barrier(2)
        def send(reservation_id):
            with TestClient(app) as client:
                client.cookies.set(auth.COOKIE, token)
                barrier.wait(timeout=5)
                return client.post(
                    f"/stores/{store}/reservations/{reservation_id}/admit",
                    json={"table_id": str(table)},
                ).status_code
        with patch.object(auth, "connection", side_effect=connect), ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(send, (first, second)), [200, 409])
        with connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM visits").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE is_blocking").fetchone()["n"], 1)


if __name__ == "__main__":
    unittest.main()
