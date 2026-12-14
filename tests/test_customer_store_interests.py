"""C11: interested app accounts receive only consented, published store events."""

import unittest
from datetime import timedelta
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
