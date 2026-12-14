"""M04 store reservation arrival writes against a rolled-back local PostgreSQL fixture."""

import os
import json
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

    def test_app_reservation_appears_in_store_queue_before_pos_visit(self):
        reservation_id, _ = self.add_reservation(minutes_late=-30)
        result = self.client.get(f"/stores/{self.store}/reservations")
        self.assertEqual(result.status_code, 200, result.text)
        row = next(item for item in result.json() if item["reservation_id"] == str(reservation_id))
        self.assertEqual(row["booked_by_account_id"], str(self.customer))
        self.assertEqual(row["table_id"], str(self.table))
        self.assertIsNone(row["visit_id"])
        self.assertIsNotNone(row["grace_deadline"])

    def test_customer_api_booking_is_visible_to_store_without_pos_visit(self):
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))
        self.conn.execute(
            "UPDATE operating_policies SET slot_minutes=15,no_show_grace_minutes=10 WHERE id=%s",
            (self.policy,),
        )
        self.sign_in(self.customer)
        booked = self.client.post("/customer/me/reservations", json={
            "store_id": str(self.store), "table_id": str(self.table),
            "scheduled_start": (self.now + timedelta(minutes=30)).isoformat(), "party_size": 2,
        })
        self.assertEqual(booked.status_code, 201, booked.text)
        reservation_id = booked.json()["id"]
        self.sign_in(self.owner)
        queue = self.client.get(f"/stores/{self.store}/reservations")
        self.assertEqual(queue.status_code, 200, queue.text)
        item = next(row for row in queue.json() if row["reservation_id"] == reservation_id)
        self.assertEqual(item["booked_by_account_id"], str(self.customer))
        self.assertIsNone(item["visit_id"])
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visits WHERE reservation_id=%s", (reservation_id,),
        ).fetchone()["n"], 0)

    def test_phone_reservation_retry_keeps_one_booking_without_fake_customer(self):
        self.conn.execute("UPDATE operating_policies SET slot_minutes=15 WHERE id=%s", (self.policy,))
        key = str(uuid4())
        body = {"request_key": key, "contact_name": "전화 고객", "contact_phone": "010-1234-5678",
                "table_id": str(self.table), "scheduled_start": (self.now + timedelta(minutes=30)).isoformat(),
                "party_size": 2}
        first = self.client.post(f"/stores/{self.store}/reservations", json=body)
        self.assertEqual(first.status_code, 201, first.text)
        second = self.client.post(f"/stores/{self.store}/reservations", json=body)
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(first.json()["reservation_id"], second.json()["reservation_id"])
        stored = self.conn.execute(
            "SELECT booked_by_account_id,store_customer_id,contact_name_snapshot FROM reservations WHERE id=%s",
            (first.json()["reservation_id"],),
        ).fetchone()
        self.assertIsNone(stored["booked_by_account_id"])
        self.assertIsNone(stored["store_customer_id"])
        self.assertEqual(stored["contact_name_snapshot"], "전화 고객")
        changed = self.client.post(f"/stores/{self.store}/reservations", json={**body, "contact_name": "다른 사람"})
        self.assertEqual(changed.status_code, 409, changed.text)

    def test_phone_booking_of_existing_member_uses_membership_customer(self):
        self.enterContext(patch.dict(os.environ, {"EATLOG_PERSON_KEY_SECRET": "demo-secret-" * 4}))
        self.conn.execute("UPDATE operating_policies SET slot_minutes=15 WHERE id=%s", (self.policy,))
        registered = self.client.post(f"/stores/{self.store}/memberships", json={
            "name": "김동규", "phone": "010-1234-5678", "customer_confirmed": True,
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        customer_id = registered.json()["store_customer_id"]
        body = {"request_key": str(uuid4()), "contact_name": " 김동규 ",
                "contact_phone": "01012345678", "table_id": str(self.table),
                "scheduled_start": (self.now + timedelta(minutes=30)).isoformat(), "party_size": 2}
        booked = self.client.post(f"/stores/{self.store}/reservations", json=body)
        self.assertEqual(booked.status_code, 201, booked.text)
        reservation_id = booked.json()["reservation_id"]
        stored = self.conn.execute(
            "SELECT store_customer_id,booked_by_account_id FROM reservations WHERE id=%s", (reservation_id,),
        ).fetchone()
        self.assertEqual(str(stored["store_customer_id"]), customer_id)
        self.assertIsNone(stored["booked_by_account_id"])
        self.assertEqual(self.client.get(
            f"/stores/{self.store}/crm/phone-reservation-customers",
        ).json(), [])
        admitted = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(admitted.status_code, 200, admitted.text)
        linked = self.conn.execute(
            "SELECT store_customer_id FROM visit_customers WHERE visit_id=%s",
            (admitted.json()["visit_id"],),
        ).fetchone()
        self.assertEqual(str(linked["store_customer_id"]), customer_id)
        crm = self.client.get(f"/stores/{self.store}/crm/customers?identified_only=true")
        self.assertEqual(crm.status_code, 200, crm.text)
        self.assertEqual(next(row for row in crm.json() if row["id"] == customer_id)["visit_count"], 1)

    def test_same_phone_with_different_name_remains_unlinked_phone_booking(self):
        self.enterContext(patch.dict(os.environ, {"EATLOG_PERSON_KEY_SECRET": "demo-secret-" * 4}))
        self.conn.execute("UPDATE operating_policies SET slot_minutes=15 WHERE id=%s", (self.policy,))
        registered = self.client.post(f"/stores/{self.store}/memberships", json={
            "name": "김동규", "phone": "010-1234-5678", "customer_confirmed": True,
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        booked = self.client.post(f"/stores/{self.store}/reservations", json={
            "request_key": str(uuid4()), "contact_name": "김철수", "contact_phone": "01012345678",
            "table_id": str(self.table), "scheduled_start": (self.now + timedelta(minutes=30)).isoformat(),
            "party_size": 2,
        })
        self.assertEqual(booked.status_code, 201, booked.text)
        stored = self.conn.execute(
            "SELECT store_customer_id FROM reservations WHERE id=%s", (booked.json()["reservation_id"],),
        ).fetchone()
        self.assertIsNone(stored["store_customer_id"])
        phone_rows = self.client.get(f"/stores/{self.store}/crm/phone-reservation-customers")
        self.assertEqual(phone_rows.status_code, 200, phone_rows.text)
        self.assertEqual(phone_rows.json()[0]["display_name"], "김철수")

    def test_crm_groups_phone_bookings_without_linking_an_account(self):
        first, second, other_name, app_booking, visit = (uuid4() for _ in range(5))
        for booking_id, name, phone, account_id, status in (
            (first, "김철수", "010-1234-5678", None, "admitted"),
            (second, " 김철수 ", "01012345678", None, "confirmed"),
            (other_name, "김영희", "010-1234-5678", None, "confirmed"),
            (app_booking, "김철수", "010-1234-5678", self.customer, "confirmed"),
        ):
            self.conn.execute(
                """INSERT INTO reservations(id,store_id,policy_id,booked_by_account_id,party_size,
                       scheduled_start,scheduled_end,contact_name_snapshot,contact_phone_snapshot,status)
                   VALUES (%s,%s,%s,%s,2,%s,%s,%s,%s,%s)""",
                (booking_id, self.store, self.policy, account_id, self.now - timedelta(minutes=1),
                 self.now + timedelta(minutes=30), name, phone, status),
            )
        self.conn.execute(
            """INSERT INTO visits(id,store_id,reservation_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,%s,2,'reservation',%s,'arrived')""",
            (visit, self.store, first, self.now),
        )
        response = self.client.get(f"/stores/{self.store}/crm/phone-reservation-customers")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()), 2)
        customer = next(row for row in response.json() if row["display_name"] == "김철수")
        self.assertEqual(customer["phone"], "01012345678")
        self.assertEqual(int(customer["reservation_count"]), 2)
        self.assertEqual(int(customer["visit_count"]), 1)
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/anonymous-visits").json(), [])
        self.assertEqual(self.client.get(f"/stores/{self.other_store}/crm/phone-reservation-customers").status_code, 403)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM store_customers WHERE store_id=%s", (self.store,)).fetchone()["n"], 0)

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

    def test_store_cancel_releases_seat_and_preserves_single_event(self):
        reservation_id, allocation_id = self.add_reservation(minutes_late=-20)
        url = self.url(reservation_id, "cancel")
        first = self.client.post(url, json={"reason": "고객 요청"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["status"], "cancelled")
        second = self.client.post(url, json={"reason": "고객 요청"})
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM reservations WHERE id=%s", (reservation_id,),
        ).fetchone()["status"], "cancelled")
        self.assertFalse(self.conn.execute(
            "SELECT is_blocking FROM seat_allocations WHERE id=%s", (allocation_id,),
        ).fetchone()["is_blocking"])
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s AND event_type='reservation_cancelled_by_store'",
            (reservation_id,),
        ).fetchone()["n"], 1)

    def url(self, reservation_id, action, store_id=None):
        return f"/stores/{store_id or self.store}/reservations/{reservation_id}/{action}"

    def sign_in(self, account_id):
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(token), account_id, self.now + timedelta(hours=1)),
        )
        self.client.cookies.set(auth.COOKIE, token)

    def test_admission_connects_booker_to_customer_history_and_store_crm(self):
        reservation_id, _ = self.add_reservation(minutes_late=1)
        admitted = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(admitted.status_code, 200, admitted.text)
        visit_id = admitted.json()["visit_id"]
        linked = self.conn.execute(
            """SELECT vc.store_customer_id,vc.confirmed_by_account_id,
                      vc.account_id_at_confirmation,sc.current_account_id
               FROM visit_customers vc JOIN store_customers sc ON sc.id=vc.store_customer_id
               WHERE vc.visit_id=%s""", (visit_id,),
        ).fetchone()
        self.assertEqual(linked["confirmed_by_account_id"], self.owner)
        self.assertEqual(linked["account_id_at_confirmation"], self.customer)
        self.assertEqual(linked["current_account_id"], self.customer)
        self.assertEqual(self.client.post(self.url(reservation_id, "admit"), json={}).json()["visit_id"], visit_id)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visit_customers WHERE visit_id=%s", (visit_id,),
        ).fetchone()["n"], 1)
        order_id = uuid4()
        self.conn.execute(
            """INSERT INTO sales_orders(id,store_id,visit_id,origin,ordered_at,status,currency,
                      gross_amount,discount_amount,net_amount)
               VALUES (%s,%s,%s,'virtual_pos',%s,'placed','KRW',10000,0,10000)""",
            (order_id, self.store, visit_id, self.now),
        )
        self.conn.execute(
            """INSERT INTO payments(id,store_id,order_id,amount,currency,method_code,status,paid_at)
               VALUES (%s,%s,%s,4000,'KRW','cash','paid',%s)""",
            (uuid4(), self.store, order_id, self.now),
        )
        crm = self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}")
        self.assertEqual(crm.status_code, 200, crm.text)
        self.assertEqual(crm.json()["visit"]["id"], visit_id)
        self.assertEqual(crm.json()["customers"][0]["store_customer_id"], str(linked["store_customer_id"]))
        self.assertEqual(crm.json()["orders"][0]["paid_amount"], "4000.00")
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/visits").json()[0]["id"], visit_id)
        self.sign_in(self.customer)
        history = self.client.get("/customer/me/visits")
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual([v["id"] for v in history.json()], [visit_id])
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}").status_code, 403)

    def test_conflicting_reservation_customer_rolls_back_visit(self):
        reservation_id, _ = self.add_reservation(minutes_late=1)
        wrong_customer = uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'active')",
            (wrong_customer, self.store, self.owner),
        )
        self.conn.execute("UPDATE reservations SET store_customer_id=%s WHERE id=%s", (wrong_customer, reservation_id))
        result = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(result.status_code, 409, result.text)
        self.assertEqual(result.json()["error"]["code"], "RESERVATION_CUSTOMER_IDENTITY_CONFLICT")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visits WHERE reservation_id=%s", (reservation_id,),
        ).fetchone()["n"], 0)

    def test_admission_reuses_an_existing_matching_store_customer(self):
        reservation_id, _ = self.add_reservation(minutes_late=1)
        customer_id = uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'active')",
            (customer_id, self.store, self.customer),
        )
        result = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(result.status_code, 200, result.text)
        linked = self.conn.execute(
            "SELECT store_customer_id FROM visit_customers WHERE visit_id=%s", (result.json()["visit_id"],),
        ).fetchone()
        self.assertEqual(linked["store_customer_id"], customer_id)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM store_customers WHERE store_id=%s AND current_account_id=%s",
            (self.store, self.customer),
        ).fetchone()["n"], 1)

    def test_booking_to_departure_keeps_one_visit_and_split_payment_history(self):
        reservation_id, _ = self.add_reservation(minutes_late=1)
        admitted = self.client.post(self.url(reservation_id, "admit"), json={})
        self.assertEqual(admitted.status_code, 200, admitted.text)
        visit_id = admitted.json()["visit_id"]
        participant = self.conn.execute(
            "SELECT id FROM visit_customers WHERE visit_id=%s", (visit_id,),
        ).fetchone()["id"]
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}").json()
                         ["visit"]["id"], visit_id)
        menu = uuid4()
        self.conn.execute(
            """INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active)
               VALUES (%s,%s,'예약 식사',10000,'KRW',true)""", (menu, self.store),
        )
        order_url = f"/stores/{self.store}/visits/{visit_id}/orders"
        created = self.client.post(
            order_url, json={"source_key": "booking-order",
                             "items": [{"menu_item_id": str(menu), "quantity": 2}]},
        )
        self.assertEqual(created.status_code, 201, created.text)
        order_id = created.json()["order_id"]
        edited = self.client.patch(
            f"{order_url}/{order_id}",
            json={"source_key": "booking-edit", "items": [{"menu_item_id": str(menu), "quantity": 1}]},
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["net_amount"], "10000.00")
        pay_url = f"{order_url}/{order_id}/payments"
        first = self.client.post(pay_url, json={"source_key": "booking-pay-one", "amount": "6000.00",
                                                "method_code": "card", "visit_customer_id": str(participant)})
        self.assertEqual(first.status_code, 201, first.text)
        second = self.client.post(pay_url, json={"source_key": "booking-pay-two", "amount": "4000.00",
                                                 "method_code": "cash"})
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(self.client.post(pay_url, json={"source_key": "booking-pay-one", "amount": "6000.00",
                                                         "method_code": "card", "visit_customer_id": str(participant)})
                         .json()["payment_id"], first.json()["payment_id"])
        self.assertEqual(self.client.patch(
            f"{order_url}/{order_id}", json={"source_key": "late-edit",
                                            "items": [{"menu_item_id": str(menu), "quantity": 2}]},
        ).json()["error"]["code"], "ORDER_CHANGE_NOT_ALLOWED")
        crm = self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}")
        self.assertEqual(crm.status_code, 200, crm.text)
        self.assertEqual(crm.json()["payment_totals_by_currency"][0]["paid_amount"], "10000.00")
        self.assertEqual(crm.json()["payment_totals_by_currency"][0]["attributed_amount"], "6000.00")
        self.assertEqual(crm.json()["payment_totals_by_currency"][0]["unattributed_amount"], "4000.00")
        self.sign_in(self.customer)
        own = self.client.get("/customer/me/visits")
        self.assertEqual([row["id"] for row in own.json()], [visit_id])
        self.assertEqual(own.json()[0]["personal_payments"], [{"currency": "KRW", "amount": "6000.00"}])
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}").status_code, 403)
        self.sign_in(self.owner)
        departed = self.client.post(f"/stores/{self.store}/visits/{visit_id}/depart")
        self.assertEqual(departed.status_code, 200, departed.text)
        self.assertEqual(departed.json()["status"], "completed")
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}").json()
                         ["visit"]["status"], "completed")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visits WHERE reservation_id=%s", (reservation_id,),
        ).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM seat_allocations WHERE visit_id=%s AND is_blocking", (visit_id,),
        ).fetchone()["n"], 0)

    def test_crm_customer_notes_require_explicit_store_permissions(self):
        reservation_id, _ = self.add_reservation(minutes_late=1)
        visit_id = self.client.post(self.url(reservation_id, "admit"), json={}).json()["visit_id"]
        customer_id = self.conn.execute(
            "SELECT store_customer_id FROM visit_customers WHERE visit_id=%s", (visit_id,),
        ).fetchone()["store_customer_id"]
        base = f"/stores/{self.store}/crm/customers/{customer_id}"
        self.assertEqual(self.client.get(base).json()["visits"][0]["id"], visit_id)
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/customers").json()[0]["id"], str(customer_id))
        created = self.client.post(f"{base}/notes", json={"body": " 예약 확인 "})
        self.assertEqual(created.status_code, 201, created.text)
        note_id = created.json()["id"]
        self.assertEqual(created.json()["body"], "예약 확인")
        self.assertEqual(self.client.get(f"{base}/notes").json()[0]["id"], note_id)
        self.assertEqual(self.client.get(f"/stores/{self.other_store}/crm/customers/{customer_id}").status_code, 403)
        self.conn.execute(
            "INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
            (uuid4(), self.other_store, self.owner),
        )
        self.assertEqual(self.client.get(f"/stores/{self.other_store}/crm/customers/{customer_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/customers/{uuid4()}").status_code, 404)

        staff = uuid4()
        self.conn.execute(
            "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Staff')", (staff,),
        )
        self.conn.execute(
            """INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
               VALUES (%s,%s,%s,'hall','active',%s::jsonb)""",
            (uuid4(), self.store, staff, json.dumps({"visits.read": True, "crm.customers.read": True,
                                                    "crm.notes.read": True})),
        )
        self.sign_in(staff)
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}").status_code, 200)
        self.assertEqual(self.client.get(base).status_code, 200)
        self.assertEqual(self.client.get(f"{base}/notes").status_code, 200)
        self.assertEqual(self.client.post(f"{base}/notes", json={"body": "blocked"}).status_code, 403)
        self.conn.execute(
            "UPDATE store_staff SET permissions=%s::jsonb WHERE account_id=%s AND store_id=%s",
            (json.dumps({"crm.notes.write": True}), staff, self.store),
        )
        self.assertEqual(self.client.get(base).status_code, 403)
        self.assertEqual(self.client.get(f"{base}/notes").status_code, 403)
        self.assertEqual(self.client.patch(f"{base}/notes/{note_id}", json={"body": "other's note"}).status_code, 403)
        self.assertEqual(self.client.delete(f"{base}/notes/{note_id}").status_code, 403)
        own_note = self.client.post(f"{base}/notes", json={"body": "직원 메모"})
        self.assertEqual(own_note.status_code, 201, own_note.text)
        self.assertEqual(self.client.patch(f"{base}/notes/{own_note.json()['id']}", json={"body": "수정"}).status_code, 200)
        deleted = self.client.delete(f"{base}/notes/{own_note.json()['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(deleted.json()["deleted"])
        self.assertEqual(self.client.delete(f"{base}/notes/{own_note.json()['id']}").status_code, 404)
        self.conn.execute("UPDATE store_staff SET status='inactive' WHERE account_id=%s AND store_id=%s", (staff, self.store))
        self.assertEqual(self.client.post(f"{base}/notes", json={"body": "blocked"}).status_code, 403)

    def test_crm_directory_keeps_anonymous_visits_separate_from_identified_people(self):
        app_customer, walk_in_customer, anonymous_visit = uuid4(), uuid4(), uuid4()
        self.conn.execute(
            """INSERT INTO store_customers(id,store_id,current_account_id,display_name,status)
               VALUES (%s,%s,%s,'App customer','active'),
                      (%s,%s,NULL,'Unverified walk-in','active')""",
            (app_customer, self.store, self.customer, walk_in_customer, self.store),
        )
        self.conn.execute(
            """INSERT INTO store_memberships(id,store_id,store_customer_id,phone_lookup_hash,registered_by_account_id)
               VALUES (%s,%s,%s,%s,%s)""",
            (uuid4(), self.store, app_customer, 'a' * 64, self.owner),
        )
        self.conn.execute(
            """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,2,'walk_in',%s,'seated')""",
            (anonymous_visit, self.store, self.now),
        )
        self.conn.execute(
            """INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at)
               VALUES (%s,%s,%s,%s,'primary',%s)""",
            (uuid4(), self.store, anonymous_visit, walk_in_customer, self.now),
        )
        customers = self.client.get(f"/stores/{self.store}/crm/customers")
        self.assertEqual(customers.status_code, 200, customers.text)
        linked = next(row for row in customers.json() if row['id'] == str(app_customer))
        self.assertTrue(linked['app_linked'])
        self.assertTrue(linked['membership_linked'])
        visits = self.client.get(f"/stores/{self.store}/crm/anonymous-visits")
        self.assertEqual(visits.status_code, 200, visits.text)
        self.assertEqual([row['visit_id'] for row in visits.json()], [str(anonymous_visit)])
        self.assertNotIn('display_name', visits.json()[0])
        notes = self.client.get(f"/stores/{self.store}/crm/customers/{walk_in_customer}/notes")
        self.assertEqual(notes.status_code, 403, notes.text)
        self.assertEqual(notes.json()['error']['code'], 'CUSTOMER_IDENTITY_REQUIRED')
        self.assertEqual(self.client.post(
            f"/stores/{self.store}/crm/customers/{walk_in_customer}/notes", json={"body": "blocked"},
        ).status_code, 403)
        self.assertEqual(self.client.delete(
            f"/stores/{self.store}/crm/customers/{walk_in_customer}/notes/{uuid4()}",
        ).status_code, 403)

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
