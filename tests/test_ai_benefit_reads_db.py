from datetime import timedelta
from unittest import TestCase
from uuid import uuid4

from fastapi import HTTPException
from eatlog_api.domains.ai import harness, read_views, conversation_reports as reports
from tests import test_customer_membership_benefits as fixtures


class BenefitToolTests(TestCase):
    def setUp(self):
        fixtures.CustomerMembershipBenefitTests.setUp(self)

    def test_benefits_reuse_account_and_store_scope(self):
        path = f"/stores/{self.store}/campaigns"
        saved = self.client.post(path, json={"request_key": str(uuid4()), "title": "회원 행사",
            "description": "검수용", "starts_at": (self.now + timedelta(hours=1)).isoformat(),
            "ends_at": (self.now + timedelta(days=2)).isoformat()})
        self.assertEqual(saved.status_code, 201, saved.text)
        campaign = f"{path}/{saved.json()['id']}"
        issued = self.client.post(campaign + "/issue", json={"coupon": {"name": "회원 할인",
            "discount_amount": 1000, "minimum_payment_amount": 10000}, "member_ids": [str(self.member)]})
        self.assertEqual(issued.status_code, 200, issued.text)
        self.assertEqual(self.client.patch(campaign + "/app-visibility", json={"app_visible": True}).status_code, 200)

        for name in ("my_memberships", "my_coupons", "my_store_campaigns"):
            self.assertIn(name, harness.registry("customer"))
            data = harness.dispatch(name, {}, self.customer, "customer")
            self.assertEqual(data["shown"], 1)
            self.assertFalse(any(k.endswith("_id") for k in data["items"][0]))
            self.assertEqual(harness.dispatch(name, {}, self.owner, "customer")["items"], [])
        result = harness.dispatch("store_campaigns", {}, self.owner, "merchant", self.store)
        self.assertEqual(result["issued_count"], 1)
        totals = harness.dispatch("store_coupon_totals", {}, self.owner, "merchant", self.store)
        self.assertEqual((totals["issued_count"], totals["redeemed_count"]), (1, 0))
        self.assertNotIn("coupons", totals)
        history=harness.dispatch("store_coupon_history",{},self.owner,"merchant",self.store)
        self.assertEqual(len(history["entries"]),1)
        self.assertFalse({"membership_id","customer_name","store_customer_id"} & history["entries"][0].keys())
        with self.assertRaises(HTTPException):
            harness.dispatch("store_coupon_history",{},self.customer,"merchant",self.store)
        self.assertGreaterEqual(harness.dispatch("store_membership_earn_rate", {}, self.owner, "merchant", self.store)["earn_rate_bps"], 0)
        for name in ("store_unread_reviews", "store_unread_complaints"):
            self.assertEqual(harness.dispatch(name, {}, self.owner, "merchant", self.store)["unread_count"], 0)
            with self.assertRaises(HTTPException):
                harness.dispatch(name, {}, self.customer, "merchant", self.store)
        projection = read_views.project("store_campaigns", result)
        material = reports.evidence([{"role": "assistant", "content": "쿠폰 발급 1개입니다.",
                                     "created_at": self.now.isoformat(), "read_views": [projection]}])
        self.assertTrue(any(m["field"] == "issued_count" and m["value"] == 1 for m in material["metrics"]))
        with self.assertRaises(HTTPException):
            harness.dispatch("store_campaigns", {}, self.customer, "merchant", self.store)
