"""Membership registration, benefit ledger, and refund on a rolled-back PostgreSQL DB."""

import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests import test_store_waitlist_calls as fixture


class StoreMembershipTests(unittest.TestCase):
    def setUp(self):
        fixture.StoreWaitlistCallTests.setUp(self)
        self.enterContext(patch.dict(os.environ, {"EATLOG_PERSON_KEY_SECRET": "demo-secret-" * 4}))

    def register(self, phone="010-1234-5678", name="김동규"):
        result = self.client.post(f"/stores/{self.store}/memberships", json={
            "name": name, "phone": phone, "customer_confirmed": True,
        })
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()

    def order(self, customer_id, price, key):
        seat = self.client.post(f"/stores/{self.store}/visits/walk-in", json={
            "source_key": f"{key}-seat", "table_id": str(self.table), "party_size": 1,
            "verified_store_customer_id": customer_id,
        })
        self.assertEqual(seat.status_code, 201, seat.text)
        visit_id = seat.json()["visit_id"]
        participant = self.conn.execute(
            "SELECT id FROM visit_customers WHERE visit_id=%s", (visit_id,),
        ).fetchone()["id"]
        menu_id = uuid4()
        self.conn.execute(
            """INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active)
               VALUES (%s,%s,'테스트 메뉴',%s,'KRW',true)""",
            (menu_id, self.store, price),
        )
        placed = self.client.post(f"/stores/{self.store}/visits/{visit_id}/orders", json={
            "source_key": f"{key}-order", "items": [{"menu_item_id": str(menu_id), "quantity": 1}],
        })
        self.assertEqual(placed.status_code, 201, placed.text)
        return visit_id, placed.json()["order_id"], str(participant)

    def pay(self, visit_id, order_id, participant, cash, key, **benefits):
        url = f"/stores/{self.store}/visits/{visit_id}/orders/{order_id}/payments"
        body = {"source_key": key, "amount": cash, "method_code": "cash",
                "visit_customer_id": participant, **benefits}
        result = self.client.post(url, json=body)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(self.client.post(url, json=body).json()["payment_id"], result.json()["payment_id"])
        return result.json()["payment_id"]

    def test_phone_unique_per_store_and_name_not_unique(self):
        member = self.register()
        duplicate = self.client.post(f"/stores/{self.store}/memberships", json={
            "name": "다른 이름", "phone": "01012345678", "customer_confirmed": True,
        })
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        self.assertEqual(duplicate.json()["error"]["code"], "MEMBER_PHONE_ALREADY_REGISTERED")
        another = self.register("010-9999-8888")
        self.assertNotEqual(member["membership_id"], another["membership_id"])
        self.assertEqual(member["name"], another["name"])
        cipher = self.conn.execute(
            "SELECT phone_cipher FROM store_customers WHERE id=%s", (member["store_customer_id"],),
        ).fetchone()["phone_cipher"]
        self.assertNotIn("01012345678", cipher)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM issued_coupons WHERE store_id=%s", (self.store,),
        ).fetchone()["n"], 2)
        denied = self.client.get(f"/stores/{self.other_store}/memberships/{member['membership_id']}")
        self.assertEqual(denied.status_code, 403)
        updated = self.client.patch(f"/stores/{self.store}/memberships/{member['membership_id']}", json={
            "name": "새 이름", "phone": "010-1234-5679", "customer_confirmed": True,
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "새 이름")
        self.assertEqual(self.client.post(
            f"/stores/{self.store}/memberships/lookup", json={"phone": "01012345679"},
        ).json()["membership_id"], member["membership_id"])

    def test_coupon_payment_partial_then_full_refund(self):
        member = self.register()
        visit, order, participant = self.order(member["store_customer_id"], 20000, "coupon")
        payment = self.pay(visit, order, participant, "19000", "coupon-pay",
                           coupon_id=member["welcome_coupon_id"])
        self.assertEqual(self.conn.execute(
            "SELECT net_amount FROM sales_orders WHERE id=%s", (order,),
        ).fetchone()["net_amount"], 19000)
        refund_url = f"/stores/{self.store}/visits/{visit}/orders/{order}/payments/{payment}/refunds"
        partial = self.client.post(refund_url, json={
            "source_key": "coupon-refund-1", "amount": "5000", "reason": "부분 취소",
        })
        self.assertEqual(partial.status_code, 201, partial.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (member["welcome_coupon_id"],),
        ).fetchone()["status"], "used")
        full = self.client.post(refund_url, json={
            "source_key": "coupon-refund-2", "amount": "14000", "reason": "잔액 취소",
        })
        self.assertEqual(full.status_code, 201, full.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (member["welcome_coupon_id"],),
        ).fetchone()["status"], "available")
        self.assertEqual(self.client.get(
            f"/stores/{self.store}/memberships/{member['membership_id']}",
        ).json()["points_balance"], 0)

    def test_spent_points_can_go_negative_after_original_refund(self):
        member = self.register()
        visit1, order1, participant1 = self.order(member["store_customer_id"], 50000, "earn")
        payment1 = self.pay(visit1, order1, participant1, "50000", "earn-pay")
        visit2, order2, participant2 = self.order(member["store_customer_id"], 5000, "spend")
        excessive = self.client.post(
            f"/stores/{self.store}/visits/{visit2}/orders/{order2}/payments", json={
                "source_key": "spend-too-much", "amount": "4000", "method_code": "cash",
                "visit_customer_id": participant2, "points_to_use": 500,
            },
        )
        self.assertEqual(excessive.status_code, 409)
        self.assertEqual(excessive.json()["error"]["code"], "POINTS_EXCEED_PAYMENT_LIMIT")
        self.pay(visit2, order2, participant2, "4500", "spend-pay", points_to_use=500)
        balance = self.client.get(f"/stores/{self.store}/memberships/{member['membership_id']}")
        self.assertEqual(balance.json()["points_balance"], 45)
        refund = self.client.post(
            f"/stores/{self.store}/visits/{visit1}/orders/{order1}/payments/{payment1}/refunds",
            json={"source_key": "earn-refund", "amount": "50000", "reason": "결제 정정"},
        )
        self.assertEqual(refund.status_code, 201, refund.text)
        balance = self.client.get(f"/stores/{self.store}/memberships/{member['membership_id']}")
        self.assertEqual(balance.json()["points_balance"], -455)

    def test_split_payment_rejects_second_benefit_and_retry_changes(self):
        member = self.register()
        visit, order, participant = self.order(member["store_customer_id"], 20000, "split")
        url = f"/stores/{self.store}/visits/{visit}/orders/{order}/payments"
        first = {"source_key": "split-first", "amount": "10000", "method_code": "cash",
                 "visit_customer_id": participant, "coupon_id": member["welcome_coupon_id"]}
        paid = self.client.post(url, json=first)
        self.assertEqual(paid.status_code, 201, paid.text)
        self.assertEqual(paid.json()["remaining_amount"], "9000.00")
        changed_retry = self.client.post(url, json={**first, "coupon_id": None})
        self.assertEqual(changed_retry.status_code, 409)
        second_benefit = self.client.post(url, json={
            "source_key": "split-second", "amount": "8000", "method_code": "cash",
            "visit_customer_id": participant, "points_to_use": 100,
        })
        self.assertEqual(second_benefit.status_code, 409)
        self.assertEqual(second_benefit.json()["error"]["code"], "ORDER_BENEFIT_ALREADY_APPLIED")
        self.pay(visit, order, participant, "9000", "split-second")
        self.assertEqual(self.client.get(
            f"/stores/{self.store}/memberships/{member['membership_id']}",
        ).json()["points_balance"], 190)


if __name__ == "__main__":
    unittest.main()
