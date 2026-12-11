"""M10 store-membership event draft API against the dedicated rolled-back test DB."""

import json
import unittest
from datetime import timedelta
from uuid import uuid4

from eatlog_api import auth
from tests import test_store_waitlist_calls as fixture


class StoreCampaignTests(unittest.TestCase):
    def setUp(self):
        fixture.StoreWaitlistCallTests.setUp(self)

    def test_owner_creates_draft_once_and_staff_needs_campaign_write_permission(self):
        path = f"/stores/{self.store}/campaigns"
        start, end = self.now + timedelta(days=1), self.now + timedelta(days=2)
        body = {"request_key": str(uuid4()), "title": "  단골 감사 주간  ",
                "description": "매장 멤버십 전용", "starts_at": start.isoformat(), "ends_at": end.isoformat()}
        created = self.client.post(path, json=body)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["title"], "단골 감사 주간")
        self.assertEqual(created.json()["audience"], "store_membership")
        self.assertEqual(created.json()["status"], "draft")
        self.assertEqual(self.client.post(path, json=body).json()["id"], created.json()["id"])
        self.assertEqual(self.client.post(path, json={**body, "title": "다른 제목"}).status_code, 409)
        listing = self.client.get(path)
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual(listing.json()["total"], 1)
        self.assertTrue(listing.json()["can_create"])
        self.assertEqual(listing.json()["campaigns"][0]["id"], created.json()["id"])
        self.assertEqual(self.client.post(path, json={**body, "request_key": str(uuid4()),
            "ends_at": start.isoformat()}).status_code, 422)
        self.assertEqual(self.client.get(f"/stores/{self.other_store}/campaigns").status_code, 403)

        staff, token = uuid4(), uuid4().hex
        self.conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Staff')", (staff,))
        self.conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                          (auth.digest(token), staff, self.now + timedelta(hours=1)))
        self.conn.execute(
            """INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
               VALUES (%s,%s,%s,'hall','active',%s::jsonb)""",
            (uuid4(), self.store, staff, json.dumps({"crm.customers.read": True})),
        )
        self.client.cookies.set(auth.COOKIE, token)
        self.assertFalse(self.client.get(path).json()["can_create"])
        self.assertEqual(self.client.post(path, json={**body, "request_key": str(uuid4())}).status_code, 403)
        self.assertEqual(self.client.post(f"{path}/{created.json()['id']}/issue", json={
            "coupon": {"name": "직원 발행 시도", "discount_amount": 1000,
                       "minimum_payment_amount": 10000}, "member_ids": [str(uuid4())],
        }).status_code, 403)

    def test_draft_delete_hides_it_without_reusing_request_key(self):
        path = f"/stores/{self.store}/campaigns"
        body = {"request_key": str(uuid4()), "title": "삭제할 초안", "description": "",
                "starts_at": (self.now + timedelta(days=1)).isoformat(),
                "ends_at": (self.now + timedelta(days=2)).isoformat()}
        created = self.client.post(path, json=body)
        self.assertEqual(created.status_code, 201, created.text)
        delete_url = f"{path}/{created.json()['id']}"
        self.assertEqual(self.client.delete(delete_url).status_code, 204)
        self.assertEqual(self.client.delete(delete_url).status_code, 204)
        self.assertEqual(self.client.get(path).json()["total"], 0)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM store_campaigns WHERE id=%s", (created.json()["id"],),
        ).fetchone()["status"], "cancelled")
        self.assertEqual(self.client.post(path, json=body).json()["status"], "cancelled")
        self.assertEqual(self.client.post(delete_url + "/issue", json={
            "coupon": {"name": "재발행 불가", "discount_amount": 1000,
                       "minimum_payment_amount": 10000}, "member_ids": [str(uuid4())],
        }).status_code, 409)
        self.assertEqual(self.client.delete(f"/stores/{self.other_store}/campaigns/{created.json()['id']}").status_code, 403)
