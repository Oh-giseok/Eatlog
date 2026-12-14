"""M05 call, expiry, and recovery against rolled-back local PostgreSQL rows."""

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


class StoreWaitlistCallTests(unittest.TestCase):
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
                   confirmation_mode,booking_unit,waitlist_call_grace_minutes,occupancy_minutes,effective_from)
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
        opened, closes = self.now - timedelta(hours=1), self.now + timedelta(hours=2)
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

    def test_anonymous_walk_in_waitlist_flows_to_pos_only_after_admission(self):
        body = {"request_key": str(uuid4()), "party_size": 2, "contact_name": "현장 손님"}
        created = self.client.post(f"/stores/{self.store}/waitlist", json=body)
        self.assertEqual(created.status_code, 201, created.text)
        repeated = self.client.post(f"/stores/{self.store}/waitlist", json=body)
        self.assertEqual(repeated.status_code, 201, repeated.text)
        self.assertEqual(created.json()["id"], repeated.json()["id"])
        entry_id = created.json()["id"]
        queue = self.client.get(f"/stores/{self.store}/waitlist")
        self.assertEqual(queue.status_code, 200, queue.text)
        item = next(row for row in queue.json() if row["entry_id"] == entry_id)
        self.assertIsNone(item["requested_by_account_id"])
        self.assertIsNone(item["visit_id"])
        called = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(called.status_code, 200, called.text)
        admitted = self.client.post(self.url(entry_id, "admit"), json={})
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertIsNotNone(admitted.json()["visit_id"])
        stored = self.conn.execute(
            "SELECT requested_by_account_id,store_customer_id FROM waitlist_entries WHERE id=%s", (entry_id,),
        ).fetchone()
        self.assertIsNone(stored["requested_by_account_id"])
        self.assertIsNone(stored["store_customer_id"])

    def test_store_call_grace_controls_waitlist_and_pos_expiry(self):
        self.conn.execute(
            "UPDATE operating_policies SET waitlist_call_grace_minutes=3 WHERE id=%s",
            (self.policy,),
        )
        created = self.client.post(f"/stores/{self.store}/waitlist", json={
            "request_key": str(uuid4()), "party_size": 2,
        })
        self.assertEqual(created.status_code, 201, created.text)
        entry_id = created.json()["id"]
        called = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(called.status_code, 200, called.text)
        called_at = datetime.fromisoformat(called.json()["called_at"])
        expires_at = datetime.fromisoformat(called.json()["call_expires_at"])
        self.assertEqual(expires_at - called_at, timedelta(minutes=3))

        queue = self.client.get(f"/stores/{self.store}/waitlist")
        self.assertEqual(queue.status_code, 200, queue.text)
        entry = next(item for item in queue.json() if item["entry_id"] == entry_id)
        self.assertEqual(datetime.fromisoformat(entry["call_expires_at"]), expires_at)
        self.assertTrue(entry["can_admit"])
        arrivals = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertEqual(arrivals.status_code, 200, arrivals.text)
        arrival = next(item for item in arrivals.json() if item["waitlist_entry_id"] == entry_id)
        self.assertEqual(datetime.fromisoformat(arrival["call_expires_at"]), expires_at)
        self.assertTrue(arrival["can_admit"])

        past_call = self.now - timedelta(minutes=4)
        self.conn.execute("UPDATE waitlist_entries SET called_at=%s WHERE id=%s", (past_call, entry_id))
        self.conn.execute(
            "UPDATE pos_arrivals SET called_at=%s,call_expires_at=%s WHERE waitlist_entry_id=%s",
            (past_call, past_call + timedelta(minutes=3), entry_id),
        )
        expired = self.client.post(self.url(entry_id, "call-expire"))
        self.assertEqual(expired.status_code, 200, expired.text)

    def test_existing_waitlist_without_pos_arrival_uses_policy_grace(self):
        self.conn.execute(
            "UPDATE operating_policies SET waitlist_call_grace_minutes=4 WHERE id=%s",
            (self.policy,),
        )
        called_at = self.now - timedelta(minutes=1)
        entry_id = self.add_entry(status="called", called_at=called_at)
        queue = self.client.get(f"/stores/{self.store}/waitlist")
        self.assertEqual(queue.status_code, 200, queue.text)
        entry = next(item for item in queue.json() if item["entry_id"] == str(entry_id))
        self.assertEqual(
            datetime.fromisoformat(entry["call_expires_at"]) - called_at,
            timedelta(minutes=4),
        )
        arrivals = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertEqual(arrivals.status_code, 200, arrivals.text)
        arrival = next(item for item in arrivals.json() if item["waitlist_entry_id"] == str(entry_id))
        self.assertEqual(
            datetime.fromisoformat(arrival["call_expires_at"]) - called_at,
            timedelta(minutes=4),
        )

    def add_entry(self, *, account_id=None, queue_number=1, status="waiting", is_active=True, called_at=None):
        entry_id = uuid4()
        self.conn.execute(
            """INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                   queue_number,party_size,status,is_active,registered_at,called_at)
               VALUES (%s,%s,%s,%s,%s,%s,2,%s,%s,%s,%s)""",
            (entry_id, self.store, account_id, self.policy, self.now.date(), queue_number,
             status, is_active, self.now - timedelta(minutes=10 - queue_number), called_at),
        )
        return entry_id

    def url(self, entry_id, action):
        return f"/stores/{self.store}/waitlist/{entry_id}/{action}"

    def test_staff_edit_preserves_queue_and_identity_before_call(self):
        entry_id = self.add_entry(queue_number=1)
        path = f"/stores/{self.store}/waitlist/{entry_id}"
        changed = self.client.patch(path, json={"party_size": 3, "contact_name": "현장 3인"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["party_size"], 3)
        stored = self.conn.execute(
            "SELECT queue_number,requested_by_account_id,party_size,contact_snapshot FROM waitlist_entries WHERE id=%s",
            (entry_id,),
        ).fetchone()
        self.assertEqual(stored["queue_number"], 1)
        self.assertIsNone(stored["requested_by_account_id"])
        self.assertEqual(stored["contact_snapshot"], "현장 3인")
        self.assertEqual(self.client.patch(path, json={"party_size": 3, "contact_name": "현장 3인"}).status_code, 200)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s AND event_type='waitlist_updated'",
            (entry_id,),
        ).fetchone()["n"], 1)
        app_entry = self.add_entry(account_id=self.customer, queue_number=2)
        self.assertEqual(self.client.patch(f"/stores/{self.store}/waitlist/{app_entry}", json={"contact_name": "다른 사람"}).status_code, 409)
        app_edit = self.client.patch(f"/stores/{self.store}/waitlist/{app_entry}", json={"party_size": 4})
        self.assertEqual(app_edit.status_code, 200, app_edit.text)
        self.assertEqual(self.conn.execute(
            "SELECT requested_by_account_id FROM waitlist_entries WHERE id=%s", (app_entry,),
        ).fetchone()["requested_by_account_id"], self.customer)
        self.assertEqual(self.client.patch(f"/stores/{self.other_store}/waitlist/{entry_id}", json={"party_size": 4}).status_code, 403)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        self.assertEqual(self.client.patch(path, json={"party_size": 4}).status_code, 409)

    def test_staff_cancel_called_entry_releases_hold_once(self):
        entry_id = self.add_entry(account_id=self.customer)
        path = self.url(entry_id, "cancel")
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        self.assertEqual(self.client.post(path, json={"reason": " "}).status_code, 422)
        for _ in range(2):
            cancelled = self.client.post(path, json={"reason": "고객 요청"})
            self.assertEqual(cancelled.status_code, 200, cancelled.text)
            self.assertEqual(cancelled.json()["status"], "cancelled")
        stored = self.conn.execute(
            "SELECT status,is_active,cancelled_at FROM waitlist_entries WHERE id=%s", (entry_id,),
        ).fetchone()
        self.assertEqual(stored["status"], "cancelled")
        self.assertFalse(stored["is_active"])
        self.assertIsNotNone(stored["cancelled_at"])
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (entry_id,),
        ).fetchone()["n"], 0)
        events = self.conn.execute(
            "SELECT event_type,note FROM waitlist_events WHERE waitlist_entry_id=%s AND event_type='waitlist_staff_cancelled'",
            (entry_id,),
        ).fetchall()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["note"], "고객 요청")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,),
        ).fetchone()["n"], 0)
        other = self.add_entry(queue_number=2)
        self.assertEqual(self.client.post(self.url(other, "call"), json={"table_id": str(self.table)}).status_code, 200)
        self.assertEqual(self.client.post(f"/stores/{self.other_store}/waitlist/{entry_id}/cancel", json={"reason": "test"}).status_code, 403)

    def test_call_reserves_table_and_retries_without_duplicate_event(self):
        entry_id = self.add_entry(account_id=self.customer)
        for _ in range(2):
            result = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["status"], "called")
            self.assertEqual(result.json()["table_id"], str(self.table))
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 1)
        allocation = self.conn.execute(
            "SELECT is_blocking,waitlist_entry_id,ends_at FROM seat_allocations WHERE waitlist_entry_id=%s", (entry_id,),
        ).fetchone()
        self.assertTrue(allocation["is_blocking"])
        self.assertEqual(allocation["waitlist_entry_id"], entry_id)
        self.assertGreaterEqual(allocation["ends_at"], self.now + timedelta(minutes=29))
        other = self.add_entry(queue_number=2)
        unavailable = self.client.post(self.url(other, "call"), json={"table_id": str(self.table)})
        self.assertEqual(unavailable.status_code, 409)
        self.assertEqual(unavailable.json()["error"]["code"], "TABLE_UNAVAILABLE")

    def test_call_respects_waiting_order_for_suitable_table(self):
        first = self.add_entry(queue_number=1)
        second = self.add_entry(queue_number=2)
        early = self.client.post(self.url(second, "call"), json={"table_id": str(self.table)})
        self.assertEqual(early.status_code, 409)
        self.assertEqual(early.json()["error"]["code"], "WAITLIST_TURN_NOT_READY")
        self.assertEqual(self.client.post(self.url(first, "call"), json={"table_id": str(self.table)}).status_code, 200)

    def test_expiry_marks_call_expired_without_visit(self):
        entry_id = self.add_entry(account_id=self.customer)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        self.assertEqual(self.client.post(self.url(entry_id, "call-expire")).status_code, 409)
        self.conn.execute("UPDATE waitlist_entries SET called_at=%s WHERE id=%s", (self.now - timedelta(minutes=20), entry_id))
        self.conn.execute(
            "UPDATE seat_allocations SET starts_at=%s,ends_at=%s WHERE waitlist_entry_id=%s",
            (self.now - timedelta(minutes=31), self.now - timedelta(minutes=1), entry_id),
        )
        table = next(row for row in self.client.get(f"/stores/{self.store}/visits/tables").json()
                     if row["table_id"] == str(self.table))
        self.assertTrue(table["is_blocked"])
        self.assertEqual(table["pos_state"], "held")
        take_table = self.client.post(f"/stores/{self.store}/visits/walk-in", json={
            "source_key": "expired-hold-still-blocks", "table_id": str(self.table), "party_size": 2,
        })
        self.assertEqual(take_table.status_code, 409)
        for _ in range(2):
            expired = self.client.post(self.url(entry_id, "call-expire"))
            self.assertEqual(expired.status_code, 200, expired.text)
            self.assertEqual(expired.json()["status"], "call_expired")
        self.assertFalse(self.conn.execute("SELECT is_active FROM waitlist_entries WHERE id=%s", (entry_id,)).fetchone()["is_active"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (entry_id,)).fetchone()["n"], 0)
        recovery = self.client.get(f"/stores/{self.store}/waitlist/recovery")
        self.assertEqual(recovery.status_code, 200, recovery.text)
        self.assertEqual([item["entry_id"] for item in recovery.json()], [str(entry_id)])
        recalled = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(recalled.status_code, 409, recalled.text)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 2)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 0)

    def test_admission_uses_existing_hold_and_creates_one_real_visit(self):
        entry_id = self.add_entry(account_id=self.customer)
        waiting = self.client.post(self.url(entry_id, "admit"))
        self.assertEqual(waiting.status_code, 409)
        self.assertEqual(waiting.json()["error"]["code"], "WAITLIST_NOT_CALLED")
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        original = self.conn.execute(
            "SELECT id FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (entry_id,),
        ).fetchone()["id"]
        for _ in range(2):
            admitted = self.client.post(self.url(entry_id, "admit"))
            self.assertEqual(admitted.status_code, 200, admitted.text)
            self.assertEqual(admitted.json()["status"], "admitted")
            self.assertEqual(admitted.json()["table_id"], str(self.table))
        visit_id = admitted.json()["visit_id"]
        entry = self.conn.execute(
            "SELECT status,is_active,admitted_at FROM waitlist_entries WHERE id=%s", (entry_id,),
        ).fetchone()
        self.assertEqual(entry["status"], "admitted")
        self.assertFalse(entry["is_active"])
        self.assertIsNotNone(entry["admitted_at"])
        allocation = self.conn.execute(
            """SELECT id,visit_id,is_blocking,ends_at='infinity'::timestamptz AS open_end
               FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking""",
            (entry_id,),
        ).fetchone()
        self.assertEqual(allocation["id"], original)
        self.assertEqual(str(allocation["visit_id"]), visit_id)
        self.assertTrue(allocation["is_blocking"])
        self.assertTrue(allocation["open_end"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 2)
        self.assertEqual(self.client.post(self.url(entry_id, "call-expire")).status_code, 409)

    def test_expired_call_cannot_be_admitted_or_recalled(self):
        entry_id = self.add_entry(account_id=self.customer)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        self.conn.execute("UPDATE waitlist_entries SET called_at=%s WHERE id=%s", (self.now - timedelta(minutes=20), entry_id))
        late = self.client.post(self.url(entry_id, "admit"))
        self.assertEqual(late.status_code, 409)
        self.assertEqual(late.json()["error"]["code"], "WAITLIST_CALL_EXPIRED_PENDING")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 0)
        self.assertEqual(self.client.post(self.url(entry_id, "call-expire")).status_code, 200)
        self.assertEqual(self.client.post(self.url(entry_id, "admit")).status_code, 409)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 409)

    def test_admission_links_only_matching_existing_store_customer(self):
        store_customer = uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'active')",
            (store_customer, self.store, self.customer),
        )
        entry_id = self.add_entry(account_id=self.customer)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        admitted = self.client.post(self.url(entry_id, "admit"))
        self.assertEqual(admitted.status_code, 200, admitted.text)
        linked = self.conn.execute(
            "SELECT store_customer_id,confirmed_by_account_id FROM visit_customers WHERE visit_id=%s",
            (admitted.json()["visit_id"],),
        ).fetchone()
        self.assertEqual((linked["store_customer_id"], linked["confirmed_by_account_id"]), (store_customer, self.owner))
        other = self.client.post(f"/stores/{self.other_store}/waitlist/{entry_id}/admit")
        self.assertEqual(other.status_code, 403)

    def test_admission_creates_store_customer_for_first_time_account_once(self):
        entry_id = self.add_entry(account_id=self.customer)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        for _ in range(2):
            admitted = self.client.post(self.url(entry_id, "admit"))
            self.assertEqual(admitted.status_code, 200, admitted.text)
        customers = self.conn.execute(
            "SELECT id,display_name FROM store_customers WHERE store_id=%s AND current_account_id=%s",
            (self.store, self.customer),
        ).fetchall()
        self.assertEqual(len(customers), 1)
        self.assertEqual(customers[0]["display_name"], "Test")
        linked = self.conn.execute(
            """SELECT store_customer_id,account_id_at_confirmation,confirmed_by_account_id
               FROM visit_customers WHERE visit_id=%s""",
            (admitted.json()["visit_id"],),
        ).fetchall()
        self.assertEqual(len(linked), 1)
        self.assertEqual(
            (linked[0]["store_customer_id"], linked[0]["account_id_at_confirmation"], linked[0]["confirmed_by_account_id"]),
            (customers[0]["id"], self.customer, self.owner),
        )
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM store_customers WHERE store_id=%s AND current_account_id=%s", (self.other_store, self.customer),
        ).fetchone())

    def test_admission_rejects_inactive_store_customer_for_account(self):
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'merged')",
            (uuid4(), self.store, self.customer),
        )
        entry_id = self.add_entry(account_id=self.customer)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        blocked = self.client.post(self.url(entry_id, "admit"))
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "WAITLIST_CUSTOMER_IDENTITY_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 0)

    def test_future_reservation_conflict_rolls_back_admission(self):
        entry_id = self.add_entry(account_id=self.customer)
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        reservation_id = uuid4()
        future_start = self.now + timedelta(hours=1)
        future_end = self.now + timedelta(hours=2)
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (reservation_id, self.store, self.customer, self.policy, future_start, future_end),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                   starts_at,ends_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (uuid4(), self.store, self.table, self.plan, reservation_id, future_start, future_end),
        )
        blocked = self.client.post(self.url(entry_id, "admit"))
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "TABLE_UNAVAILABLE")
        self.assertEqual(self.conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (entry_id,)).fetchone()["status"], "called")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 0)
        allocation = self.conn.execute(
            "SELECT visit_id,is_blocking FROM seat_allocations WHERE waitlist_entry_id=%s", (entry_id,),
        ).fetchone()
        self.assertIsNone(allocation["visit_id"])
        self.assertTrue(allocation["is_blocking"])

    def test_anonymous_expiry_is_not_recallable_or_listed(self):
        entry_id = self.add_entry()
        self.assertEqual(self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)}).status_code, 200)
        self.conn.execute("UPDATE waitlist_entries SET called_at=%s WHERE id=%s", (self.now - timedelta(minutes=20), entry_id))
        self.assertEqual(self.client.post(self.url(entry_id, "call-expire")).status_code, 200)
        self.assertEqual(self.client.get(f"/stores/{self.store}/waitlist/recovery").json(), [])
        refused = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.json()["error"]["code"], "WAITLIST_STATE_CONFLICT")

    def test_newer_active_entry_blocks_recall_and_foreign_store_is_denied(self):
        entry_id = self.add_entry(account_id=self.customer, status="call_expired", is_active=False,
                                  called_at=self.now - timedelta(minutes=20))
        self.add_entry(account_id=self.customer, queue_number=2)
        refused = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.json()["error"]["code"], "WAITLIST_STATE_CONFLICT")
        foreign = self.client.get(f"/stores/{self.other_store}/waitlist/recovery")
        self.assertEqual(foreign.status_code, 403)

    def test_existing_reservation_blocks_call_without_changing_waitlist(self):
        entry_id = self.add_entry(account_id=self.customer)
        reservation_id = uuid4()
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (reservation_id, self.store, self.customer, self.policy,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=45)),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                   starts_at,ends_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (uuid4(), self.store, self.table, self.plan, reservation_id,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=45)),
        )
        blocked = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "TABLE_UNAVAILABLE")
        self.assertEqual(self.conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (entry_id,)).fetchone()["status"], "waiting")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM waitlist_events WHERE waitlist_entry_id=%s", (entry_id,)).fetchone()["n"], 0)

    def test_customer_cancelling_called_entry_releases_its_table(self):
        entry_id = self.add_entry(account_id=self.customer)
        called = self.client.post(self.url(entry_id, "call"), json={"table_id": str(self.table)})
        self.assertEqual(called.status_code, 200, called.text)
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(token), self.customer, self.now + timedelta(hours=1)),
        )
        self.client.cookies.set(auth.COOKIE, token)
        cancelled = self.client.post(f"/customer/me/waitlist/{entry_id}/cancel")
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(self.conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (entry_id,)).fetchone()["status"], "cancelled")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking", (entry_id,)).fetchone()["n"], 0)

    def test_concurrent_calls_order_edits_checkout_and_refunds_are_serialized(self):
        schema = "waitlist_call_race_" + uuid4().hex
        identifier = sql.Identifier(schema)
        dsn = os.environ["EATLOG_TEST_DATABASE_URL"]
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        def cleanup():
            with psycopg.connect(dsn, autocommit=True) as admin:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(identifier))
        self.addCleanup(cleanup)
        options = f"-c search_path={schema},public"
        def connect():
            return psycopg.connect(dsn, options=options, row_factory=dict_row)
        store, owner, policy, plan, table, first, second = (uuid4() for _ in range(7))
        now = datetime.now(UTC)
        token = uuid4().hex
        with connect() as conn:
            migrations = Path(__file__).resolve().parents[1] / "database" / "migrations"
            for migration in sorted(migrations.glob("[0-9]*.sql")):
                conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Test','Test','UTC','active')", (store,))
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Test')", (owner,))
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')", (uuid4(), store, owner))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)", (auth.digest(token), owner, now + timedelta(hours=1)))
            conn.execute(
                """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                       confirmation_mode,booking_unit,waitlist_call_grace_minutes,occupancy_minutes,effective_from)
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
            for number, entry_id in enumerate((first, second), 1):
                conn.execute(
                    """INSERT INTO waitlist_entries(id,store_id,policy_id,service_date,queue_number,
                           party_size,status,registered_at) VALUES (%s,%s,%s,%s,%s,2,'waiting',%s)""",
                    (entry_id, store, policy, now.date(), number, now - timedelta(minutes=10 - number)),
                )
        barrier = Barrier(2)
        def send(entry_id):
            with TestClient(app) as client:
                client.cookies.set(auth.COOKIE, token)
                barrier.wait(timeout=5)
                return client.post(
                    f"/stores/{store}/waitlist/{entry_id}/call", json={"table_id": str(table)},
                ).status_code
        with patch.object(auth, "connection", side_effect=connect), ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(send, (first, second)), [200, 409])
        with connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE is_blocking").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_entries WHERE status='called'").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_events").fetchone()["n"], 1)
            conn.execute("UPDATE waitlist_entries SET called_at=%s WHERE id=%s",
                         (now - timedelta(minutes=12), first))
            menu_id = uuid4()
            conn.execute(
                """INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active)
                   VALUES (%s,%s,'Concurrent test',10000,'KRW',true)""", (menu_id, store),
            )

        def request(method, path, body=None):
            with TestClient(app) as client:
                client.cookies.set(auth.COOKIE, token)
                return client.request(method, path, json=body)

        def race(method, path, payloads):
            start = Barrier(2)

            def send_body(body):
                start.wait(timeout=5)
                return request(method, path, body)

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(send_body, payloads))

        with patch.object(auth, "connection", side_effect=connect):
            self.assertEqual(request("POST", f"/stores/{store}/waitlist/{first}/call-expire").status_code, 200)
            base = f"/stores/{store}/visits"
            visit = request("POST", base + "/walk-in", {
                "source_key": "race-visit", "table_id": str(table), "party_size": 2,
            })
            self.assertEqual(visit.status_code, 201, visit.text)
            base += "/" + visit.json()["visit_id"]
            placed = request("POST", base + "/orders", {
                "source_key": "race-order", "items": [{"menu_item_id": str(menu_id), "quantity": 1}],
            })
            self.assertEqual(placed.status_code, 201, placed.text)
            order_url = f"{base}/orders/{placed.json()['order_id']}"
            edits = race("PATCH", order_url, [
                {"source_key": f"race-edit-{n}", "expected_revision": 0,
                 "items": [{"menu_item_id": str(menu_id), "quantity": n}]}
                for n in (2, 3)
            ])
            self.assertCountEqual([row.status_code for row in edits], [200, 409])
            rejected = next(row for row in edits if row.status_code == 409)
            self.assertEqual(rejected.json()["error"]["code"], "ORDER_REVISION_CONFLICT")
            checkout = {"source_key": "race-checkout", "mode": "full", "method_code": "card"}
            payments = race("POST", base + "/checkout", [checkout, checkout])
            self.assertEqual([row.status_code for row in payments], [201, 201])
            self.assertEqual(payments[0].json(), payments[1].json())
            item = request("GET", base).json()["orders"][0]["items"][0]
            refunds = race("POST", f"{order_url}/items/{item['id']}/refunds", [
                {"source_key": f"race-refund-{n}", "reason": "Concurrent refund"}
                for n in (1, 2)
            ])
            self.assertCountEqual([row.status_code for row in refunds], [201, 409])
        with connect() as conn:
            for table in ("pos_checkouts", "payments", "pos_item_refund_requests", "payment_adjustments"):
                count = conn.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))).fetchone()["n"]
                self.assertEqual(count, 1, table)


if __name__ == "__main__":
    unittest.main()
