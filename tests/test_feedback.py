"""Complaint privacy and store summary against the dedicated test database."""

import os
import io
import json
import sys
import unittest
from contextlib import closing
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
from psycopg import errors
from fastapi.testclient import TestClient
from PIL import Image

from eatlog_api import auth
from eatlog_api.main import app


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
        if not self.dsn or not psycopg.conninfo.conninfo_to_dict(self.dsn).get("dbname", "").endswith("_test"):
            self.skipTest("Dedicated *_test database required")
        self.store, self.other_store = uuid4(), uuid4()
        self.owner, self.customer, self.outsider = uuid4(), uuid4(), uuid4()
        self.visit, self.store_customer = uuid4(), uuid4()
        self.now = datetime.now(UTC)
        self.tokens = {account: uuid4().hex for account in (self.owner, self.customer, self.outsider)}
        with psycopg.connect(self.dsn) as conn:
            for account in self.tokens:
                conn.execute(
                    "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Test')",
                    (account,),
                )
                conn.execute(
                    "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                    (auth.digest(self.tokens[account]), account, self.now + timedelta(hours=1)),
                )
            for store in (self.store, self.other_store):
                conn.execute(
                    """INSERT INTO stores(id,name,address,timezone,status,is_published)
                       VALUES (%s,'Feedback test','Test','Asia/Seoul','active',true)""",
                    (store,),
                )
            conn.execute(
                """INSERT INTO store_staff(id,store_id,account_id,role_code,status)
                   VALUES (%s,%s,%s,'owner','active')""",
                (uuid4(), self.store, self.owner),
            )
            conn.execute(
                """INSERT INTO store_customers(id,store_id,current_account_id,display_name,status)
                   VALUES (%s,%s,%s,'Test customer','active')""",
                (self.store_customer, self.store, self.customer),
            )
            conn.execute(
                """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,2,'walk_in',%s,'arrived')""",
                (self.visit, self.store, self.now),
            )
            conn.execute(
                """INSERT INTO visit_customers
                   (id,store_id,visit_id,store_customer_id,party_role,confirmed_at,account_id_at_confirmation)
                   VALUES (%s,%s,%s,%s,'primary',%s,%s)""",
                (uuid4(), self.store, self.visit, self.store_customer, self.now, self.customer),
            )

    def client(self, account):
        client = TestClient(app)
        client.cookies.set(auth.COOKIE, self.tokens[account])
        return client

    def test_complaint_idempotency_visit_scope_and_message_visibility(self):
        customer, owner, outsider = (self.client(account) for account in
                                     (self.customer, self.owner, self.outsider))
        payload = {
            "store_id": str(self.store), "visit_id": str(self.visit),
            "request_key": str(uuid4()), "subject": "Issue", "body": "Please check",
        }
        created = customer.post("/customer/me/complaints", json=payload)
        self.assertEqual(created.status_code, 201, created.text)
        complaint_id = created.json()["id"]
        self.assertEqual(customer.post("/customer/me/complaints", json=payload).json()["id"], complaint_id)
        self.assertEqual(customer.post("/customer/me/complaints", json={**payload, "body": "Changed"}).status_code, 409)
        self.assertEqual(outsider.post("/customer/me/complaints", json={**payload, "request_key": str(uuid4())}).status_code, 404)
        self.assertEqual(outsider.get(f"/customer/me/complaints/{complaint_id}").status_code, 404)
        self.assertEqual(outsider.get(f"/stores/{self.store}/complaints").status_code, 403)

        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO store_memberships(id,store_id,store_customer_id,phone_lookup_hash,registered_by_account_id)
                   VALUES (%s,%s,%s,%s,%s)""",
                (uuid4(), self.store, self.store_customer, 'b' * 64, self.owner),
            )
        directory = owner.get(f"/stores/{self.store}/complaints")
        self.assertEqual(directory.status_code, 200, directory.text)
        self.assertTrue(directory.json()[0]["is_unread"])
        unread_path = f"/stores/{self.store}/feedback/unread"
        read_path = f"/stores/{self.store}/feedback/complaints/{complaint_id}/read"
        self.assertEqual(owner.get(unread_path).json()["complaints"], 1)
        self.assertEqual(outsider.get(unread_path).status_code, 403)
        self.assertEqual(outsider.patch(read_path).status_code, 403)
        self.assertEqual(owner.patch(read_path).status_code, 200)
        self.assertEqual(owner.patch(read_path).status_code, 200)
        self.assertEqual(owner.get(unread_path).json()["complaints"], 0)
        self.assertFalse(owner.get(f"/stores/{self.store}/complaints").json()[0]["is_unread"])
        self.assertEqual(directory.json()[0]["customer_profile"]["store_customer_id"], str(self.store_customer))
        self.assertTrue(directory.json()[0]["customer_profile"]["membership_linked"])
        staff_id, staff_token = uuid4(), uuid4().hex
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Staff')", (staff_id,))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                         (auth.digest(staff_token), staff_id, self.now + timedelta(hours=1)))
            conn.execute("""INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
                            VALUES (%s,%s,%s,'hall','active',%s::jsonb)""",
                         (uuid4(), self.store, staff_id, json.dumps({"complaints.read": True, "reviews.read": True})))
        limited = TestClient(app)
        limited.cookies.set(auth.COOKIE, staff_token)
        self.assertIsNone(limited.get(f"/stores/{self.store}/complaints").json()[0]["customer_profile"])
        self.assertEqual(limited.get(unread_path).json()["complaints"], 1)

        path = f"/stores/{self.store}/complaints/{complaint_id}"
        internal = owner.post(f"{path}/messages", json={
            "request_key": str(uuid4()), "visibility": "internal", "body": "Staff only",
        })
        self.assertEqual(internal.status_code, 201, internal.text)
        public_key = str(uuid4())
        public = owner.post(f"{path}/messages", json={
            "request_key": public_key, "visibility": "public", "body": "We have checked",
        })
        self.assertEqual(public.status_code, 201, public.text)
        inbox = customer.get("/customer/me/notifications").json()["notifications"]
        self.assertEqual([(item["source_type"], item["source_id"], item["event_type"]) for item in inbox],
                         [("complaint", complaint_id, "complaint_replied")])
        self.assertEqual(outsider.get("/customer/me/notifications").json()["notifications"], [])
        self.assertEqual(owner.post(f"{path}/messages", json={
            "request_key": public_key, "visibility": "public", "body": "We have checked",
        }).status_code, 201)
        self.assertEqual(len(customer.get("/customer/me/notifications").json()["notifications"]), 1)
        self.assertEqual(len(owner.get(path).json()["messages"]), 2)
        visible = customer.get(f"/customer/me/complaints/{complaint_id}").json()
        self.assertEqual([message["body"] for message in visible["public_replies"]], ["We have checked"])
        self.assertNotIn("Staff only", str(visible))
        self.assertEqual(owner.post(f"{path}/resolve").status_code, 200)
        self.assertEqual(owner.post(f"{path}/resolve").status_code, 200)
        self.assertEqual(customer.get(f"/customer/me/complaints/{complaint_id}").json()["status"], "resolved")
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM complaint_events WHERE complaint_id=%s AND event_type='resolved'",
                (complaint_id,),
            ).fetchone()[0], 1)

    def test_summary_counts_actual_visits_and_paid_amounts(self):
        order, payment = uuid4(), uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO sales_orders
                   (id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
                   VALUES (%s,%s,%s,'pos',%s,'confirmed','KRW',10000,0,10000)""",
                (order, self.store, self.visit, self.now),
            )
            conn.execute(
                """INSERT INTO payments
                   (id,store_id,order_id,amount,currency,method_code,status,paid_at)
                   VALUES (%s,%s,%s,10000,'KRW','cash','paid',%s)""",
                (payment, self.store, order, self.now),
            )
        params = {"start": (self.now - timedelta(hours=1)).isoformat(),
                  "end": (self.now + timedelta(hours=1)).isoformat()}
        result = self.client(self.owner).get(f"/stores/{self.store}/crm/summary", params=params)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["visit_count"], 1)
        self.assertEqual(result.json()["visit_count_by_channel"][0]["entry_channel"], "walk_in")
        self.assertEqual(Decimal(result.json()["paid_totals_by_currency"][0]["paid_amount"]), Decimal("10000"))
        self.assertEqual(Decimal(result.json()["paid_totals_by_currency"][0]["unattributed_amount"]), Decimal("10000"))
        self.assertEqual(self.client(self.outsider).get(f"/stores/{self.store}/crm/summary", params=params).status_code, 403)

    def test_daily_report_uses_store_local_dates_and_rejects_other_store(self):
        zone = ZoneInfo("Asia/Seoul")
        yesterday = self.now.astimezone(zone).date() - timedelta(days=1)
        arrival = datetime.combine(yesterday, time(23, 30), zone)
        prior_visit, other_visit, order, payment = (uuid4() for _ in range(4))
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) "
                "VALUES (%s,%s,3,'walk_in',%s,'completed')",
                (prior_visit, self.store, arrival),
            )
            conn.execute(
                "INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) "
                "VALUES (%s,%s,9,'walk_in',%s,'completed')",
                (other_visit, self.other_store, arrival),
            )
            conn.execute(
                """INSERT INTO sales_orders
                   (id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
                   VALUES (%s,%s,%s,'pos',%s,'confirmed','KRW',12000,0,12000)""",
                (order, self.store, prior_visit, arrival),
            )
            conn.execute(
                """INSERT INTO payments
                   (id,store_id,order_id,amount,currency,method_code,status,paid_at)
                   VALUES (%s,%s,%s,12000,'KRW','cash','paid',%s)""",
                (payment, self.store, order, arrival + timedelta(minutes=10)),
            )
        url = f"/stores/{self.store}/crm/daily-report"
        result = self.client(self.owner).get(url, params={"days": 7})
        self.assertEqual(result.status_code, 200, result.text)
        report = result.json()
        self.assertEqual(report["timezone"], "Asia/Seoul")
        self.assertEqual(report["visit_count"], 2)
        self.assertEqual(report["visitor_count"], 5)
        self.assertEqual(report["daily"][-2]["date"], yesterday.isoformat())
        self.assertEqual(report["daily"][-2]["visit_count"], 1)
        self.assertEqual(report["daily"][-2]["visitor_count"], 3)
        self.assertEqual(report["daily"][-2]["paid_totals_by_currency"][0]["currency"], "KRW")
        self.assertEqual(Decimal(report["daily"][-2]["paid_totals_by_currency"][0]["paid_amount"]), Decimal("12000"))
        self.assertEqual(report["daily"][-1]["visit_count"], 1)
        self.assertEqual(report["daily"][-1]["paid_totals_by_currency"], [])
        one_day = self.client(self.owner).get(url, params={"days": 1}).json()
        self.assertEqual(one_day["visit_count"], 1)
        self.assertEqual(one_day["visitor_count"], 2)
        self.assertEqual(one_day["paid_totals_by_currency"], [])
        self.assertEqual(self.client(self.outsider).get(url).status_code, 403)
        self.assertEqual(self.client(self.owner).get(url, params={"days": 32}).status_code, 422)

    def test_review_evidence_scope_edit_delete_and_no_repost(self):
        customer, outsider = self.client(self.customer), self.client(self.outsider)
        picture = io.BytesIO()
        Image.new("RGB", (12, 12), "red").save(picture, format="PNG")
        def upload():
            result = customer.post(
                f"/customer/me/visits/{self.visit}/review-images",
                content=picture.getvalue(), headers={"Content-Type": "image/png"},
            )
            self.assertEqual(result.status_code, 201, result.text)
            return result.json()["asset_id"]
        receipt, photo = upload(), upload()
        self.assertEqual(outsider.post(
            f"/customer/me/visits/{self.visit}/review-images",
            content=picture.getvalue(), headers={"Content-Type": "image/png"},
        ).status_code, 404)
        payload = {"request_key": str(uuid4()), "rating": 5, "body": "Great",
                   "receipt_asset_id": receipt, "photo_asset_ids": [photo]}
        path = f"/customer/me/visits/{self.visit}/review"
        created = customer.post(path, json=payload)
        self.assertEqual(created.status_code, 201, created.text)
        review_id = created.json()["id"]
        self.assertEqual(customer.post(path, json=payload).json()["id"], review_id)
        self.assertEqual(customer.post(path, json={**payload, "request_key": str(uuid4())}).status_code, 409)
        self.assertEqual(outsider.get(f"/review-images/{receipt}/thumb").status_code, 404)
        self.assertEqual(outsider.get(f"/review-images/{photo}/thumb").status_code, 200)
        public = outsider.get(f"/customer/stores/{self.store}/reviews").json()
        self.assertEqual(len(public), 1)
        self.assertNotIn("account_id", public[0])
        self.assertNotIn(receipt, str(public))
        self.assertEqual(outsider.get(f"/stores/{self.store}/reviews").status_code, 403)
        owner_reviews = self.client(self.owner).get(f"/stores/{self.store}/reviews").json()
        self.assertEqual(len(owner_reviews), 1)
        self.assertTrue(owner_reviews[0]["is_unread"])
        unread_path = f"/stores/{self.store}/feedback/unread"
        read_path = f"/stores/{self.store}/feedback/reviews/{review_id}/read"
        self.assertEqual(self.client(self.owner).get(unread_path).json()["reviews"], 1)
        self.assertEqual(self.client(self.outsider).patch(read_path).status_code, 403)
        self.assertEqual(self.client(self.owner).patch(read_path).status_code, 200)
        self.assertEqual(self.client(self.owner).patch(read_path).status_code, 200)
        self.assertEqual(self.client(self.owner).get(unread_path).json()["reviews"], 0)
        self.assertFalse(self.client(self.owner).get(f"/stores/{self.store}/reviews").json()[0]["is_unread"])
        self.assertEqual(owner_reviews[0]["customer_profile"]["store_customer_id"], str(self.store_customer))
        owner = self.client(self.owner)
        reply_url = f"/stores/{self.store}/reviews/{review_id}/reply"
        reply = {"request_key": str(uuid4()), "body": "Thank you for visiting"}
        self.assertEqual(customer.post(reply_url, json=reply).status_code, 403)
        self.assertEqual(owner.post(reply_url.replace(str(self.store), str(self.other_store)),
                                    json=reply).status_code, 403)
        created_reply = owner.post(reply_url, json=reply)
        self.assertEqual(created_reply.status_code, 201, created_reply.text)
        inbox = customer.get("/customer/me/notifications").json()["notifications"]
        self.assertEqual([(item["source_type"], item["source_id"], item["event_type"]) for item in inbox],
                         [("review", review_id, "review_replied")])
        self.assertEqual(owner.post(reply_url, json=reply).json()["id"], created_reply.json()["id"])
        self.assertEqual(owner.post(reply_url, json={**reply, "body": "Changed"}).status_code, 409)
        self.assertEqual(owner.post(reply_url, json={**reply, "request_key": str(uuid4())}).status_code, 409)
        public_reply = outsider.get(f"/customer/stores/{self.store}/reviews").json()[0]["store_reply"]
        self.assertEqual(public_reply["body"], reply["body"])
        self.assertNotIn("author_account_id", public_reply)
        edit_reply = {"request_key": str(uuid4()), "body": "Updated reply"}
        self.assertEqual(owner.put(reply_url, json=edit_reply).json()["body"], "Updated reply")
        self.assertEqual(owner.put(reply_url, json=edit_reply).status_code, 200)
        self.assertEqual(owner.put(reply_url, json={**edit_reply, "body": "Different"}).status_code, 409)
        self.assertEqual(customer.get("/customer/me/reviews").json()[0]["store_reply"]["body"], "Updated reply")
        delete_reply = {"request_key": str(uuid4())}
        self.assertEqual(owner.request("DELETE", reply_url, json=delete_reply).status_code, 200)
        self.assertEqual(owner.request("DELETE", reply_url, json=delete_reply).status_code, 200)
        self.assertIsNone(outsider.get(f"/customer/stores/{self.store}/reviews").json()[0]["store_reply"])
        restored = owner.post(reply_url, json={"request_key": str(uuid4()), "body": "Reply again"})
        self.assertEqual(restored.status_code, 201, restored.text)
        self.assertEqual(len(customer.get("/customer/me/notifications").json()["notifications"]), 2)
        self.assertEqual(restored.json()["id"], created_reply.json()["id"])
        self.assertEqual(outsider.get(f"/customer/stores/{self.store}/reviews").json()[0]["store_reply"]["body"],
                         "Reply again")
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM review_reply_revisions WHERE reply_id=%s",
                (created_reply.json()["id"],),
            ).fetchone()[0], 4)
        edit_key = str(uuid4())
        edited = customer.put(f"/customer/me/reviews/{review_id}", json={
            **payload, "request_key": edit_key, "body": "Still great"})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["body"], "Still great")
        self.assertEqual(customer.put(f"/customer/me/reviews/{review_id}", json={
            **payload, "request_key": edit_key, "body": "Altered"}).status_code, 409)
        delete_key = str(uuid4())
        deleted = customer.delete(f"/customer/me/reviews/{review_id}", params={"request_key": delete_key})
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(customer.delete(f"/customer/me/reviews/{review_id}",
                                         params={"request_key": delete_key}).status_code, 200)
        self.assertEqual(customer.post(path, json={**payload, "request_key": str(uuid4())}).status_code, 409)
        self.assertEqual(outsider.get(f"/customer/stores/{self.store}/reviews").json(), [])
        self.assertEqual(owner.post(reply_url, json={"request_key": str(uuid4()), "body": "Late reply"}).status_code, 409)
        self.assertEqual(outsider.get(f"/review-images/{photo}/thumb").status_code, 404)
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM review_revisions WHERE review_id=%s",
                                          (review_id,)).fetchone()[0], 3)

    def test_waitlist_demo_seed_is_idempotent_and_anonymous(self):
        from scripts.seed_waitlist_demo import main as seed
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO operating_policies
                   (id,store_id,version,reservation_enabled,waitlist_enabled,
                    confirmation_mode,booking_unit,effective_from)
                   VALUES (%s,%s,1,true,true,'instant','table',now()-interval '1 hour')""",
                (uuid4(), self.store),
            )
        previous, sys.argv = sys.argv, ["seed_waitlist_demo.py", str(self.store), uuid4().hex]
        try:
            seed()
            seed()
        finally:
            sys.argv = previous
        with psycopg.connect(self.dsn) as conn:
            row = conn.execute(
                """SELECT count(*),count(requested_by_account_id),count(store_customer_id)
                   FROM waitlist_entries WHERE store_id=%s""", (self.store,),
            ).fetchone()
            self.assertEqual(row, (3, 0, 0))

    def test_review_database_requires_owner_and_evidence(self):
        with closing(psycopg.connect(self.dsn)) as conn, self.assertRaises(errors.CheckViolation):
            with conn.transaction():
                conn.execute(
                    """INSERT INTO reviews(id,account_id,store_id,visit_id,request_key,rating,body)
                       VALUES (%s,%s,%s,%s,%s,4,'Test')""",
                    (uuid4(), self.outsider, self.store, self.visit, uuid4()),
                )
        with closing(psycopg.connect(self.dsn)) as conn, self.assertRaises(errors.CheckViolation):
            with conn.transaction():
                conn.execute(
                    """INSERT INTO reviews(id,account_id,store_id,visit_id,request_key,rating,body)
                       VALUES (%s,%s,%s,%s,%s,4,'Test')""",
                    (uuid4(), self.customer, self.store, self.visit, uuid4()),
                )

    def test_complaint_can_reference_only_own_reservation(self):
        policy, reservation = uuid4(), uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO operating_policies
                   (id,store_id,version,reservation_enabled,waitlist_enabled,
                    confirmation_mode,booking_unit,effective_from)
                   VALUES (%s,%s,1,true,true,'instant','table',now()-interval '1 hour')""",
                (policy, self.store),
            )
            conn.execute(
                """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,
                   party_size,scheduled_start,scheduled_end,status)
                   VALUES (%s,%s,%s,%s,2,now()+interval '1 day',now()+interval '25 hours','confirmed')""",
                (reservation, self.store, self.customer, policy),
            )
        payload = {"store_id": str(self.store), "reservation_id": str(reservation),
                   "request_key": str(uuid4()), "subject": "Booking issue", "body": "Please check"}
        self.assertEqual(self.client(self.outsider).post("/customer/me/complaints", json=payload).status_code, 404)
        result = self.client(self.customer).post("/customer/me/complaints", json=payload)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["reservation_id"], str(reservation))
