"""Membership registration, benefit ledger, and refund on a rolled-back PostgreSQL DB."""

import os
import unittest
from datetime import datetime, timedelta, timezone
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
        self.assertNotIn("welcome_coupon_id", result.json())
        self.assertEqual(result.json()["available_coupons"], 0)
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

    def campaign_coupon(self, member_id, key=None, discount=2500, minimum=15000):
        path = f"/stores/{self.store}/campaigns"
        body = {"request_key": key or str(uuid4()), "title": "단골 감사 행사",
                "description": "매장 멤버십 전용", "starts_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
                "ends_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
                "coupon": {"name": "단골 감사", "discount_amount": discount, "minimum_payment_amount": minimum},
                "member_ids": [member_id]}
        result = self.client.post(path, json=body)
        return path, body, result

    def issue_discount(self, member_id):
        _, _, issued = self.campaign_coupon(member_id, discount=1000, minimum=10000)
        self.assertEqual(issued.status_code, 201, issued.text)
        return str(self.conn.execute(
            "SELECT id FROM issued_coupons WHERE campaign_id=%s", (issued.json()["id"],),
        ).fetchone()["id"])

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
        ).fetchone()["n"], 0)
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

    def test_confirmed_app_customer_membership_uses_same_store_customer_id(self):
        customer_id = uuid4()
        self.conn.execute(
            """INSERT INTO store_customers(id,store_id,current_account_id,display_name,status)
               VALUES (%s,%s,%s,'App customer','active')""",
            (customer_id, self.store, self.customer),
        )
        result = self.client.post(f"/stores/{self.store}/memberships", json={
            "name": "Confirmed customer", "phone": "010-8888-7777",
            "store_customer_id": str(customer_id), "customer_confirmed": True,
        })
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["store_customer_id"], str(customer_id))
        directory = self.client.get(f"/stores/{self.store}/crm/customers?identified_only=true")
        self.assertEqual(directory.status_code, 200, directory.text)
        row = next(row for row in directory.json() if row["id"] == str(customer_id))
        self.assertTrue(row["app_linked"])
        self.assertTrue(row["membership_linked"])

    def test_coupon_overview_uses_issued_and_paid_records(self):
        member = self.register("010-1234-9999")
        coupon_id = self.issue_discount(member["membership_id"])
        url = f"/stores/{self.store}/memberships/coupons"
        before = self.client.get(url)
        self.assertEqual(before.status_code, 200, before.text)
        self.assertEqual(before.json()["issued_total"], 1)
        self.assertEqual(before.json()["available_total"], 1)
        self.assertEqual(before.json()["used_today"], 0)
        self.assertEqual(before.json()["coupons"][0]["display_status"], "available")
        visit, order, participant = self.order(member["store_customer_id"], 10000, "campaign-coupon")
        self.pay(visit, order, participant, "9000", "campaign-coupon-pay",
                 coupon_id=coupon_id)
        after = self.client.get(url)
        self.assertEqual(after.status_code, 200, after.text)
        self.assertEqual(after.json()["issued_total"], 1)
        self.assertEqual(after.json()["available_total"], 0)
        self.assertEqual(after.json()["used_today"], 1)
        self.assertEqual(after.json()["coupons"][0]["display_status"], "used")
        self.assertEqual(self.client.get(f"/stores/{self.other_store}/memberships/coupons").status_code, 403)

    def test_manual_coupon_issue_idempotency_and_pos_redemption(self):
        member = self.register("010-1234-9911")
        listing = self.client.get(f"/stores/{self.store}/memberships")
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertIn(member["membership_id"], [item["membership_id"] for item in listing.json()["members"]])
        url, body, issued = self.campaign_coupon(member["membership_id"])
        self.assertEqual(issued.status_code, 201, issued.text)
        self.assertEqual(issued.json()["status"], "active")
        campaign_id = issued.json()["id"]
        coupon_id = str(self.conn.execute(
            "SELECT id FROM issued_coupons WHERE campaign_id=%s AND membership_id=%s",
            (campaign_id, member["membership_id"]),
        ).fetchone()["id"])
        self.assertEqual(self.client.post(url, json=body).json()["id"], campaign_id)
        changed = self.client.post(url, json={**body, "coupon": {**body["coupon"], "discount_amount": 3000}})
        self.assertEqual(changed.status_code, 409, changed.text)
        self.assertEqual(changed.json()["error"]["code"], "CAMPAIGN_REQUEST_KEY_CONFLICT")
        self.assertEqual(self.client.post(url, json={**body, "request_key": str(uuid4()),
            "member_ids": [str(uuid4())]}).status_code, 404)
        self.assertEqual(self.client.post(url, json={**body, "request_key": str(uuid4()),
            "coupon": {**body["coupon"], "minimum_payment_amount": 2000}}).status_code, 422)
        self.assertEqual(self.client.post(url, json={**body, "request_key": str(uuid4()),
            "ends_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}).status_code, 422)
        self.assertEqual(self.client.post(
            f"/stores/{self.other_store}/campaigns", json=body,
        ).status_code, 403)
        available = self.client.get(f"/stores/{self.store}/memberships/{member['membership_id']}").json()["coupons"]
        self.assertTrue(any(c["coupon_id"] == coupon_id and c["discount_amount"] == 2500 for c in available))
        visit, order, participant = self.order(member["store_customer_id"], 20000, "manual-coupon")
        payment = self.pay(visit, order, participant, "17500", "manual-coupon-pay", coupon_id=coupon_id)
        benefit = self.conn.execute(
            "SELECT coupon_discount FROM payment_benefits WHERE payment_id=%s", (payment,),
        ).fetchone()
        self.assertEqual(benefit["coupon_discount"], 2500)
        self.assertEqual(self.client.get(f"/stores/{self.store}/memberships/coupons").json()["coupons"][0]["name"], "단골 감사")
        refund = self.client.post(
            f"/stores/{self.store}/visits/{visit}/orders/{order}/payments/{payment}/refunds",
            json={"source_key": "manual-coupon-refund", "amount": "17500", "reason": "결제 취소"},
        )
        self.assertEqual(refund.status_code, 201, refund.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (coupon_id,),
        ).fetchone()["status"], "available")

    def test_manual_coupon_checkout_uses_issued_amount(self):
        member = self.register("010-1234-9912")
        _, _, issued = self.campaign_coupon(member["membership_id"])
        self.assertEqual(issued.status_code, 201, issued.text)
        coupon_id = str(self.conn.execute(
            "SELECT id FROM issued_coupons WHERE campaign_id=%s", (issued.json()["id"],),
        ).fetchone()["id"])
        visit, _, participant = self.order(member["store_customer_id"], 20000, "manual-checkout")
        checkout = self.client.post(f"/stores/{self.store}/visits/{visit}/checkout", json={
            "source_key": "manual-checkout-pay", "mode": "full", "method_code": "card",
            "visit_customer_id": participant, "coupon_id": coupon_id,
        })
        self.assertEqual(checkout.status_code, 201, checkout.text)
        self.assertEqual(checkout.json()["amount"], "17500.00")
        self.assertEqual(checkout.json()["discount_amount"], 2500)

    def test_ten_million_minimum_with_five_million_discount(self):
        member = self.register("010-1234-9915")
        issued = self.client.post(f"/stores/{self.store}/campaigns", json={
            "request_key": str(uuid4()), "title": "고액 메뉴 할인", "description": "매장 회원 전용",
            "starts_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "ends_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
            "coupon": {"name": "500만원 할인", "discount_amount": 5000000,
                       "minimum_payment_amount": 10000000},
            "member_ids": [member["membership_id"]],
        })
        self.assertEqual(issued.status_code, 201, issued.text)
        coupon = self.conn.execute(
            "SELECT id FROM issued_coupons WHERE campaign_id=%s", (issued.json()["id"],),
        ).fetchone()
        visit, order, participant = self.order(member["store_customer_id"], 10000000, "large-coupon")
        payment_id = self.pay(visit, order, participant, "5000000", "large-coupon-pay", coupon_id=str(coupon["id"]))
        benefit = self.conn.execute(
            "SELECT coupon_discount FROM payment_benefits WHERE payment_id=%s", (payment_id,),
        ).fetchone()
        self.assertEqual(benefit["coupon_discount"], 5000000)
        self.assertEqual(self.conn.execute(
            "SELECT net_amount FROM sales_orders WHERE id=%s", (order,),
        ).fetchone()["net_amount"], 5000000)

    def test_delete_unspent_coupon_hides_it_and_blocks_pos(self):
        member = self.register("010-1234-9916")
        _, _, campaign = self.campaign_coupon(member["membership_id"])
        self.assertEqual(campaign.status_code, 201, campaign.text)
        coupon_id = str(self.conn.execute(
            "SELECT id FROM issued_coupons WHERE campaign_id=%s", (campaign.json()["id"],),
        ).fetchone()["id"])
        path = f"/stores/{self.store}/memberships/coupons/{coupon_id}"
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (coupon_id,),
        ).fetchone()["status"], "revoked")
        listing = self.client.get(f"/stores/{self.store}/memberships/coupons").json()
        self.assertEqual(listing["issued_total"], 0)
        self.assertFalse(any(row["coupon_id"] == coupon_id for row in listing["coupons"]))
        self.assertFalse(any(row["coupon_id"] == coupon_id for row in self.client.get(
            f"/stores/{self.store}/memberships/{member['membership_id']}",
        ).json()["coupons"]))
        visit, order, participant = self.order(member["store_customer_id"], 20000, "deleted-coupon")
        denied = self.client.post(f"/stores/{self.store}/visits/{visit}/orders/{order}/payments", json={
            "source_key": "deleted-coupon-pay", "amount": "17500", "method_code": "cash",
            "visit_customer_id": participant, "coupon_id": coupon_id,
        })
        self.assertEqual(denied.status_code, 409, denied.text)
        self.assertEqual(denied.json()["error"]["code"], "COUPON_UNAVAILABLE")
        self.assertEqual(self.client.delete(f"/stores/{self.other_store}/memberships/coupons/{coupon_id}").status_code, 403)

    def test_delete_campaign_revokes_unspent_and_preserves_used_refund_history(self):
        first = self.register("010-1234-9917")
        second = self.register("010-1234-9918")
        _, _, created = self.campaign_coupon(first["membership_id"])
        self.assertEqual(created.status_code, 201, created.text)
        campaign_id = created.json()["id"]
        issued_more = self.client.post(f"/stores/{self.store}/campaigns/{campaign_id}/issue", json={
            "coupon": {"name": "단골 감사", "discount_amount": 2500, "minimum_payment_amount": 15000},
            "member_ids": [second["membership_id"]],
        })
        self.assertEqual(issued_more.status_code, 200, issued_more.text)
        coupons = self.conn.execute(
            "SELECT id,membership_id FROM issued_coupons WHERE campaign_id=%s", (campaign_id,),
        ).fetchall()
        first_coupon = next(row["id"] for row in coupons if str(row["membership_id"]) == first["membership_id"])
        second_coupon = next(row["id"] for row in coupons if str(row["membership_id"]) == second["membership_id"])
        visit, order, participant = self.order(first["store_customer_id"], 20000, "cancel-campaign")
        payment = self.pay(visit, order, participant, "17500", "cancel-campaign-pay", coupon_id=str(first_coupon))
        self.assertEqual(self.client.delete(f"/stores/{self.store}/memberships/coupons/{first_coupon}").status_code, 409)
        self.assertEqual(self.client.delete(f"/stores/{self.store}/campaigns/{campaign_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/stores/{self.store}/campaigns").json()["total"], 0)
        statuses = self.conn.execute(
            "SELECT id,status FROM issued_coupons WHERE campaign_id=%s", (campaign_id,),
        ).fetchall()
        self.assertEqual({str(row["id"]): row["status"] for row in statuses},
                         {str(first_coupon): "used", str(second_coupon): "revoked"})
        refund = self.client.post(
            f"/stores/{self.store}/visits/{visit}/orders/{order}/payments/{payment}/refunds",
            json={"source_key": "cancel-campaign-refund", "amount": "17500", "reason": "결제 취소"},
        )
        self.assertEqual(refund.status_code, 201, refund.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (first_coupon,),
        ).fetchone()["status"], "revoked")

    def test_draft_campaign_issue_and_future_coupon_restriction(self):
        member = self.register("010-1234-9913")
        another = self.register("010-1234-9914")
        base = f"/stores/{self.store}/campaigns"
        terms = {"name": "다음 주 할인", "discount_amount": 2500, "minimum_payment_amount": 15000}
        draft = self.client.post(base, json={
            "request_key": str(uuid4()), "title": "다음 주 행사", "description": "매장 회원 전용",
            "starts_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "ends_at": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "coupon": terms, "member_ids": [],
        })
        self.assertEqual(draft.status_code, 201, draft.text)
        self.assertEqual(draft.json()["status"], "draft")
        path = f"{base}/{draft.json()['id']}/issue"
        body = {"coupon": terms, "member_ids": [member["membership_id"]]}
        first = self.client.post(path, json=body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["issued_count"], 1)
        self.assertEqual(self.client.post(path, json=body).json()["issued_count"], 1)
        self.assertEqual(self.client.post(path, json={"coupon": {**terms, "discount_amount": 3000},
            "member_ids": [another["membership_id"]]}).status_code, 409)
        expanded = self.client.post(path, json={"coupon": terms,
            "member_ids": [member["membership_id"], another["membership_id"]]})
        self.assertEqual(expanded.status_code, 200, expanded.text)
        self.assertEqual(expanded.json()["issued_count"], 2)
        coupons = self.client.get(f"/stores/{self.store}/memberships/coupons").json()["coupons"]
        scheduled = next(item for item in coupons if item["campaign_id"] == draft.json()["id"])
        self.assertEqual(scheduled["display_status"], "upcoming")
        self.assertFalse(any(item["coupon_id"] == scheduled["coupon_id"] for item in self.client.get(
            f"/stores/{self.store}/memberships/{scheduled['membership_id']}",
        ).json()["coupons"]))
        scheduled_customer = self.conn.execute(
            "SELECT store_customer_id FROM store_memberships WHERE id=%s", (scheduled["membership_id"],),
        ).fetchone()["store_customer_id"]
        visit, order, participant = self.order(str(scheduled_customer), 20000, "future-coupon")
        too_early = self.client.post(f"/stores/{self.store}/visits/{visit}/orders/{order}/payments", json={
            "source_key": "future-coupon-pay", "amount": "17500", "method_code": "cash",
            "visit_customer_id": participant, "coupon_id": scheduled["coupon_id"],
        })
        self.assertEqual(too_early.status_code, 409, too_early.text)
        self.assertEqual(too_early.json()["error"]["code"], "COUPON_UNAVAILABLE")
        self.assertEqual(self.client.post(f"/stores/{self.other_store}/campaigns/{draft.json()['id']}/issue",
            json=body).status_code, 403)

    def test_coupon_payment_partial_then_full_refund(self):
        member = self.register()
        coupon_id = self.issue_discount(member["membership_id"])
        visit, order, participant = self.order(member["store_customer_id"], 20000, "coupon")
        payment = self.pay(visit, order, participant, "19000", "coupon-pay",
                           coupon_id=coupon_id)
        self.assertEqual(self.conn.execute(
            "SELECT net_amount FROM sales_orders WHERE id=%s", (order,),
        ).fetchone()["net_amount"], 19000)
        refund_url = f"/stores/{self.store}/visits/{visit}/orders/{order}/payments/{payment}/refunds"
        partial = self.client.post(refund_url, json={
            "source_key": "coupon-refund-1", "amount": "5000", "reason": "부분 취소",
        })
        self.assertEqual(partial.status_code, 201, partial.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (coupon_id,),
        ).fetchone()["status"], "used")
        full = self.client.post(refund_url, json={
            "source_key": "coupon-refund-2", "amount": "14000", "reason": "잔액 취소",
        })
        self.assertEqual(full.status_code, 201, full.text)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM issued_coupons WHERE id=%s", (coupon_id,),
        ).fetchone()["status"], "available")
        self.assertEqual(self.client.get(
            f"/stores/{self.store}/memberships/{member['membership_id']}",
        ).json()["points_balance"], 0)

    def test_spent_points_can_go_negative_after_original_refund(self):
        member = self.register()
        visit1, order1, participant1 = self.order(member["store_customer_id"], 50000, "earn")
        payment1 = self.pay(visit1, order1, participant1, "50000", "earn-pay")
        self.assertEqual(self.client.post(f"/stores/{self.store}/visits/{visit1}/depart").status_code, 200)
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

    def test_coupon_and_points_stack_at_configured_earn_rate(self):
        member = self.register()
        coupon_id = self.issue_discount(member["membership_id"])
        settings = f"/stores/{self.store}/memberships/settings"
        self.assertEqual(self.client.get(settings).json()["earn_rate_bps"], 100)
        self.assertEqual(self.client.patch(settings, json={"earn_rate_bps": 125}).status_code, 200)
        visit, order, participant = self.order(member["store_customer_id"], 50000, "stack-earn")
        self.pay(visit, order, participant, "50000", "stack-earn-payment")
        self.assertEqual(self.client.post(f"/stores/{self.store}/visits/{visit}/depart").status_code, 200)
        visit, order, participant = self.order(member["store_customer_id"], 20000, "stack-spend")
        payment = self.pay(visit, order, participant, "18500", "stack-spend-payment",
                           points_to_use=500, coupon_id=coupon_id)
        benefit = self.conn.execute(
            """SELECT coupon_discount,points_spent,points_earned,earn_rate_bps
               FROM payment_benefits WHERE payment_id=%s""", (payment,),
        ).fetchone()
        self.assertEqual(tuple(benefit.values()), (1000, 500, 231, 125))

    def test_existing_anonymous_visit_can_attach_member_once(self):
        member = self.register()
        visit = self.client.post(f"/stores/{self.store}/visits/walk-in", json={
            "source_key": "anonymous-member-link", "table_id": str(self.table), "party_size": 1,
        })
        self.assertEqual(visit.status_code, 201, visit.text)
        url = f"/stores/{self.store}/visits/{visit.json()['visit_id']}/members"
        body = {"membership_id": member["membership_id"]}
        result = self.client.post(url, json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["store_customer_id"], member["store_customer_id"])
        self.assertEqual(self.client.post(url, json=body).json(), result.json())

    def test_multi_order_checkout_records_benefits_on_the_selected_order_once(self):
        member = self.register()
        coupon_id = self.issue_discount(member["membership_id"])
        earned_visit, earned_order, payer = self.order(member["store_customer_id"], 200000, "checkout-earn")
        self.pay(earned_visit, earned_order, payer, "200000", "checkout-earn-pay")
        self.assertEqual(self.client.post(f"/stores/{self.store}/visits/{earned_visit}/depart").status_code, 200)
        visit, selected_order, payer = self.order(member["store_customer_id"], 20000, "checkout-benefit")
        base = f"/stores/{self.store}/visits/{visit}"
        menu_id = self.client.get(base).json()["orders"][0]["items"][0]["menu_item_id"]
        additional = self.client.post(base + "/orders", json={
            "source_key": "checkout-additional-order", "items": [{"menu_item_id": menu_id, "quantity": 1}],
        })
        self.assertEqual(additional.status_code, 201, additional.text)
        body = {"source_key": "checkout-benefits", "mode": "full", "method_code": "card",
                "visit_customer_id": payer, "points_to_use": 2000, "coupon_id": coupon_id,
                "benefit_order_id": selected_order}
        result = self.client.post(base + "/checkout", json=body)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["amount"], "37000.00")
        self.assertEqual(self.client.post(base + "/checkout", json=body).json(), result.json())
        rows = self.conn.execute(
            """SELECT p.order_id,b.points_spent,b.coupon_discount FROM payment_benefits b
               JOIN payments p ON (p.id,p.store_id)=(b.payment_id,b.store_id)
               JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
               WHERE o.visit_id=%s ORDER BY b.points_spent DESC""", (visit,),
        ).fetchall()
        self.assertEqual([(row["points_spent"], row["coupon_discount"]) for row in rows], [(2000, 1000), (0, 0)])
        self.assertEqual(str(rows[0]["order_id"]), selected_order)

    def test_split_payment_rejects_second_benefit_and_retry_changes(self):
        member = self.register()
        coupon_id = self.issue_discount(member["membership_id"])
        visit, order, participant = self.order(member["store_customer_id"], 20000, "split")
        url = f"/stores/{self.store}/visits/{visit}/orders/{order}/payments"
        first = {"source_key": "split-first", "amount": "10000", "method_code": "cash",
                 "visit_customer_id": participant, "coupon_id": coupon_id}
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
