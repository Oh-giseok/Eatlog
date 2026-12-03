"""Cross customer/store flow: explicit rewait and walk-in visit/POS lifecycle."""

import unittest
from datetime import timedelta
from uuid import uuid4

from eatlog_api import auth
from eatlog_api.domains.booking.booking_storage import load_registered_floor_plan
from tests import test_store_waitlist_calls as waitlist_fixture


class SeatLifecycleFlowTests(unittest.TestCase):
    def setUp(self):
        waitlist_fixture.StoreWaitlistCallTests.setUp(self)

    def switch_account(self, account_id):
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(token), account_id, self.now + timedelta(hours=1)),
        )
        self.client.cookies.set(auth.COOKIE, token)

    def test_reservation_expiry_rewait_call_recall_admit_pos_and_departure(self):
        self.conn.execute(
            "UPDATE operating_policies SET no_show_grace_minutes=10 WHERE id=%s", (self.policy,),
        )
        reservation_id = uuid4()
        allocation_id = uuid4()
        start = self.now - timedelta(minutes=20)
        end = self.now + timedelta(minutes=40)
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (reservation_id, self.store, self.customer, self.policy, start, end),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                   starts_at,ends_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (allocation_id, self.store, self.table, self.plan, reservation_id, start, end),
        )
        expired = self.client.post(
            f"/stores/{self.store}/reservations/{reservation_id}/grace-expire",
        )
        self.assertEqual(expired.status_code, 200, expired.text)
        self.assertEqual(expired.json()["status"], "grace_expired")
        self.assertFalse(self.conn.execute(
            "SELECT is_blocking FROM seat_allocations WHERE id=%s", (allocation_id,),
        ).fetchone()["is_blocking"])

        block_id = uuid4()
        self.conn.execute(
            """INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
               VALUES (%s,%s,%s,%s,%s,'temporarily full')""",
            (block_id, self.store, self.table,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=50)),
        )
        self.switch_account(self.customer)
        joined = self.client.post(
            "/customer/me/waitlist",
            json={"store_id": str(self.store), "party_size": 2,
                  "origin_reservation_id": str(reservation_id)},
        )
        self.assertEqual(joined.status_code, 201, joined.text)
        entry_id = joined.json()["id"]
        self.assertEqual(joined.json()["origin_reservation_id"], str(reservation_id))
        self.conn.execute("DELETE FROM seating_blocks WHERE id=%s", (block_id,))

        self.switch_account(self.owner)
        call_url = f"/stores/{self.store}/waitlist/{entry_id}/call"
        call = self.client.post(call_url, json={"table_id": str(self.table)})
        self.assertEqual(call.status_code, 200, call.text)
        self.assertEqual(call.json()["status"], "called")
        unavailable = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "onsite-before-release", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(unavailable.status_code, 409)
        self.assertEqual(unavailable.json()["error"]["code"], "TABLE_UNAVAILABLE")
        self.conn.execute(
            "UPDATE waitlist_entries SET called_at=%s WHERE id=%s",
            (self.now - timedelta(minutes=20), entry_id),
        )
        first_expiry = self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/call-expire")
        self.assertEqual(first_expiry.status_code, 200, first_expiry.text)
        self.assertEqual(first_expiry.json()["status"], "call_expired")
        self.assertEqual(self.client.get(f"/stores/{self.store}/waitlist/recovery").json()[0]["entry_id"], entry_id)
        recalled = self.client.post(call_url, json={"table_id": str(self.table)})
        self.assertEqual(recalled.status_code, 200, recalled.text)
        self.assertEqual(recalled.json()["status"], "called")
        journey = self.client.get(f"/stores/{self.store}/reservations/{reservation_id}/journey")
        self.assertEqual(journey.status_code, 200, journey.text)
        self.assertEqual(journey.json()["linked_waitlist_entries"][0]["id"], entry_id)

        admitted = self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertEqual(admitted.json()["status"], "admitted")
        visit_id = admitted.json()["visit_id"]
        self.assertEqual(self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/admit").json()["visit_id"], visit_id)
        self.switch_account(self.customer)
        customer_status = self.client.get(f"/customer/me/waitlist/{entry_id}")
        self.assertEqual(customer_status.status_code, 200, customer_status.text)
        self.assertEqual(customer_status.json()["status"], "admitted")
        self.assertFalse(customer_status.json()["is_called"])
        self.switch_account(self.owner)
        occupied_by_waitlist = self.conn.execute(
            """SELECT visit_id,is_blocking,ends_at='infinity'::timestamptz AS open_end
               FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking""",
            (entry_id,),
        ).fetchone()
        self.assertEqual(str(occupied_by_waitlist["visit_id"]), visit_id)
        self.assertTrue(occupied_by_waitlist["is_blocking"])
        self.assertTrue(occupied_by_waitlist["open_end"])
        blocked_during_visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "onsite-during-visit", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(blocked_during_visit.status_code, 409)
        order = self.client.post(
            f"/stores/{self.store}/visits/{visit_id}/orders",
            json={"source_key": "integrated-order", "items":
                  [{"name": "meal", "quantity": 1, "unit_price": "10000.00"}]},
        )
        self.assertEqual(order.status_code, 201, order.text)
        order_id = order.json()["order_id"]
        payment = self.client.post(
            f"/stores/{self.store}/visits/{visit_id}/orders/{order_id}/payments",
            json={"source_key": "integrated-payment", "amount": "10000.00", "method_code": "card"},
        )
        self.assertEqual(payment.status_code, 201, payment.text)
        departed = self.client.post(f"/stores/{self.store}/visits/{visit_id}/depart")
        self.assertEqual(departed.status_code, 200, departed.text)
        self.assertEqual(departed.json()["status"], "completed")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visits WHERE reservation_id=%s",
            (reservation_id,),
        ).fetchone()["n"], 0)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM visits WHERE waitlist_entry_id=%s",
            (entry_id,),
        ).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM seat_allocations WHERE store_id=%s AND is_blocking",
            (self.store,),
        ).fetchone()["n"], 0)
        self.assertEqual(str(self.conn.execute(
            "SELECT visit_id FROM sales_orders WHERE id=%s", (order_id,),
        ).fetchone()["visit_id"]), visit_id)
        after_departure = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "onsite-after-departure", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(after_departure.status_code, 201, after_departure.text)

    def test_explicit_rewait_preserves_original_reservation_and_crm_journey(self):
        original = uuid4()
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (original, self.store, self.customer, self.policy,
             self.now - timedelta(minutes=30), self.now + timedelta(minutes=30)),
        )
        self.conn.execute(
            """INSERT INTO reservation_events(id,reservation_id,event_type,to_status,occurred_at)
               VALUES (%s,%s,'reservation_created','confirmed',%s)""",
            (uuid4(), original, self.now - timedelta(minutes=30)),
        )
        self.conn.execute(
            """INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
               VALUES (%s,%s,%s,%s,%s,'all tables occupied')""",
            (uuid4(), self.store, self.table,
             self.now - timedelta(minutes=5), self.now + timedelta(minutes=40)),
        )
        self.conn.execute(
            """INSERT INTO waitlist_entries(id,store_id,policy_id,service_date,queue_number,
                   party_size,status,registered_at) VALUES (%s,%s,%s,%s,1,2,'waiting',%s)""",
            (uuid4(), self.store, self.policy, self.now.date(), self.now - timedelta(minutes=8)),
        )
        self.switch_account(self.customer)
        payload = {"store_id": str(self.store), "party_size": 2, "origin_reservation_id": str(original)}
        early = self.client.post("/customer/me/waitlist", json=payload)
        self.assertEqual(early.status_code, 409)
        self.assertEqual(early.json()["error"]["code"], "REWAIT_ORIGIN_NOT_ELIGIBLE")
        self.conn.execute("UPDATE reservations SET status='grace_expired' WHERE id=%s", (original,))
        self.conn.execute(
            """INSERT INTO reservation_events(id,reservation_id,event_type,from_status,to_status,occurred_at)
               VALUES (%s,%s,'reservation_grace_expired','confirmed','grace_expired',%s)""",
            (uuid4(), original, self.now - timedelta(minutes=18)),
        )
        before = self.conn.execute(
            "SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s", (original,),
        ).fetchone()["n"]
        joined = self.client.post("/customer/me/waitlist", json=payload)
        self.assertEqual(joined.status_code, 201, joined.text)
        entry_id = joined.json()["id"]
        self.assertEqual(joined.json()["origin_reservation_id"], str(original))
        linked = self.conn.execute(
            "SELECT origin_reservation_id,queue_number,requested_by_account_id FROM waitlist_entries WHERE id=%s",
            (entry_id,),
        ).fetchone()
        self.assertEqual((linked["origin_reservation_id"], linked["queue_number"], linked["requested_by_account_id"]),
                         (original, 2, self.customer))
        self.assertEqual(self.conn.execute("SELECT status FROM reservations WHERE id=%s", (original,)).fetchone()["status"], "grace_expired")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s", (original,)).fetchone()["n"], before)
        self.switch_account(self.owner)
        journey = self.client.get(f"/stores/{self.store}/reservations/{original}/journey")
        self.assertEqual(journey.status_code, 200, journey.text)
        self.assertEqual(journey.json()["reservation_status"], "grace_expired")
        self.assertEqual(journey.json()["linked_waitlist_entries"][0]["id"], entry_id)
        self.assertEqual(len(journey.json()["reservation_events"]), before)

    def test_anonymous_walk_in_blocks_booking_pos_uses_same_visit_and_departure_releases(self):
        payload = {"source_key": "walk-in-1", "table_id": str(self.table), "party_size": 2}
        seated = self.client.post(f"/stores/{self.store}/visits/walk-in", json=payload)
        self.assertEqual(seated.status_code, 201, seated.text)
        visit_id = seated.json()["visit_id"]
        self.assertIsNone(seated.json()["verified_store_customer_id"])
        again = self.client.post(f"/stores/{self.store}/visits/walk-in", json=payload)
        self.assertEqual(again.status_code, 201)
        self.assertEqual(again.json()["visit_id"], visit_id)
        mismatched = self.client.post(
            f"/stores/{self.store}/visits/walk-in", json={**payload, "party_size": 3},
        )
        self.assertEqual(mismatched.status_code, 409)
        self.assertEqual(mismatched.json()["error"]["code"], "WALK_IN_SOURCE_KEY_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE store_id=%s", (self.store,)).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visit_customers WHERE visit_id=%s", (visit_id,)).fetchone()["n"], 0)
        occupied = self.conn.execute(
            "SELECT is_blocking FROM seat_allocations WHERE visit_id=%s", (visit_id,),
        ).fetchone()
        self.assertTrue(occupied["is_blocking"])
        availability = load_registered_floor_plan(
            self.conn, store_id=self.store, floor_plan_id=self.plan,
            starts_at=self.now + timedelta(minutes=5), ends_at=self.now + timedelta(minutes=35),
            party_size=2,
        )
        self.assertFalse(availability.tables[0].is_available)
        second = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "walk-in-2", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["error"]["code"], "TABLE_UNAVAILABLE")
        order_payload = {
            "source_key": "pos-order-1", "currency": "KRW",
            "items": [{"name": "meal", "quantity": 2, "unit_price": "10000.00"},
                      {"name": "drink", "quantity": 1, "unit_price": "3000.00"}],
        }
        order_url = f"/stores/{self.store}/visits/{visit_id}/orders"
        order = self.client.post(order_url, json=order_payload)
        self.assertEqual(order.status_code, 201, order.text)
        order_id = order.json()["order_id"]
        self.assertEqual(order.json()["net_amount"], "23000.00")
        self.assertEqual(self.client.post(order_url, json=order_payload).json()["order_id"], order_id)
        changed_order = self.client.post(
            order_url, json={**order_payload, "items": [{"name": "other", "quantity": 1, "unit_price": "10000.00"}]},
        )
        self.assertEqual(changed_order.status_code, 409)
        self.assertEqual(changed_order.json()["error"]["code"], "ORDER_SOURCE_KEY_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM sales_order_items WHERE order_id=%s", (order_id,)).fetchone()["n"], 2)
        payment_url = f"{order_url}/{order_id}/payments"
        payment_payload = {"source_key": "pos-payment-1", "amount": "23000.00", "method_code": "card"}
        payment = self.client.post(payment_url, json=payment_payload)
        self.assertEqual(payment.status_code, 201, payment.text)
        self.assertEqual(self.client.post(payment_url, json=payment_payload).json()["payment_id"], payment.json()["payment_id"])
        changed_payment = self.client.post(payment_url, json={**payment_payload, "amount": "1000.00"})
        self.assertEqual(changed_payment.status_code, 409)
        self.assertEqual(changed_payment.json()["error"]["code"], "PAYMENT_SOURCE_KEY_CONFLICT")
        excessive = self.client.post(payment_url, json={"source_key": "extra", "amount": "1000.00", "method_code": "card"})
        self.assertEqual(excessive.status_code, 409)
        self.assertEqual(excessive.json()["error"]["code"], "PAYMENT_EXCEEDS_ORDER")
        self.assertEqual(self.conn.execute("SELECT status FROM sales_orders WHERE id=%s", (order_id,)).fetchone()["status"], "paid")
        self.assertEqual(str(self.conn.execute("SELECT visit_id FROM sales_orders WHERE id=%s", (order_id,)).fetchone()["visit_id"]), visit_id)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM payments WHERE order_id=%s", (order_id,)).fetchone()["n"], 1)
        detail = self.client.get(f"/stores/{self.store}/visits/{visit_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["orders"][0]["payments"][0]["id"], payment.json()["payment_id"])
        departed = self.client.post(f"/stores/{self.store}/visits/{visit_id}/depart")
        self.assertEqual(departed.status_code, 200, departed.text)
        self.assertEqual(departed.json()["status"], "completed")
        self.assertFalse(self.conn.execute("SELECT is_blocking FROM seat_allocations WHERE visit_id=%s", (visit_id,)).fetchone()["is_blocking"])
        self.assertEqual(self.client.post(f"/stores/{self.store}/visits/{visit_id}/depart").status_code, 200)
        self.assertEqual(self.client.post(order_url, json=order_payload).json()["order_id"], order_id)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visit_events WHERE visit_id=%s", (visit_id,)).fetchone()["n"], 2)
        new_visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "walk-in-3", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(new_visit.status_code, 201, new_visit.text)

    def test_only_existing_verified_store_customer_is_linked(self):
        store_customer = uuid4()
        self.conn.execute(
            """INSERT INTO store_customers(id,store_id,current_account_id,status)
               VALUES (%s,%s,%s,'active')""",
            (store_customer, self.store, self.customer),
        )
        payload = {
            "source_key": "walk-in-member", "table_id": str(self.table), "party_size": 2,
            "verified_store_customer_id": str(store_customer),
        }
        seated = self.client.post(f"/stores/{self.store}/visits/walk-in", json=payload)
        self.assertEqual(seated.status_code, 201, seated.text)
        row = self.conn.execute(
            "SELECT store_customer_id,confirmed_by_account_id FROM visit_customers WHERE visit_id=%s",
            (seated.json()["visit_id"],),
        ).fetchone()
        self.assertEqual((row["store_customer_id"], row["confirmed_by_account_id"]), (store_customer, self.owner))
        self.assertEqual(self.client.post(f"/stores/{self.store}/visits/walk-in", json=payload).json()["visit_id"], seated.json()["visit_id"])

    def test_cross_store_visit_and_unverified_customer_are_rejected(self):
        rejected = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "walk-in-other", "table_id": str(self.table),
                  "party_size": 2, "verified_store_customer_id": str(uuid4())},
        )
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.json()["error"]["code"], "STORE_CUSTOMER_NOT_VERIFIED")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE store_id=%s", (self.store,)).fetchone()["n"], 0)
        foreign = self.client.post(
            f"/stores/{self.other_store}/visits/walk-in",
            json={"source_key": "foreign", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(foreign.status_code, 403)


if __name__ == "__main__":
    unittest.main()
