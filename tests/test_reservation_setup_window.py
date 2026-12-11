"""Reservation setup protection and early arrival against a rolled-back test DB."""

import unittest
from datetime import timedelta
from uuid import uuid4

from eatlog_api.domains.booking.booking_storage import (
    load_registered_floor_plan, reservation_setup_reached,
)
from tests import test_store_waitlist_calls as fixture


class ReservationSetupWindowTests(unittest.TestCase):
    def setUp(self):
        fixture.StoreWaitlistCallTests.setUp(self)
        self.conn.execute(
            "UPDATE operating_policies SET reservation_setup_minutes=30,no_show_grace_minutes=10 WHERE id=%s", (self.policy,),
        )

    def reserve(self, *, minutes_from_now: int):
        reservation, allocation, arrival = uuid4(), uuid4(), uuid4()
        starts_at = self.now + timedelta(minutes=minutes_from_now)
        self.conn.execute(
            """INSERT INTO reservations
                 (id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,
                  scheduled_end,status,reservation_setup_minutes)
               VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed',30)""",
            (reservation, self.store, self.customer, self.policy,
             starts_at, starts_at + timedelta(minutes=30)),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations
                 (id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (allocation, self.store, self.table, self.plan, reservation,
             starts_at - timedelta(minutes=30), starts_at + timedelta(minutes=30)),
        )
        self.conn.execute(
            """INSERT INTO pos_arrivals(id,store_id,kind,business_date,party_size,registered_at,reservation_id)
               VALUES (%s,%s,'reservation',%s,2,%s,%s)""",
            (arrival, self.store, self.now.date(), self.now, reservation),
        )
        return reservation, allocation, arrival

    def test_free_table_allows_early_admission_and_uses_same_visit(self):
        reservation, allocation, arrival = self.reserve(minutes_from_now=90)
        tables = self.client.get(f"/stores/{self.store}/visits/tables")
        self.assertEqual(tables.status_code, 200, tables.text)
        self.assertFalse(tables.json()[0]["is_blocked"])
        self.assertIsNotNone(tables.json()[0]["next_reservation_at"])
        queue = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertTrue(next(row for row in queue.json() if row["arrival_id"] == str(arrival))["can_call"])

        admitted = self.client.post(f"/stores/{self.store}/reservations/{reservation}/admit", json={})
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertEqual(admitted.json()["status"], "admitted")
        seat = self.conn.execute(
            "SELECT visit_id,starts_at FROM seat_allocations WHERE id=%s", (allocation,),
        ).fetchone()
        self.assertEqual(str(seat["visit_id"]), admitted.json()["visit_id"])
        self.assertLess(seat["starts_at"], self.now + timedelta(minutes=1))

    def test_occupied_early_arrival_waits_until_setup_and_has_no_visit(self):
        visit = uuid4()
        self.conn.execute(
            """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,2,'walk_in',%s,'arrived')""",
            (visit, self.store, self.now),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations
                 (id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,occupied_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'occupied')""",
            (uuid4(), self.store, self.table, self.plan, visit,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=15), self.now),
        )
        reservation, _, arrival = self.reserve(minutes_from_now=90)
        path = f"/stores/{self.store}/reservations/{reservation}/admit"
        first = self.client.post(path, json={})
        self.assertEqual(first.status_code, 409, first.text)
        marked = self.conn.execute(
            "SELECT early_occupied_at FROM pos_arrivals WHERE id=%s", (arrival,),
        ).fetchone()
        self.assertIsNotNone(marked["early_occupied_at"])
        self.conn.execute(
            "UPDATE seat_allocations SET is_blocking=false,status='released' WHERE visit_id=%s", (visit,),
        )
        second = self.client.post(path, json={})
        self.assertEqual(second.status_code, 409, second.text)
        self.assertIsNone(self.conn.execute(
            "SELECT id FROM visits WHERE reservation_id=%s", (reservation,),
        ).fetchone())

    def test_pos_calls_and_admits_early_when_booked_table_is_free(self):
        reservation, _, arrival = self.reserve(minutes_from_now=90)
        base = f"/stores/{self.store}/visits/arrivals/{arrival}"
        called = self.client.post(base + "/call", json={"table_id": str(self.table)})
        self.assertEqual(called.status_code, 200, called.text)
        self.assertFalse(called.json().get("deferred", False))
        admitted = self.client.post(base + "/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertIsNotNone(admitted.json()["visit_id"])
        self.assertEqual(self.conn.execute(
            "SELECT status FROM reservations WHERE id=%s", (reservation,),
        ).fetchone()["status"], "admitted")

    def test_pos_records_occupied_early_arrival_without_calling_customer(self):
        live_visit = uuid4()
        self.conn.execute(
            """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,2,'walk_in',%s,'arrived')""", (live_visit, self.store, self.now),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations
                 (id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,occupied_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'occupied')""",
            (uuid4(), self.store, self.table, self.plan, live_visit,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=15), self.now),
        )
        _, _, arrival = self.reserve(minutes_from_now=90)
        called = self.client.post(
            f"/stores/{self.store}/visits/arrivals/{arrival}/call",
            json={"table_id": str(self.table)},
        )
        self.assertEqual(called.status_code, 200, called.text)
        self.assertTrue(called.json()["deferred"])
        row = self.conn.execute(
            "SELECT called_at,early_occupied_at FROM pos_arrivals WHERE id=%s", (arrival,),
        ).fetchone()
        self.assertIsNone(row["called_at"])
        self.assertIsNotNone(row["early_occupied_at"])
        queue = self.client.get(f"/stores/{self.store}/visits/arrivals")
        self.assertFalse(next(item for item in queue.json() if item["arrival_id"] == str(arrival))["can_call"])

    def test_future_reservation_blocks_walk_in_when_stay_reaches_setup(self):
        self.reserve(minutes_from_now=45)
        tables = self.client.get(f"/stores/{self.store}/visits/tables")
        self.assertEqual(tables.status_code, 200, tables.text)
        self.assertEqual(tables.json()[0]["pos_state"], "reserved")
        self.assertTrue(tables.json()[0]["is_blocked"])
        walk_in = self.client.post(f"/stores/{self.store}/visits/walk-in", json={
            "source_key": str(uuid4()), "table_id": str(self.table), "party_size": 2,
        })
        self.assertEqual(walk_in.status_code, 409, walk_in.text)

    def test_new_seating_cutoff_is_inclusive_at_exact_setup_boundary(self):
        self.reserve(minutes_from_now=90)
        setup_starts = self.now + timedelta(minutes=60)
        self.assertFalse(reservation_setup_reached(
            self.conn, store_id=self.store, table_id=self.table, now=self.now,
            expected_end=setup_starts - timedelta(microseconds=1),
        ))
        self.assertTrue(reservation_setup_reached(
            self.conn, store_id=self.store, table_id=self.table, now=self.now,
            expected_end=setup_starts,
        ))

    def test_walk_in_can_use_table_before_expected_stay_reaches_setup(self):
        self.reserve(minutes_from_now=90)
        walk_in = self.client.post(f"/stores/{self.store}/visits/walk-in", json={
            "source_key": str(uuid4()), "table_id": str(self.table), "party_size": 2,
        })
        self.assertEqual(walk_in.status_code, 201, walk_in.text)
        seat = self.conn.execute(
            "SELECT ends_at FROM seat_allocations WHERE visit_id=%s", (walk_in.json()["visit_id"],),
        ).fetchone()
        self.assertLess(seat["ends_at"], self.now + timedelta(minutes=60))

    def test_overstaying_live_visit_blocks_future_booking_until_departure(self):
        visit = uuid4()
        self.conn.execute(
            """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,2,'walk_in',%s,'arrived')""",
            (visit, self.store, self.now - timedelta(hours=1)),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations
                 (id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,occupied_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'occupied')""",
            (uuid4(), self.store, self.table, self.plan, visit,
             self.now - timedelta(hours=1), self.now - timedelta(minutes=30),
             self.now - timedelta(hours=1)),
        )
        plan = load_registered_floor_plan(
            self.conn, store_id=self.store, floor_plan_id=self.plan,
            starts_at=self.now + timedelta(hours=1),
            ends_at=self.now + timedelta(hours=2), party_size=2,
        )
        self.assertFalse(plan.tables[0].is_available)

    def test_store_can_publish_selected_setup_minutes(self):
        path = f"/stores/{self.store}/settings/policies"
        body = {
            "request_key": str(uuid4()), "activation": "now",
            "reservation_enabled": True, "waitlist_enabled": True,
            "confirmation_mode": "instant", "booking_unit": "table",
            "slot_minutes": 15, "occupancy_minutes": 30,
            "reservation_setup_minutes": 15,
            "no_show_grace_minutes": 10, "waitlist_call_grace_minutes": 10,
        }
        published = self.client.post(path, json=body)
        self.assertEqual(published.status_code, 201, published.text)
        self.assertEqual(published.json()["current_policy"]["reservation_setup_minutes"], 15)
        self.assertEqual(self.client.post(path, json={**body, "request_key": str(uuid4()),
                                          "reservation_setup_minutes": 20}).status_code, 422)
