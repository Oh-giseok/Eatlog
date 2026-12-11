"""Customer event visibility requires an explicit app-to-store membership link."""

import unittest
from datetime import timedelta
from uuid import uuid4

from eatlog_api import auth
from tests import test_store_waitlist_calls as fixture


class CustomerMembershipBenefitTests(unittest.TestCase):
    def setUp(self):
        fixture.StoreWaitlistCallTests.setUp(self)
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))
        self.store_customer, self.member = uuid4(), uuid4()
        self.conn.execute(
            """INSERT INTO store_customers(id,store_id,current_account_id,status,display_name)
               VALUES (%s,%s,%s,'active','Linked')""",
            (self.store_customer, self.store, self.customer),
        )
        self.conn.execute(
            """INSERT INTO store_memberships
                 (id,store_id,store_customer_id,phone_lookup_hash,registered_by_account_id)
               VALUES (%s,%s,%s,%s,%s)""",
            (self.member, self.store, self.store_customer, uuid4().hex * 2, self.owner),
        )
        self.customer_token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(self.customer_token), self.customer, self.now + timedelta(hours=1)),
        )

    def test_only_explicitly_linked_member_sees_published_event_and_own_coupon(self):
        path = f"/stores/{self.store}/campaigns"
        body = {
            "request_key": str(uuid4()), "title": "Member event", "description": "Store only",
            "starts_at": (self.now + timedelta(hours=1)).isoformat(),
            "ends_at": (self.now + timedelta(days=2)).isoformat(),
        }
        campaign = self.client.post(path, json=body)
        self.assertEqual(campaign.status_code, 201, campaign.text)
        campaign_id = campaign.json()["id"]
        visibility = f"{path}/{campaign_id}/app-visibility"
        self.assertEqual(self.client.patch(visibility, json={"app_visible": True}).status_code, 409)
        issued = self.client.post(f"{path}/{campaign_id}/issue", json={
            "coupon": {"name": "Member coupon", "discount_amount": 1000,
                       "minimum_payment_amount": 10000},
            "member_ids": [str(self.member)],
        })
        self.assertEqual(issued.status_code, 200, issued.text)

        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])
        members = self.client.get("/customer/me/memberships")
        self.assertEqual(members.status_code, 200, members.text)
        self.assertEqual(members.json()["memberships"][0]["membership_id"], str(self.member))
        coupons = self.client.get("/customer/me/coupons")
        self.assertEqual(coupons.status_code, 200, coupons.text)
        self.assertEqual(len(coupons.json()["coupons"]), 1)

        outsider = uuid4()
        outsider_token = uuid4().hex
        self.conn.execute(
            "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Other')",
            (outsider,),
        )
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(outsider_token), outsider, self.now + timedelta(hours=1)),
        )
        phone_only_customer, phone_only_member = uuid4(), uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,status,display_name) VALUES (%s,%s,'active','Phone only')",
            (phone_only_customer, self.store),
        )
        self.conn.execute(
            """INSERT INTO store_memberships
                 (id,store_id,store_customer_id,phone_lookup_hash,registered_by_account_id)
               VALUES (%s,%s,%s,%s,%s)""",
            (phone_only_member, self.store, phone_only_customer, uuid4().hex * 2, self.owner),
        )
        self.client.cookies.set(auth.COOKIE, outsider_token)
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])
        self.assertEqual(self.client.get("/customer/me/memberships").json()["memberships"], [])
        self.assertEqual(self.client.get("/customer/me/coupons").json()["coupons"], [])

        owner_token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(owner_token), self.owner, self.now + timedelta(hours=1)),
        )
        self.client.cookies.set(auth.COOKIE, owner_token)
        published = self.client.patch(visibility, json={"app_visible": True})
        self.assertEqual(published.status_code, 200, published.text)
        self.assertTrue(published.json()["app_visible"])

        self.client.cookies.set(auth.COOKIE, self.customer_token)
        visible = self.client.get("/customer/me/campaigns")
        self.assertEqual(visible.status_code, 200, visible.text)
        self.assertEqual(visible.json()["campaigns"][0]["campaign_id"], campaign_id)
        self.assertIsNotNone(visible.json()["campaigns"][0]["my_coupon_id"])
        self.client.cookies.set(auth.COOKIE, outsider_token)
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])

        self.conn.execute("UPDATE stores SET is_published=false WHERE id=%s", (self.store,))
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])
        self.conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (self.store,))

        self.client.cookies.set(auth.COOKIE, owner_token)
        self.assertEqual(self.client.patch(visibility, json={"app_visible": False}).status_code, 200)
        self.client.cookies.set(auth.COOKIE, self.customer_token)
        self.assertEqual(self.client.get("/customer/me/campaigns").json()["campaigns"], [])
        self.assertEqual(len(self.client.get("/customer/me/coupons").json()["coupons"]), 1)
