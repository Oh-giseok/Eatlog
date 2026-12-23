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
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

from eatlog_api import auth
from eatlog_api.domains.booking.booking_schedule import eligible_waitlist_day
from eatlog_api.domains.booking.booking_storage import (
    customer_booking_transaction,
    load_registered_floor_plan,
    store_reservation_application,
    store_reservation_cancellation,
    store_reservation_change,
    store_waitlist_cancellation,
    store_waitlist_application,
)
from eatlog_api.domains.booking.customer_reservations import ReservationRequest, TableSelection
from eatlog_api.domains.booking.customer_waitlist import WaitlistRequest
from eatlog_api.domains.booking.booking_writes import (
    BookingWriteContract,
    ReservationTarget,
    get_booking_write_contract,
)
from eatlog_api.main import app


def admin_cleanup(dsn, schema):
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


class BookingStorageTests(unittest.TestCase):
    def setUp(self):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn:
            self.skipTest("EATLOG_TEST_DATABASE_URL is not set")
        self.dsn = dsn
        self.conn = psycopg.connect(dsn, row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.enterContext(patch.object(auth, "connection", side_effect=lambda: nullcontext(self.conn)))
        self.store, self.owner, self.other, self.policy, self.plan = (uuid4() for _ in range(5))
        today = datetime.now(UTC).date()
        next_friday = (4 - today.weekday()) % 7 or 7
        self.start = datetime.combine(today + timedelta(days=next_friday), datetime.min.time(), UTC) + timedelta(hours=9)
        self.end = self.start + timedelta(hours=1)
        self.conn.execute(
            "INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Test','Test','Asia/Seoul','active')",
            (self.store,),
        )
        for account_id in (self.owner, self.other):
            self.conn.execute(
                "INSERT INTO accounts(id,display_name,status,preferred_mode) VALUES (%s,'Test','active','customer')",
                (account_id,),
            )
        self.conn.execute(
            """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                   confirmation_mode,booking_unit,effective_from,occupancy_minutes)
               VALUES (%s,%s,1,true,true,'test-mode','table',now(),60)""", (self.policy, self.store),
        )
        self.conn.execute(
            """INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height)
               VALUES (%s,%s,1,'test-selected',100,100)""", (self.plan, self.store),
        )

    def add_table(self, label, min_capacity, max_capacity):
        table = uuid4()
        self.conn.execute(
            """INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity)
               VALUES (%s,%s,'table',%s,%s,%s)""", (table, self.store, label, min_capacity, max_capacity),
        )
        self.conn.execute(
            """INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
               VALUES (%s,%s,%s,%s,0,0,10,10,0,'test-shape')""", (uuid4(), self.store, self.plan, table),
        )
        return table

    def add_reservation(self):
        reservation = uuid4()
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,
                   scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'test-booked')""",
            (reservation, self.store, self.owner, self.policy, self.start, self.end),
        )
        return reservation

    def add_allocation(self, conn, reservation, table):
        conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'test-blocking')""",
            (uuid4(), self.store, table, self.plan, reservation, self.start, self.end),
        )

    def test_floor_plan_elements_publish_with_round_table_without_releasing_allocations(self):
        table = self.add_table("A", 1, 4)
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))
        self.conn.execute("UPDATE floor_plan_versions SET status='published',effective_from=now()-interval '1 day' WHERE id=%s", (self.plan,))
        self.conn.execute("UPDATE operating_policies SET slot_minutes=30 WHERE id=%s", (self.policy,))
        self.conn.execute(
            """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
               VALUES (%s,%s,4,'open','17:00','23:00',false)""", (uuid4(), self.store),
        )
        self.conn.execute(
            "INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
            (uuid4(), self.store, self.owner),
        )
        self.add_allocation(self.conn, self.add_reservation(), table)
        base = f"/stores/{self.store}"
        elements = [
            {"id": kind, "kind": kind, "name": "", "x": 0, "y": 5, "width": 20, "height": 10,
             "rotation": 20, "color": "#405671", "stroke": 2,
             **({"bend": 60} if kind.endswith("urve") else {})}
            for kind in ("wall", "window", "zone", "line", "dashed", "curve", "dashedCurve")
        ]
        placement = {"table_id": str(table), "x": 30, "y": 30, "width": 25, "height": 25,
                     "rotation": 30, "shape_code": "round"}
        with patch.dict(app.dependency_overrides, {auth.current_account: lambda: {"id": self.owner}}), \
                patch.object(auth, "service_connection", side_effect=lambda: nullcontext(self.conn)):
            client = TestClient(app)
            self.addCleanup(client.close)
            # Reuse the open test transaction across route savepoints.
            draft = client.post(f"{base}/settings/floor-plans/drafts", json={"canvas_width": 100, "canvas_height": 100})
            self.assertEqual(draft.status_code, 201, draft.text)
            plan_id = draft.json()["floor_plan_id"]
            route = f"{base}/settings/floor-plans/{plan_id}"
            invalid = client.put(f"{route}/placements", json={"placements": [placement],
                                  "elements": [{**elements[0], "x": 99}]})
            self.assertEqual(invalid.status_code, 422)
            saved = client.put(f"{route}/placements", json={"placements": [placement], "elements": elements})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(saved.json()["elements"], elements)
            self.assertEqual(client.post(f"{route}/publish").status_code, 409)
            self.assertTrue(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE resource_id=%s", (table,)).fetchone()["is_blocking"])
            self.conn.execute("UPDATE seat_allocations SET status='released',is_blocking=false WHERE resource_id=%s", (table,))
            published = client.post(f"{route}/publish")
            self.assertEqual(published.status_code, 200, published.text)
            pos = client.get(f"{base}/visits/tables").json()[0]
            customer = client.get(
                f"/customer/stores/{self.store}/reservation-floor-plan",
                params={"scheduled_start": self.start.isoformat(), "party_size": 2},
            )
            self.assertEqual(customer.status_code, 200, customer.text)
            view = customer.json()
            self.assertEqual(view["id"], pos["floor_plan_id"])
            self.assertEqual(view["id"], plan_id)
            self.assertEqual(pos["floor_plan_elements"], elements)
            self.assertEqual([item["kind"] for item in view["elements"]], [item["kind"] for item in elements])
            self.assertEqual(view["tables"][0]["shape_code"], pos["shape_code"])
            self.assertEqual(view["tables"][0]["shape_code"], "round")
            self.assertTrue(view["tables"][0]["is_available"])

    def test_demo_booking_visit_and_replies(self):
        from eatlog_api.domains.demo_visits import advance_demo, due_demo_reservations
        from eatlog_api.domains.booking_expiry import due_start_reminders, due_candidates

        sql_run = self.conn.execute
        table = self.add_table("Demo", 1, 4)
        sql_run("UPDATE floor_plan_versions SET status='published',effective_from=now() WHERE id=%s", (self.plan,))
        sql_run("UPDATE operating_policies SET slot_minutes=30,no_show_grace_minutes=10 WHERE id=%s", (self.policy,))
        sql_run("""INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,4,'open','18:00','22:00',false)""", (uuid4(), self.store))
        token = uuid4().hex
        sql_run("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                (auth.digest(token), self.owner))
        client = TestClient(app)
        client.cookies.set(auth.COOKIE, token)
        url = "/customer/me/demo-reservations"
        payload = dict(store_id=str(self.store), table_id=str(table), scheduled_start=self.start.isoformat(), party_size=2)
        self.assertEqual(client.post(url, json=payload).status_code, 409)
        sql_run("INSERT INTO demo_reservation_stores VALUES (%s)", (self.store,))
        self.assertEqual(client.post("/customer/me/reservations", json=payload).status_code, 409)
        first = client.post(url, json=payload)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertTrue(first.json()["is_demo"])
        self.assertEqual(client.post(url, json=payload).status_code, 409)
        self.assertEqual(client.post(url + "/" + first.json()["id"] + "/cancel").status_code, 200)
        rid = client.post(url, json=payload).json()["id"]
        selection = dict(table_id=str(table), scheduled_start=(self.start + timedelta(hours=1)).isoformat(), party_size=2)
        self.assertEqual(client.patch(url + "/" + rid, json=selection).status_code, 200)
        self.assertIsNone(sql_run("SELECT 1 FROM pos_arrivals WHERE store_id=%s", (self.store,)).fetchone())
        self.assertTrue(client.get("/customer/me/reservations").json()[0]["is_demo"])
        sql_run("""UPDATE reservations SET scheduled_start=now()-interval '20 min',
                   scheduled_end=now()+interval '40 min' WHERE id=%s""", (rid,))
        self.assertEqual(client.post(url + "/" + rid + "/cancel").status_code, 409)
        self.assertTrue(any(str(r["id"]) == rid for r in due_demo_reservations(self.conn, 100)))
        for candidates in (due_candidates(self.conn, "reservation"), due_start_reminders(self.conn)):
            self.assertFalse(any(str(item) == rid for _, item in candidates))
        for _ in range(2):
            advance_demo(self.conn, self.store, rid)
        visits = client.get("/customer/me/visits").json()
        self.assertEqual(len(visits), 1)
        visit = visits[0]["id"]
        assets = [str(uuid4()), str(uuid4())]
        for asset in assets:
            sql_run("""INSERT INTO media_assets(id,owner_account_id,store_id,storage_key,mime_type,
                       byte_size,original_name,status) VALUES (%s,%s,%s,%s,'image/webp',10,'test.webp','ready')""",
                    (asset, self.owner, self.store, asset))
            sql_run("INSERT INTO review_uploads(asset_id,store_id,visit_id,account_id) VALUES (%s,%s,%s,%s)",
                    (asset, self.store, visit, self.owner))
        review = dict(request_key=str(uuid4()), rating=5, body="좋아요", receipt_asset_id=assets[0], photo_asset_ids=assets[1:])
        complaint = dict(request_key=str(uuid4()), store_id=str(self.store), subject="위생", body="테이블")
        for _ in range(2):
            result = client.post(f"/customer/me/visits/{visit}/review", json=review)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertIn("감사", result.json()["store_reply"]["body"])
            replies = client.post("/customer/me/complaints", json=complaint).json()["public_replies"]
            self.assertEqual(len(replies), 1)
            self.assertIn("청결", replies[0]["body"])
        events = sql_run("SELECT event_type FROM notifications WHERE account_id=%s AND source_type IN ('review','complaint')",
                         (self.owner,)).fetchall()
        self.assertCountEqual([e["event_type"] for e in events], ["review_replied", "complaint_replied"])
        sql_run("UPDATE reservations SET scheduled_end=now() WHERE id=%s", (rid,))
        advance_demo(self.conn, self.store, rid)
        self.assertFalse(sql_run("SELECT 1 FROM seat_allocations WHERE visit_id=%s AND is_blocking", (visit,)).fetchone())
        self.assertEqual(sql_run("SELECT status FROM visits WHERE id=%s", (visit,)).fetchone()["status"], "completed")

        # A store with a CRM owner must stay on the normal path even if registered as demo.
        sql_run("""INSERT INTO store_staff(id,store_id,account_id,role_code,status)
                   VALUES (%s,%s,%s,'owner','active')""", (uuid4(), self.store, self.other))
        self.assertEqual(client.post(url, json=payload).status_code, 409)
        normal = client.post("/customer/me/reservations", json=payload)
        self.assertEqual(normal.status_code, 201, normal.text)
        self.assertFalse(normal.json()["is_demo"])
        self.assertIsNotNone(sql_run("SELECT 1 FROM pos_arrivals WHERE reservation_id=%s",
                                     (normal.json()["id"],)).fetchone())
        complaint["request_key"] = str(uuid4())
        self.assertEqual(client.post("/customer/me/complaints", json=complaint).json()["public_replies"], [])

    def test_production_schedule_uses_published_plan_and_overnight_service_date(self):
        table = self.add_table("A", 1, 4)
        self.conn.execute("UPDATE floor_plan_versions SET status='published', effective_from=%s WHERE id=%s",
                          (self.start - timedelta(days=1), self.plan))
        self.conn.execute("UPDATE operating_policies SET slot_minutes=30 WHERE id=%s", (self.policy,))
        for kind, opens, closes, overnight in (("open", "18:00", "02:00", True),
                                               ("break", "20:00", "21:00", False)):
            self.conn.execute(
                """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,4,%s,%s,%s,%s)""", (uuid4(), self.store, kind, opens, closes, overnight),
            )
        at = self.start + timedelta(hours=7)  # 01:00 Saturday in the store's timezone.
        request = WaitlistRequest(store_id=self.store, party_size=2)
        self.assertIsNone(eligible_waitlist_day(self.conn, request.model_copy(update={"party_size": 5}), at))
        self.assertIsNone(eligible_waitlist_day(self.conn, request, at))
        block_id = uuid4()
        self.conn.execute(
            """INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
               VALUES (%s,%s,%s,%s,%s,'overnight waitlist test')""",
            (block_id, self.store, table, at, at + timedelta(hours=1)),
        )
        self.assertEqual(eligible_waitlist_day(self.conn, request, at), self.start.date())
        self.conn.execute("DELETE FROM seating_blocks WHERE id=%s", (block_id,))
        token = uuid4().hex
        self.conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                          (auth.digest(token), self.owner))
        client = self.enterContext(TestClient(app))
        client.cookies.set(auth.COOKIE, token)
        reservation_url = "/customer/me/reservations"
        floor_plan_url = f"/customer/stores/{self.store}/reservation-floor-plan"
        params = {"scheduled_start": at.isoformat(), "party_size": 2}
        floor_plan = client.get(floor_plan_url, params=params)
        self.assertEqual(floor_plan.status_code, 200, floor_plan.text)
        self.assertEqual(floor_plan.json()["id"], str(self.plan))
        self.assertTrue(floor_plan.json()["tables"][0]["is_available"])

        payload = {"store_id": str(self.store), "table_id": str(table), **params}
        for bad_time in (self.start + timedelta(hours=1, minutes=30), at + timedelta(minutes=10),
                         at + timedelta(minutes=30)):
            self.assertEqual(client.post(reservation_url, json={**payload, "scheduled_start": bad_time.isoformat()}).status_code, 409)
        result = client.post(reservation_url, json=payload)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["status"], "confirmed")
        event = self.conn.execute("SELECT event_type FROM reservation_events WHERE reservation_id=%s",
                                  (result.json()["id"],)).fetchone()
        self.assertEqual(event["event_type"], "reservation_created")
        self.conn.execute(
            "INSERT INTO operating_exceptions(id,store_id,service_date,is_closed) VALUES (%s,%s,%s,true)",
            (uuid4(), self.store, self.start.date()),
        )
        self.assertIsNone(eligible_waitlist_day(self.conn, request, at))

    def test_readonly_waitlist_hours_distinguish_break_closure_and_missing_schedule(self):
        from eatlog_api.domains.booking.waitlist_eligibility import _outside_hours, _next_opening
        from eatlog_api.domains.booking.booking_schedule import waitlist_schedule_decision
        at = self.start  # Friday 18:00 local
        request = WaitlistRequest(store_id=self.store, party_size=2)
        self.assertEqual(_outside_hours(self.conn, self.store, at), "SETUP_UNAVAILABLE")
        for weekday, kind, start, end in [(5, "open", "10:00", "20:00"),
                                          (4, "open", "17:00", "22:00"),
                                          (4, "break", "17:30", "19:00")]:
            self.conn.execute(
                """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,%s,%s,%s,%s,false)""", (uuid4(), self.store, weekday, kind, start, end))
            if weekday == 5:
                self.assertEqual(_outside_hours(self.conn, self.store, at), "NO_SCHEDULE_TODAY")
        self.assertEqual(waitlist_schedule_decision(self.conn, request, at), (None, "BREAK"))
        self.assertEqual(_next_opening(self.conn, self.store, at), at + timedelta(hours=1))
        after = at + timedelta(hours=5)
        self.assertEqual(_outside_hours(self.conn, self.store, after), "CLOSED")
        self.conn.execute("INSERT INTO operating_exceptions(id,store_id,service_date,is_closed) VALUES (%s,%s,%s,true)",
                          (uuid4(), self.store, at.date()))
        self.assertEqual(_outside_hours(self.conn, self.store, at), "TEMP_CLOSED")
        self.assertEqual(_next_opening(self.conn, self.store, at), at + timedelta(hours=16))

    def test_waitlist_button_preview_matches_policy_capacity_and_occupied_seat(self):
        table = self.add_table("Preview", 2, 4)
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))
        self.conn.execute(
            "UPDATE floor_plan_versions SET status='published',effective_from=now()-interval '1 day' WHERE id=%s",
            (self.plan,),
        )
        for weekday in range(7):
            self.conn.execute(
                """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,%s,'open','00:00','23:59',false)""",
                (uuid4(), self.store, weekday),
            )
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
            (auth.digest(token), self.owner),
        )
        client = self.enterContext(TestClient(app))
        client.cookies.set(auth.COOKIE, token)
        url = f"/customer/stores/{self.store}/waitlist-eligibility"
        detail_url = f"/customer/stores/{self.store}"

        self.conn.execute("UPDATE operating_policies SET waitlist_enabled=false WHERE id=%s", (self.policy,))
        self.assertFalse(client.get(detail_url).json()["waitlist_enabled"])
        self.assertEqual(client.get(url, params={"party_size": 2}).json()["reason"], "WAITLIST_DISABLED")

        self.conn.execute("UPDATE operating_policies SET waitlist_enabled=true WHERE id=%s", (self.policy,))
        self.assertTrue(client.get(detail_url).json()["waitlist_enabled"])
        def preview(size):
            response = client.get(url, params={"party_size": size})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["detail_code"]

        self.assertEqual(preview(2), "WALK_IN")
        self.assertEqual(preview(5), "PARTY_UNSUPPORTED")
        booking = self.add_reservation()
        self.conn.execute(
            """UPDATE reservations SET scheduled_start=now()+interval '75 minutes',
                       scheduled_end=now()+interval '135 minutes',reservation_setup_minutes=30,status='confirmed'
               WHERE id=%s""", (booking,))
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
               SELECT %s,store_id,%s,%s,id,scheduled_start,scheduled_end,'reserved'
               FROM reservations WHERE id=%s""", (uuid4(), table, self.plan, booking))
        self.assertEqual(preview(2), "SEAT_RESTRICTED")
        self.assertIn("예약 준비",client.get(url,params={"party_size":2}).json()["guidance"])
        self.conn.execute("UPDATE seat_allocations SET is_blocking=false WHERE reservation_id=%s", (booking,))
        self.assertEqual(preview(2), "WALK_IN")
        self.conn.execute(
            """INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
               VALUES (%s,%s,%s,now()+interval '10 minutes',now()+interval '1 hour','upcoming block')""",
            (uuid4(), self.store, table),
        )
        self.assertEqual(preview(2), "SEAT_RESTRICTED")
        self.assertEqual(client.get(url, params={"party_size": 2}).json()["reason"], "NOT_ELIGIBLE")
        self.assertEqual(client.get(url, params={"party_size": 5}).json()["reason"], "NOT_ELIGIBLE")

        self.conn.execute(
            """INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
               VALUES (%s,%s,%s,now()-interval '1 minute',now()+interval '1 hour','preview test')""",
            (uuid4(), self.store, table),
        )
        available = client.get(url, params={"party_size": 2})
        self.assertEqual(available.status_code, 200, available.text)
        self.assertEqual(available.headers["cache-control"], "no-store")
        self.assertEqual(available.json()["reason"], "AVAILABLE")
        self.assertTrue(available.json()["can_join"])
        self.assertEqual(available.json()["detail_code"], "AVAILABLE")
        self.assertEqual(client.get(url, params={"party_size": 5}).json()["reason"], "NOT_ELIGIBLE")

        self.conn.execute(
            """INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,
                   service_date,queue_number,party_size,status,registered_at)
               VALUES (%s,%s,%s,%s,current_date,1,2,'waiting',now())""",
            (uuid4(), self.store, self.owner, self.policy),
        )
        self.assertEqual(client.get(url, params={"party_size": 2}).json()["reason"], "ALREADY_WAITING")

        self.conn.execute("UPDATE stores SET is_published=false WHERE id=%s", (self.store,))
        self.assertEqual(client.get(url, params={"party_size": 2}).status_code, 404)

    def test_short_opening_and_missing_policy_are_not_walk_in_only(self):
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))
        client = self.enterContext(TestClient(app))
        url = f"/customer/stores/{self.store}"
        params = {"service_date": self.start.date().isoformat(), "party_size": 2}
        self.assertFalse(client.get(url).json()["reservation_policy_ready"])
        self.conn.execute("UPDATE operating_policies SET slot_minutes=30 WHERE id=%s", (self.policy,))
        self.conn.execute(
            """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
               VALUES (%s,%s,4,'open','18:00','18:30',false)""", (uuid4(), self.store),
        )
        self.assertTrue(client.get(url).json()["reservation_policy_ready"])
        self.assertEqual(client.get(url + "/reservation-slots", params=params).json()["unavailable_reason"], "no_slots")
        self.conn.execute("UPDATE operating_policies SET reservation_enabled=false WHERE id=%s", (self.policy,))
        detail = client.get(url).json()
        self.assertTrue(detail["reservation_policy_ready"])
        self.assertFalse(detail["reservation_enabled"])

    def test_reservation_slots_follow_settings_and_blocked_tables(self):
        table = self.add_table("A", 1, 4)
        self.conn.execute(
            "UPDATE floor_plan_versions SET status='published',effective_from=%s WHERE id=%s",
            (self.start - timedelta(days=1), self.plan),
        )
        self.conn.execute(
            "UPDATE operating_policies SET slot_minutes=30 WHERE id=%s", (self.policy,),
        )
        for kind, opens, closes in (("open", "18:00", "22:00"), ("break", "20:00", "21:00")):
            self.conn.execute(
                """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,4,%s,%s,%s,false)""",
                (uuid4(), self.store, kind, opens, closes),
            )
        reservation = self.add_reservation()
        self.add_allocation(self.conn, reservation, table)
        client = self.enterContext(TestClient(app))
        url = f"/customer/stores/{self.store}/reservation-slots"
        params = {"service_date": self.start.date().isoformat(), "party_size": 2}
        result = client.get(url, params=params)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["interval_minutes"], 30)
        self.assertEqual(result.json()["duration_minutes"], 60)
        slots = result.json()["slots"]
        self.assertIsNone(result.json()["unavailable_reason"])
        self.assertEqual([datetime.fromisoformat(slot["scheduled_start"]) for slot in slots], [
            self.start, self.start + timedelta(minutes=30), self.start + timedelta(hours=1),
            self.start + timedelta(hours=3),
        ])
        self.assertEqual([slot["available_table_count"] for slot in slots], [0, 0, 0, 1])
        oversized = client.get(url, params={**params, "party_size": 5})
        self.assertEqual(oversized.json()["unavailable_reason"], "no_tables")
        past = client.get(url, params={**params, "service_date": (self.start - timedelta(days=14)).date().isoformat()})
        self.assertEqual(past.json()["unavailable_reason"], "outside_hours")
        self.assertEqual([slot["available_table_count"] for slot in oversized.json()["slots"]], [0, 0, 0, 0])

        self.conn.execute(
            "INSERT INTO operating_exceptions(id,store_id,service_date,is_closed) VALUES (%s,%s,%s,true)",
            (uuid4(), self.store, self.start.date()),
        )
        self.assertEqual(client.get(url, params=params).json()["slots"], [])
        self.assertEqual(client.get(url, params=params).json()["unavailable_reason"], "closed")
        self.conn.execute("UPDATE operating_policies SET reservation_enabled=false WHERE id=%s", (self.policy,))
        self.assertEqual(client.get(url, params=params).status_code, 409)
        self.assertEqual(client.get(url, params=params).json()["error"]["code"], "RESERVATIONS_DISABLED")
        self.conn.execute("UPDATE stores SET is_published=false WHERE id=%s", (self.store,))
        self.assertEqual(client.get(url, params=params).status_code, 404)

    def test_past_reservation_write_is_rejected(self):
        table = self.add_table("A", 1, 4)
        past = self.start - timedelta(days=14)
        self.conn.execute(
            "UPDATE floor_plan_versions SET status='published',effective_from=%s WHERE id=%s",
            (past - timedelta(days=1), self.plan),
        )
        self.conn.execute("UPDATE operating_policies SET slot_minutes=30 WHERE id=%s", (self.policy,))
        self.conn.execute(
            """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
               VALUES (%s,%s,4,'open','18:00','22:00',false)""", (uuid4(), self.store),
        )
        request = ReservationRequest(store_id=self.store, table_id=table, scheduled_start=past, party_size=2)
        with self.assertRaises(HTTPException) as failure:
            store_reservation_application(
                account_id=self.owner, request=request, policy_id=self.policy, floor_plan_id=self.plan,
                confirmed_status="confirmed", allocation_status="allocated", event_type="reservation_created",
                validate_slot=lambda *_: None,
            )
        self.assertEqual(failure.exception.status_code, 409)
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
            (auth.digest(token), self.owner),
        )
        client = self.enterContext(TestClient(app))
        client.cookies.set(auth.COOKIE, token)
        result = client.post("/customer/me/reservations", json=request.model_dump(mode="json"))
        self.assertEqual(result.status_code, 409, result.text)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM reservations WHERE store_id=%s", (self.store,)).fetchone()["n"], 0)

    def test_http_writes_require_contract_and_apply_confirmed_transitions(self):
        first, second = self.add_table("A", 1, 4), self.add_table("B", 1, 4)
        token = uuid4().hex
        self.conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                          (auth.digest(token), self.owner))
        client = self.enterContext(TestClient(app))
        client.cookies.set(auth.COOKIE, token)
        reservations = "/customer/me/reservations"
        waiting = "/customer/me/waitlist"
        payload = {"store_id": str(self.store), "table_id": str(first),
                   "scheduled_start": self.start.isoformat(), "party_size": 2}
        with patch.dict(app.dependency_overrides, {get_booking_write_contract: BookingWriteContract}):
            unavailable = client.post(reservations, json=payload)
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.json()["error"]["code"], "BOOKING_WRITE_CONTRACT_MISSING")
        self.assertIn("reservation_created_event", unavailable.json()["error"]["message"])
        self.assertIn("allocated_status", unavailable.json()["error"]["message"])
        self.assertNotIn("waitlist_created_event", unavailable.json()["error"]["message"])
        contract = BookingWriteContract(
            reservation_created_event="test-create", reservation_changed_event="test-change",
            reservation_cancelled_event="test-cancel-reservation", waitlist_created_event="test-join",
            waitlist_cancelled_event="test-cancel-waitlist", allocated_status="test-held", released_status="test-released",
            resolve_target=lambda request, original: ReservationTarget(self.policy, self.plan, lambda *_: None),
            eligible_service_date=lambda *_: self.start.date(),
        )
        self.enterContext(patch.dict(app.dependency_overrides, {get_booking_write_contract: lambda: contract}))
        created = client.post(reservations, json=payload)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["status"], "confirmed")
        self.assertEqual(client.post(reservations, json=payload).status_code, 409)
        reservation_url = f"{reservations}/{created.json()['id']}"
        self.assertEqual(client.patch(reservation_url, json={**payload, "table_id": str(second)}).status_code, 200)
        expired = self.conn.execute("UPDATE reservations SET status='grace_expired' WHERE id=%s RETURNING id",
                                    (created.json()["id"],)).fetchone()
        self.assertIsNotNone(expired)
        self.assertEqual(client.patch(reservation_url, json=payload).status_code, 409)
        self.assertEqual(client.post(reservation_url + "/cancel").json()["status"], "cancelled")
        self.assertEqual(client.patch(reservation_url, json=payload).status_code, 409)

        waitlist_payload = {"store_id": str(self.store), "party_size": 2}
        joined = client.post(waiting, json=waitlist_payload)
        self.assertEqual(joined.status_code, 201, joined.text)
        self.assertEqual(joined.json()["status"], "waiting")
        self.assertEqual(client.post(waiting, json=waitlist_payload).status_code, 409)
        self.conn.execute("UPDATE waitlist_entries SET status='call_expired', is_active=false WHERE id=%s",
                          (joined.json()["id"],))
        newer = client.post(waiting, json=waitlist_payload)
        self.assertEqual(newer.status_code, 201, newer.text)
        cancel_only = BookingWriteContract(waitlist_cancelled_event="test-cancel-waitlist")
        with patch.dict(app.dependency_overrides, {get_booking_write_contract: lambda: cancel_only}):
            blocked = client.post(waiting, json=waitlist_payload)
            self.assertEqual(blocked.status_code, 503)
            self.assertIn("eligible_service_date", blocked.json()["error"]["message"])
            cancelled = client.post(f"{waiting}/{newer.json()['id']}/cancel")
            self.assertEqual(cancelled.status_code, 200, cancelled.text)
            self.assertEqual(cancelled.json()["status"], "cancelled")

    def test_concurrent_http_waitlist_requests_save_one_active_entry(self):
        schema = "customer_write_test_" + uuid4().hex
        identifier = sql.Identifier(schema)
        with psycopg.connect(self.dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
            self.addCleanup(admin_cleanup, self.dsn, schema)
        options = f"-c search_path={schema},public"

        def connect():
            return psycopg.connect(self.dsn, options=options, row_factory=dict_row)

        store, account, policy, plan, table = (uuid4() for _ in range(5))
        token = uuid4().hex
        with connect() as conn:
            migrations = Path(__file__).resolve().parents[2] / "database" / "migrations"
            for migration in sorted(migrations.glob("[0-9]*.sql")):
                conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Test','Test','UTC','active')", (store,))
            conn.execute("INSERT INTO accounts(id,display_name,status,preferred_mode) VALUES (%s,'Test','active','customer')", (account,))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                         (auth.digest(token), account))
            conn.execute(
                """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                       confirmation_mode,booking_unit,effective_from,occupancy_minutes)
                   VALUES (%s,%s,1,true,true,'test-mode','table',now(),60)""", (policy, store),
            )
            conn.execute(
                "INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height) VALUES (%s,%s,1,'test',100,100)",
                (plan, store),
            )
            conn.execute(
                "INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity) VALUES (%s,%s,'table','A',1,4)",
                (table, store),
            )
            conn.execute(
                """INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
                   VALUES (%s,%s,%s,%s,0,0,10,10,0,'test')""", (uuid4(), store, plan, table),
            )
        contract = BookingWriteContract(
            reservation_created_event="test-create", reservation_changed_event="test-change",
            reservation_cancelled_event="test-cancel", waitlist_created_event="test-join",
            waitlist_cancelled_event="test-cancel", allocated_status="test-held", released_status="test-released",
            resolve_target=lambda *_: ReservationTarget(policy, plan, lambda *_: None),
            eligible_service_date=lambda *_: self.start.date(),
        )
        barrier = Barrier(2)

        def send(url, payload):
            with TestClient(app) as client:
                client.cookies.set(auth.COOKIE, token)
                barrier.wait(timeout=5)
                return client.post(url, json=payload).status_code

        with patch.object(auth, "connection", side_effect=connect), patch.dict(
            app.dependency_overrides, {get_booking_write_contract: lambda: contract},
        ), ThreadPoolExecutor(max_workers=2) as pool:
            waitlist = {"store_id": str(store), "party_size": 2}
            booking = {**waitlist, "table_id": str(table), "scheduled_start": self.start.isoformat()}
            self.assertCountEqual(pool.map(lambda _: send("/customer/me/waitlist", waitlist), range(2)), [201, 409])
            self.assertCountEqual(pool.map(lambda _: send("/customer/me/reservations", booking), range(2)), [201, 409])
        with connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_entries WHERE is_active").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM waitlist_events").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE is_blocking").fetchone()["n"], 1)

    def test_floor_plan_applies_capacity_occupancy_and_blocked_windows(self):
        free = self.add_table("Free", 2, 4)
        small = self.add_table("Small", 1, 1)
        large = self.add_table("Large", 3, 6)
        occupied = self.add_table("Occupied", 1, 4)
        blocked = self.add_table("Blocked", 1, 4)
        self.add_allocation(self.conn, self.add_reservation(), occupied)
        self.conn.execute(
            "INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason) VALUES (%s,%s,%s,%s,%s,'test')",
            (uuid4(), self.store, blocked, self.start, self.end),
        )
        plan = load_registered_floor_plan(self.conn, store_id=self.store, floor_plan_id=self.plan,
                                          starts_at=self.start, ends_at=self.end, party_size=2)
        self.assertEqual({table.table_id for table in plan.tables if table.is_available}, {free})
        self.assertEqual({table.table_id for table in plan.tables}, {free, small, large, occupied, blocked})
        next_plan = load_registered_floor_plan(self.conn, store_id=self.store, floor_plan_id=self.plan,
                                               starts_at=self.end, ends_at=self.end + timedelta(hours=1), party_size=2)
        self.assertEqual({table.table_id for table in next_plan.tables if table.is_available}, {free, occupied, blocked})

    def test_conflicting_allocation_rolls_back_the_whole_write(self):
        table = self.add_table("A", 1, 4)
        self.add_allocation(self.conn, self.add_reservation(), table)
        with self.assertRaises(HTTPException) as conflict:
            with customer_booking_transaction(self.store) as conn:
                attempted = self.add_reservation()
                self.add_allocation(conn, attempted, table)
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertIsNone(self.conn.execute("SELECT id FROM reservations WHERE id = %s", (attempted,)).fetchone())

    def test_reservation_application_saves_policy_seat_and_supplied_codes(self):
        table = self.add_table("A", 1, 4)
        request = ReservationRequest(store_id=self.store, table_id=table, scheduled_start=self.start, party_size=2)

        def validate_slot(conn, selection, ends_at):
            self.assertIs(conn, self.conn)
            self.assertEqual(selection, request)
            self.assertEqual(ends_at, self.end)

        params = dict(request=request, policy_id=self.policy, floor_plan_id=self.plan,
                      confirmed_status="test-confirmed", allocation_status="test-held", event_type="test-booked",
                      validate_slot=validate_slot)
        reservation = store_reservation_application(account_id=self.owner, **params)
        row = self.conn.execute(
            """SELECT r.policy_id, r.booked_by_account_id, r.scheduled_end, r.status,
                      a.resource_id, a.status AS allocation_status, e.event_type, e.from_status, e.to_status
               FROM reservations r JOIN seat_allocations a ON a.reservation_id = r.id
               JOIN reservation_events e ON e.reservation_id = r.id WHERE r.id = %s""", (reservation,),
        ).fetchone()
        self.assertEqual(row, {"policy_id": self.policy, "booked_by_account_id": self.owner,
                              "scheduled_end": self.end, "status": "test-confirmed", "resource_id": table,
                              "allocation_status": "test-held", "event_type": "test-booked",
                              "from_status": None, "to_status": "test-confirmed"})
        with self.assertRaises(HTTPException) as conflict:
            store_reservation_application(account_id=self.other, **params)
        self.assertEqual(conflict.exception.status_code, 409)
        params.update(request=request.model_copy(update={"scheduled_start": self.end + timedelta(minutes=30)}), event_type="x" * 121,
                      validate_slot=lambda conn, selection, ends_at: None)
        with self.assertRaises(psycopg.errors.StringDataRightTruncation):
            store_reservation_application(account_id=self.other, **params)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM reservations WHERE store_id = %s",
                                           (self.store,)).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE store_id = %s",
                                           (self.store,)).fetchone()["n"], 1)

    def test_grace_longer_than_occupancy_keeps_seat_blocked_until_grace_deadline(self):
        table = self.add_table("A", 1, 4)
        self.conn.execute("UPDATE operating_policies SET no_show_grace_minutes=90 WHERE id=%s", (self.policy,))
        request = ReservationRequest(store_id=self.store, table_id=table, scheduled_start=self.start, party_size=2)
        reservation = store_reservation_application(
            account_id=self.owner, request=request, policy_id=self.policy, floor_plan_id=self.plan,
            confirmed_status="confirmed", allocation_status="allocated", event_type="reservation_created",
            validate_slot=lambda *_: None,
        )
        row = self.conn.execute(
            "SELECT r.scheduled_end,a.ends_at FROM reservations r JOIN seat_allocations a ON a.reservation_id=r.id WHERE r.id=%s",
            (reservation,),
        ).fetchone()
        self.assertEqual(row["scheduled_end"], self.end)
        self.assertEqual(row["ends_at"], self.start + timedelta(minutes=90))
        later = request.model_copy(update={"scheduled_start": self.start + timedelta(minutes=70)})
        with self.assertRaises(HTTPException) as conflict:
            store_reservation_application(
                account_id=self.other, request=later, policy_id=self.policy, floor_plan_id=self.plan,
                confirmed_status="confirmed", allocation_status="allocated", event_type="reservation_created",
                validate_slot=lambda *_: None,
            )
        self.assertEqual(conflict.exception.status_code, 409)

    def test_waitlist_application_saves_supplied_codes_and_serializes_queue_number(self):
        request = WaitlistRequest(store_id=self.store, party_size=2)

        def eligible_day(conn, payload, requested_at):
            self.assertIs(conn, self.conn)
            self.assertEqual(payload, request)
            self.assertIsNotNone(requested_at.utcoffset())
            return self.start.date()

        params = dict(request=request, policy_id=self.policy, waiting_status="test-waiting",
                      event_type="test-joined", eligible_service_date=eligible_day)
        first = store_waitlist_application(account_id=self.owner, **params)
        with self.assertRaises(HTTPException) as conflict:
            store_waitlist_application(account_id=self.owner, **params)
        self.assertEqual(conflict.exception.status_code, 409)
        second = store_waitlist_application(account_id=self.other, **params)
        rows = self.conn.execute(
            """SELECT w.id,w.queue_number,w.policy_id,w.service_date,w.is_active,w.status,e.event_type,e.from_status,e.to_status
               FROM waitlist_entries w JOIN waitlist_events e ON e.waitlist_entry_id=w.id
               WHERE w.store_id=%s ORDER BY w.queue_number""", (self.store,),
        ).fetchall()
        self.assertEqual([(row["id"], row["queue_number"]) for row in rows], [(first, 1), (second, 2)])
        for row in rows:
            self.assertEqual(row["policy_id"], self.policy)
            self.assertEqual(row["service_date"], self.start.date())
            self.assertTrue(row["is_active"])
            self.assertEqual((row["status"], row["from_status"], row["to_status"], row["event_type"]),
                             ("test-waiting", None, "test-waiting", "test-joined"))

    def test_cancellation_releases_allocation_and_does_not_duplicate_event(self):
        reservation = self.add_reservation()
        self.add_allocation(self.conn, reservation, self.add_table("A", 1, 4))
        params = dict(store_id=self.store, reservation_id=reservation, allowed_statuses=frozenset({"test-booked"}),
                      cancelled_status="test-cancelled", released_status="test-released", event_type="test-cancel")
        with self.assertRaises(HTTPException) as unauthorized:
            store_reservation_cancellation(account_id=self.other, **params)
        self.assertEqual(unauthorized.exception.status_code, 404)
        for _ in range(2):
            store_reservation_cancellation(account_id=self.owner, **params)
        allocation = self.conn.execute(
            "SELECT is_blocking, released_at FROM seat_allocations WHERE reservation_id = %s", (reservation,),
        ).fetchone()
        self.assertFalse(allocation["is_blocking"])
        self.assertIsNotNone(allocation["released_at"])
        event = self.conn.execute("SELECT count(*) AS count FROM reservation_events WHERE reservation_id = %s",
                                  (reservation,)).fetchone()
        self.assertEqual(event["count"], 1)

    def test_reservation_change_keeps_original_allocation_on_conflict(self):
        original = self.add_table("Original", 1, 4)
        occupied = self.add_table("Occupied", 1, 4)
        free = self.add_table("Free", 1, 4)
        reservation = self.add_reservation()
        self.add_allocation(self.conn, reservation, original)
        self.add_allocation(self.conn, self.add_reservation(), occupied)
        params = dict(store_id=self.store, account_id=self.owner, reservation_id=reservation, floor_plan_id=self.plan,
                      allowed_statuses=frozenset({"test-booked"}), released_status="test-released", event_type="test-change")
        with self.assertRaises(HTTPException) as conflict:
            store_reservation_change(selection=TableSelection(table_id=occupied, scheduled_start=self.start, party_size=2), **params)
        self.assertEqual(conflict.exception.status_code, 409)
        query = "SELECT resource_id FROM seat_allocations WHERE reservation_id = %s AND is_blocking"
        self.assertEqual(self.conn.execute(query, (reservation,)).fetchone()["resource_id"], original)

        store_reservation_change(selection=TableSelection(table_id=free, scheduled_start=self.start, party_size=3), **params)
        self.assertEqual(self.conn.execute(query, (reservation,)).fetchone()["resource_id"], free)
        row = self.conn.execute("SELECT policy_id, party_size, status FROM reservations WHERE id = %s", (reservation,)).fetchone()
        self.assertEqual(row, {"policy_id": self.policy, "party_size": 3, "status": "test-booked"})

    def test_waitlist_cancellation_turns_off_active_flag_and_checks_duplicate(self):
        def insert_entry(entry_id, number):
            self.conn.execute(
                """INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                       queue_number,party_size,status,registered_at)
                   VALUES (%s,%s,%s,%s,current_date,%s,2,'test-queued',now())""",
                (entry_id, self.store, self.owner, self.policy, number),
            )

        entry = uuid4()
        insert_entry(entry, 1)
        with self.assertRaises(HTTPException) as conflict:
            with customer_booking_transaction(self.store):
                insert_entry(uuid4(), 2)
        self.assertEqual(conflict.exception.status_code, 409)
        for _ in range(2):
            store_waitlist_cancellation(store_id=self.store, account_id=self.owner, entry_id=entry,
                                        allowed_statuses=frozenset({"test-queued"}),
                                        cancelled_status="test-cancelled", event_type="test-cancel")
        self.assertFalse(self.conn.execute("SELECT is_active FROM waitlist_entries WHERE id = %s", (entry,)).fetchone()["is_active"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS count FROM waitlist_events WHERE waitlist_entry_id = %s",
                                           (entry,)).fetchone()["count"], 1)
        insert_entry(uuid4(), 2)
