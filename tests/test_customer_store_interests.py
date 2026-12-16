"""C11: interested app accounts receive only consented, published store events."""

import unittest
from contextlib import nullcontext
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from eatlog_api import auth
from tests import test_store_waitlist_calls as fixture


class CustomerStoreInterestTests(unittest.TestCase):
    def setUp(self):
        fixture.StoreWaitlistCallTests.setUp(self)
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))
        self.conn.execute("UPDATE stores SET is_published=false WHERE id=%s", (self.other_store,))
        self.customer_token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(self.customer_token), self.customer, self.now + timedelta(hours=1)),
        )
        self.owner_token = next(iter(self.client.cookies.values()))

    def campaign(self):
        campaign_id = uuid4()
        self.conn.execute(
            """INSERT INTO store_campaigns
                 (id,store_id,created_by_account_id,request_key,title,starts_at,ends_at,
                  status,coupon_name,discount_amount,minimum_payment_amount)
               VALUES (%s,%s,%s,%s,'Test event',%s,%s,'active','Test coupon',1000,10000)""",
            (campaign_id, self.store, self.owner, uuid4(),
             self.now, self.now + timedelta(days=2)),
        )
        return campaign_id

    def test_inbox_dismissal_preserves_source_and_other_account(self):
        inbox_path = "/customer/me/notifications"
        source = self.campaign()
        first, second, other = (uuid4() for _ in range(3))
        another_source = self.campaign()
        for notification, account, source_id in (
            (first, self.customer, source), (second, self.customer, another_source), (other, self.owner, source),
        ):
            self.conn.execute(
                """INSERT INTO notifications(id,account_id,store_id,source_type,source_id,event_type,created_at)
                   VALUES (%s,%s,%s,'campaign',%s,'campaign_published',%s)""",
                (notification, account, self.store, source_id, self.now),
            )
        self.enterContext(patch.object(auth, "service_connection", side_effect=lambda: nullcontext(self.conn)))
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.delete(f"{inbox_path}/{other}").status_code, 404)
        self.assertEqual(self.client.delete(f"{inbox_path}/{first}").status_code, 200)
        self.assertEqual(self.client.get(inbox_path).json()["unread_count"], 1)
        self.assertEqual(self.client.patch(f"{inbox_path}/read").status_code, 200)
        self.assertEqual(self.client.get(inbox_path).json()["unread_count"], 0)
        self.assertEqual(self.client.delete(inbox_path).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.owner_token)
        self.assertEqual([row["id"] for row in self.client.get(inbox_path).json()["notifications"]], [str(other)])
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.get(inbox_path).json(), {"notifications": [], "unread_count": 0})
        self.assertTrue(self.conn.execute("SELECT 1 FROM store_campaigns WHERE id=%s", (source,)).fetchone())
        fresh = uuid4()
        self.conn.execute(
            """INSERT INTO notifications(id,account_id,store_id,source_type,source_id,event_type,created_at)
               VALUES (%s,%s,%s,'campaign',%s,'campaign_published',%s)""",
            (fresh, self.customer, self.store, self.campaign(), self.now),
        )
        updated = self.client.get(inbox_path).json()
        self.assertEqual(updated["unread_count"], 1)
        self.assertEqual([row["id"] for row in updated["notifications"]], [str(fresh)])

    def test_booking_history_can_hide_owned_terminal_records_only(self):
        ended = fixture.StoreWaitlistCallTests.add_entry(
            self, account_id=self.customer, status="call_expired", is_active=False,
        )
        active = fixture.StoreWaitlistCallTests.add_entry(self, account_id=self.customer, queue_number=2)
        reservation = uuid4()
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                       scheduled_start,scheduled_end,status)
               VALUES (%s,%s,%s,%s,2,%s,%s,'admitted')""",
            (reservation, self.store, self.customer, self.policy, self.now, self.now + timedelta(hours=1)),
        )
        visit = uuid4()
        self.conn.execute(
            """INSERT INTO visits(id,store_id,reservation_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,%s,2,'reservation',%s,'active')""",
            (visit, self.store, reservation, self.now),
        )
        self.enterContext(patch.object(auth, "service_connection", side_effect=lambda: nullcontext(self.conn)))
        waitlist_url = "/customer/me/waitlist"
        reservation_url = "/customer/me/reservations"
        self.assertEqual(self.client.delete(f"{waitlist_url}/{ended}/history").status_code, 404)
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.delete(f"{waitlist_url}/{active}/history").status_code, 404)
        self.assertEqual(self.client.delete(f"{reservation_url}/{reservation}/history").status_code, 404)
        self.assertEqual(self.client.delete(f"{waitlist_url}/{ended}/history").status_code, 200)
        self.conn.execute("UPDATE visits SET completed_at=%s,status='completed' WHERE id=%s", (self.now, visit))
        self.assertEqual(self.client.delete(f"{reservation_url}/{reservation}/history").status_code, 200)
        self.assertEqual([row["id"] for row in self.client.get(waitlist_url).json()], [str(active)])
        self.assertEqual(self.client.get(reservation_url).json(), [])
        self.assertEqual(self.client.get(f"{reservation_url}/{reservation}").status_code, 200)
        self.assertEqual(self.conn.execute("SELECT status FROM waitlist_entries WHERE id=%s", (ended,)).fetchone()["status"], "call_expired")
        self.assertEqual(self.conn.execute("SELECT status FROM visits WHERE id=%s", (visit,)).fetchone()["status"], "completed")

    def test_past_admitted_booking_history_is_dismissible_without_checkout(self):
        # 매장이 퇴장 처리를 빠뜨려도(방문 active) 예약일이 오늘 이전이면 고객은 내역을 숨길 수 있다.
        past, today = uuid4(), uuid4()
        for reservation_id, start in ((past, self.now - timedelta(days=2)), (today, self.now)):
            self.conn.execute(
                """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                           scheduled_start,scheduled_end,status)
                   VALUES (%s,%s,%s,%s,2,%s,%s,'admitted')""",
                (reservation_id, self.store, self.customer, self.policy, start, start + timedelta(hours=1)),
            )
            self.conn.execute(
                """INSERT INTO visits(id,store_id,reservation_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,%s,2,'reservation',%s,'active')""",
                (uuid4(), self.store, reservation_id, start),
            )
        self.enterContext(patch.object(auth, "service_connection", side_effect=lambda: nullcontext(self.conn)))
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        url = "/customer/me/reservations"
        listed = {row["id"]: row["can_dismiss"] for row in self.client.get(url).json()}
        self.assertEqual(listed, {str(past): True, str(today): False})
        self.assertEqual(self.client.delete(f"{url}/{today}/history").status_code, 404)
        self.assertEqual(self.client.delete(f"{url}/{past}/history").status_code, 200)
        self.assertEqual([row["id"] for row in self.client.get(url).json()], [str(today)])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visits WHERE reservation_id=%s AND status='active'", (past,)).fetchone()["n"], 1)

    def publish(self, campaign_id):
        self.client.cookies.set(auth.COOKIE, self.owner_token)
        return self.client.patch(
            f"/stores/{self.store}/campaigns/{campaign_id}/app-visibility",
            json={"app_visible": True},
        )

    def test_interest_consent_publication_withdrawal_and_republication(self):
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        interest_url = f"/customer/me/store-interests/{self.store}"
        added = self.client.put(interest_url, json={"promotion_consent": False})
        self.assertEqual(added.status_code, 200, added.text)
        self.assertFalse(added.json()["promotion_consent"])
        self.assertEqual(len(self.client.get("/customer/me/store-interests").json()), 1)
        self.assertEqual(self.client.put(
            f"/customer/me/store-interests/{self.other_store}",
            json={"promotion_consent": True},
        ).status_code, 404)

        no_consent_event = self.campaign()
        self.assertEqual(self.publish(no_consent_event).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.get("/customer/me/notifications").json()["notifications"], [])
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])

        opted_in = self.client.put(interest_url, json={"promotion_consent": True})
        self.assertEqual(opted_in.status_code, 200, opted_in.text)
        self.assertTrue(opted_in.json()["promotion_consent"])
        self.assertTrue(self.client.get("/customer/me/store-interests").json()[0]["promotion_consent"])
        event_id = self.campaign()
        self.assertEqual(self.publish(event_id).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        inbox = self.client.get("/customer/me/notifications").json()["notifications"]
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["source_type"], "campaign")
        self.assertEqual(inbox[0]["source_id"], str(event_id))
        visible = self.client.get("/customer/me/campaigns").json()["campaigns"]
        self.assertIn(str(event_id), [item["campaign_id"] for item in visible])
        self.assertIsNone(next(item for item in visible if item["campaign_id"] == str(event_id))["my_coupon_id"])

        self.assertEqual(self.client.put(interest_url, json={"promotion_consent": False}).status_code, 200)
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])
        self.assertEqual(len(self.client.get("/customer/me/notifications").json()["notifications"]), 1)
        withdrawn_event = self.campaign()
        self.assertEqual(self.publish(withdrawn_event).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(len(self.client.get("/customer/me/notifications").json()["notifications"]), 1)
        self.assertEqual(self.client.put(interest_url, json={"promotion_consent": True}).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.owner_token)
        visibility = f"/stores/{self.store}/campaigns/{event_id}/app-visibility"
        self.assertEqual(self.client.patch(visibility, json={"app_visible": False}).status_code, 200)
        self.assertEqual(self.client.patch(visibility, json={"app_visible": True}).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(len(self.client.get("/customer/me/notifications").json()["notifications"]), 1)
        self.assertEqual(self.client.delete(interest_url).status_code, 204)
        self.assertEqual(self.client.get("/customer/me/store-interests").json(), [])
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])


if __name__ == "__main__":
    unittest.main()
