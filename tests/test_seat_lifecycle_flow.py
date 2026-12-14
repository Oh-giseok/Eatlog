"""Cross customer/store flow: explicit rewait and walk-in visit/POS lifecycle."""

import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from eatlog_api import auth
from eatlog_api.domains.booking.booking_storage import load_registered_floor_plan, pos_business_date
from tests import test_store_waitlist_calls as waitlist_fixture


class SeatLifecycleFlowTests(unittest.TestCase):
    def setUp(self):
        waitlist_fixture.StoreWaitlistCallTests.setUp(self)

    def add_menu(self, name, price, store_id=None, active=True):
        menu_id = uuid4()
        self.conn.execute(
            """INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active)
               VALUES (%s,%s,%s,%s,'KRW',%s)""",
            (menu_id, store_id or self.store, name, price, active),
        )
        return menu_id

    def switch_account(self, account_id):
        token = uuid4().hex
        self.conn.execute(
            "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (auth.digest(token), account_id, self.now + timedelta(hours=1)),
        )
        self.client.cookies.set(auth.COOKIE, token)

    def test_preregistered_arrivals_keep_numbers_and_expire_only_by_staff(self):
        base = f"/stores/{self.store}/visits/arrivals"
        form = {"source_key": "reception-1", "party_size": 2, "display_name": "Reception test"}
        first = self.client.post(base, json=form)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(self.client.post(base, json=form).json(), first.json())
        waiting = self.client.post(f"/stores/{self.store}/waitlist", json={
            "request_key": str(uuid4()), "party_size": 2,
        })
        self.assertEqual(waiting.status_code, 201, waiting.text)
        second = self.client.post(base, json={**form, "source_key": "reception-2"})
        self.assertEqual(second.status_code, 201, second.text)
        rows = self.client.get(base)
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual([(r["kind"], r["receipt_number"], r["kind_number"]) for r in rows.json()],
                         [("walk_in", 1, 1), ("waitlist", 2, 1), ("walk_in", 3, 2)])
        self.assertEqual([r["receipt_label"] for r in rows.json()],
                         ["1 | 현장 01", "2 | 웨이팅 01", "3 | 현장 02"])
        url = f"{base}/{first.json()['id']}"
        called = self.client.post(url + "/call", json={"table_id": str(self.table)})
        self.assertEqual(called.status_code, 200, called.text)
        self.assertEqual(self.client.post(url + "/call-expire").status_code, 409)
        self.conn.execute(
            """UPDATE pos_arrivals SET called_at=%s,call_expires_at=%s WHERE id=%s""",
            (self.now - timedelta(minutes=11), self.now - timedelta(minutes=1), first.json()["id"]),
        )
        self.assertEqual(self.client.post(url + "/admit").status_code, 409)
        held = self.client.get(f"/stores/{self.store}/visits/tables").json()[0]
        self.assertEqual(held["pos_state"], "held")
        expired = self.client.post(url + "/call-expire")
        self.assertEqual(expired.status_code, 200, expired.text)
        self.assertEqual(expired.json()["receipt_number"], 1)
        self.assertEqual(self.client.post(url + "/call", json={"table_id": str(self.table)}).status_code, 409)
        url2 = f"{base}/{second.json()['id']}"
        self.assertEqual(self.client.post(url2 + "/call", json={"table_id": str(self.table)}).status_code, 200)
        admitted = self.client.post(url2 + "/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertEqual(self.client.post(url2 + "/admit").json(), admitted.json())
        self.assertEqual(self.client.get(base).json()[0]["receipt_number"], 3)

    def test_checkout_and_item_refund_keep_visit_and_protect_stale_order(self):
        endpoint = f"/stores/{self.store}/visits"
        visit = self.client.post(endpoint + "/walk-in", json={
            "source_key": "checkout-visit", "table_id": str(self.table), "party_size": 2,
        }).json()
        base = f"{endpoint}/{visit['visit_id']}"
        menu = self.add_menu("Checkout menu", "10000.00")
        line = {"menu_item_id": str(menu), "quantity": 1}
        order = self.client.post(base + "/orders", json={"source_key": "order-one", "items": [line]}).json()
        order_url = f"{base}/orders/{order['order_id']}"
        edit = self.client.patch(order_url, json={
            "source_key": "first-edit", "expected_revision": 0, "items": [{**line, "quantity": 2}],
        })
        self.assertEqual(edit.status_code, 200, edit.text)
        self.assertEqual(edit.json()["revision"], 1)
        stale = self.client.post(order_url + "/cancel", json={"source_key": "stale-cancel", "expected_revision": 0})
        self.assertEqual(stale.json()["error"]["code"], "ORDER_REVISION_CONFLICT")
        self.assertEqual(self.client.post(base + "/orders", json={
            "source_key": "order-two", "items": [line],
        }).status_code, 201)
        split = {"source_key": "visit-split", "mode": "split", "amount": "25000", "method_code": "card"}
        checked = self.client.post(base + "/checkout", json=split)
        self.assertEqual(checked.status_code, 201, checked.text)
        self.assertEqual(len(checked.json()["payments"]), 2)
        self.assertEqual(checked.json()["remaining_amount"], "5000.00")
        self.assertEqual(self.client.post(base + "/checkout", json=split).json(), checked.json())
        self.assertEqual(self.client.post(base + "/orders", json={
            "source_key": "order-during-split", "items": [line],
        }).status_code, 201)
        full = self.client.post(base + "/checkout", json={
            "source_key": "visit-full", "mode": "full", "method_code": "cash",
        })
        self.assertEqual(full.status_code, 201, full.text)
        self.assertEqual(full.json()["amount"], "15000.00")
        self.assertEqual(full.json()["remaining_amount"], "0.00")
        detail = self.client.get(base).json()
        second_order = detail["orders"][1]
        item = second_order["items"][0]
        self.assertEqual(len(item["payment_allocations"]), 2)
        refund_url = f"{base}/orders/{second_order['id']}/items/{item['id']}/refunds"
        refund = {"source_key": "refund-item", "amount": "7500", "reason": "Item refund"}
        posted = self.client.post(refund_url, json=refund)
        self.assertEqual(posted.status_code, 201, posted.text)
        self.assertEqual(len(posted.json()["refunds"]), 2)
        self.assertEqual(self.client.post(refund_url, json=refund).json(), posted.json())
        denied = self.client.post(refund_url, json={**refund, "source_key": "excess", "amount": "2600"})
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(self.client.get(base).json()["visit"]["status"], "arrived")

    def test_legacy_payment_is_not_assigned_to_menu_retroactively(self):
        visits = f"/stores/{self.store}/visits"
        visit = self.client.post(visits + "/walk-in", json={
            "source_key": "legacy-payment-visit", "table_id": str(self.table), "party_size": 1,
        }).json()["visit_id"]
        base = f"{visits}/{visit}"
        menu = self.add_menu("Legacy menu", "10000")
        order = self.client.post(base + "/orders", json={
            "source_key": "legacy-menu", "items": [{"menu_item_id": str(menu), "quantity": 1}],
        }).json()["order_id"]
        payment_id = uuid4()
        self.conn.execute(
            """INSERT INTO payments(id,store_id,order_id,amount,currency,method_code,status,paid_at)
               VALUES (%s,%s,%s,10000,'KRW','cash','paid',%s)""", (payment_id, self.store, order, self.now),
        )
        self.conn.execute("UPDATE sales_orders SET status='paid' WHERE id=%s", (order,))
        detail = self.client.get(base).json()["orders"][0]
        self.assertFalse(detail["menu_refund_supported"])
        order_url = f"{base}/orders/{order}"
        refused = self.client.post(f"{order_url}/items/{detail['items'][0]['id']}/refunds", json={
            "source_key": "legacy-item-refund", "reason": "Legacy payment",
        })
        self.assertEqual(refused.json()["error"]["code"], "REFUND_ITEM_ALLOCATION_UNAVAILABLE")
        refund = self.client.post(f"{order_url}/payments/{payment_id}/refunds", json={
            "source_key": "legacy-payment-refund", "reason": "Legacy payment", "amount": "1000",
        })
        self.assertEqual(refund.status_code, 201, refund.text)

    def test_unpaid_line_can_be_removed_after_a_split_without_changing_paid_line(self):
        base = f"/stores/{self.store}/visits"
        visit = self.client.post(base + "/walk-in", json={
            "source_key": "unpaid-line-visit", "table_id": str(self.table), "party_size": 1,
        }).json()["visit_id"]
        base += "/" + visit
        menus = [self.add_menu("Split menu", "10000") for _ in range(2)]
        order_id = self.client.post(base + "/orders", json={
            "source_key": "unpaid-line-order", "items": [{"menu_item_id": str(menu), "quantity": 1} for menu in menus],
        }).json()["order_id"]
        order_url = f"{base}/orders/{order_id}"
        paid = self.client.post(order_url + "/payments", json={
            "source_key": "unpaid-line-split", "amount": "10000", "method_code": "card",
        })
        self.assertEqual(paid.status_code, 201, paid.text)
        order = self.client.get(base).json()["orders"][0]
        paid_item, unpaid_item = order["items"]
        self.assertEqual(paid_item["paid_cash_amount"], "10000.00")
        denied = self.client.patch(f"{order_url}/items/{paid_item['id']}", json={
            "source_key": "delete-paid-line", "expected_revision": order["revision"], "quantity": 0,
        })
        self.assertEqual(denied.json()["error"]["code"], "ORDER_ITEM_HAS_PAYMENT")
        removed = self.client.patch(f"{order_url}/items/{unpaid_item['id']}", json={
            "source_key": "delete-unpaid-line", "expected_revision": order["revision"], "quantity": 0,
        })
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["status"], "paid")
        detail = self.client.get(base).json()
        self.assertEqual(detail["remaining_by_currency"]["KRW"], "0.00")
        self.assertEqual(detail["orders"][0]["items"][0]["paid_cash_amount"], "10000.00")
        self.assertEqual(detail["orders"][0]["items"][1]["status"], "cancelled")

    def test_business_date_keeps_overnight_receipts_until_closing(self):
        self.conn.execute("DELETE FROM operating_hours WHERE store_id=%s", (self.store,))
        self.conn.execute(
            """INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
               VALUES (%s,%s,0,'open','18:00','02:00',true)""", (uuid4(), self.store),
        )
        before = datetime(2026, 12, 8, 1, 59, tzinfo=UTC)
        at_close = before + timedelta(minutes=1)
        self.assertEqual(pos_business_date(self.conn, self.store, before).isoformat(), "2026-12-07")
        self.assertEqual(pos_business_date(self.conn, self.store, at_close).isoformat(), "2026-12-08")

    def test_reservation_call_can_use_alternative_without_releasing_current_visit(self):
        visit_id, reservation_id, alternative = uuid4(), uuid4(), uuid4()
        self.conn.execute(
            """INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity)
               VALUES (%s,%s,'table','T2',1,4)""", (alternative, self.store),
        )
        self.conn.execute(
            """INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
               VALUES (%s,%s,%s,%s,20,0,10,10,0,'rectangle')""", (uuid4(), self.store, self.plan, alternative),
        )
        self.conn.execute(
            """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,2,'walk_in',%s,'arrived')""", (visit_id, self.store, self.now - timedelta(hours=1)),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,occupied_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'occupied')""",
            (uuid4(), self.store, self.table, self.plan, visit_id, self.now - timedelta(hours=1),
             self.now - timedelta(minutes=10), self.now - timedelta(hours=1)),
        )
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,scheduled_end,status)
               VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
            (reservation_id, self.store, self.customer, self.policy,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=29)),
        )
        self.conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (uuid4(), self.store, self.table, self.plan, reservation_id,
             self.now - timedelta(minutes=1), self.now + timedelta(minutes=29)),
        )
        url = f"/stores/{self.store}/visits/arrivals/{reservation_id}"
        self.assertEqual(self.client.post(url + "/call", json={"table_id": str(self.table)}).status_code, 409)
        called = self.client.post(url + "/call", json={"table_id": str(alternative)})
        self.assertEqual(called.status_code, 200, called.text)
        self.assertEqual(called.json()["table_id"], str(alternative))
        admitted = self.client.post(url + "/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        allocations = self.client.get(f"/stores/{self.store}/visits/tables").json()
        self.assertEqual([table["pos_state"] for table in allocations], ["occupied", "occupied"])
        released = self.client.post(f"/stores/{self.store}/visits/{visit_id}/cancel",
                                    json={"reason": "Left without ordering"})
        self.assertEqual(released.status_code, 200, released.text)
        late_reservation = uuid4()
        self.conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,scheduled_end,status)
               VALUES (%s,%s,%s,%s,2,%s,%s,'grace_expired')""",
            (late_reservation, self.store, self.customer, self.policy,
             self.now - timedelta(minutes=10), self.now + timedelta(minutes=20)),
        )
        late_url = f"/stores/{self.store}/visits/arrivals/{late_reservation}"
        called = self.client.post(late_url + "/call", json={"table_id": str(self.table)})
        self.assertEqual(called.status_code, 200, called.text)
        self.assertEqual(self.client.post(late_url + "/call-expire").status_code, 409)
        self.conn.execute(
            "UPDATE pos_arrivals SET called_at=%s,call_expires_at=%s WHERE reservation_id=%s",
            (self.now - timedelta(minutes=11), self.now - timedelta(minutes=1), late_reservation),
        )
        reservation_url = f"/stores/{self.store}/reservations/{late_reservation}"
        self.assertEqual(self.client.post(reservation_url + "/admit", json={}).status_code, 409)
        self.assertEqual(self.client.post(reservation_url + "/no-show", json={"reason": "Test"}).status_code, 409)
        expired = self.client.post(late_url + "/call-expire")
        self.assertEqual(expired.status_code, 200, expired.text)
        self.assertEqual(expired.json()["cancellation_reason"], "call_deadline_elapsed")
        self.assertEqual(self.client.post(late_url + "/call", json={"table_id": str(self.table)}).status_code, 409)

    def test_menu_price_is_server_owned_and_retry_uses_saved_snapshot(self):
        visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "menu-visit", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(visit.status_code, 201, visit.text)
        visit_id = visit.json()["visit_id"]
        menu = self.add_menu("식사", "10000.00")
        foreign_menu = self.add_menu("다른 매장", "1.00", self.other_store)
        inactive_menu = self.add_menu("판매 중지", "1.00", active=False)
        url = f"/stores/{self.store}/visits/{visit_id}/orders"
        request = {"source_key": "menu-order", "items": [{"menu_item_id": str(menu), "quantity": 2}]}
        self.assertEqual(self.client.post(url, json={**request, "items": [
            {"menu_item_id": str(menu), "quantity": 2, "unit_price": "1.00"}]}).status_code, 422)
        for unavailable in (foreign_menu, inactive_menu):
            denied = self.client.post(url, json={"source_key": str(uuid4()),
                                                "items": [{"menu_item_id": str(unavailable), "quantity": 1}]})
            self.assertEqual(denied.status_code, 409, denied.text)
            self.assertEqual(denied.json()["error"]["code"], "MENU_ITEM_UNAVAILABLE")
        placed = self.client.post(url, json=request)
        self.assertEqual(placed.status_code, 201, placed.text)
        self.assertEqual(placed.json()["net_amount"], "20000.00")
        order_id = placed.json()["order_id"]
        snapshot = self.conn.execute(
            "SELECT menu_item_id,name_snapshot,unit_price,discount_amount FROM sales_order_items WHERE order_id=%s",
            (order_id,),
        ).fetchone()
        self.assertEqual(snapshot["menu_item_id"], menu)
        self.assertEqual(str(snapshot["unit_price"]), "10000.00")
        self.assertEqual(snapshot["name_snapshot"], "식사")
        self.assertEqual(str(snapshot["discount_amount"]), "0.00")
        self.conn.execute("UPDATE menu_items SET current_price=12000 WHERE id=%s", (menu,))
        retry = self.client.post(url, json=request)
        self.assertEqual(retry.json()["order_id"], order_id)
        self.assertEqual(retry.json()["net_amount"], "20000.00")
        changed = self.client.post(url, json={**request, "items": [
            {"menu_item_id": str(menu), "quantity": 1}]})
        self.assertEqual(changed.status_code, 409)
        fresh = self.client.post(url, json={**request, "source_key": "new-price-order"})
        self.assertEqual(fresh.status_code, 201, fresh.text)
        self.assertEqual(fresh.json()["net_amount"], "24000.00")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM sales_orders WHERE visit_id=%s", (visit_id,),
        ).fetchone()["n"], 2)

    def test_last_payment_keeps_table_until_staff_departs(self):
        visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "auto-close-visit", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(visit.status_code, 201, visit.text)
        visit_id = visit.json()["visit_id"]
        menu = self.add_menu("결제 테스트", "10000.00")
        orders = []
        for number in (1, 2):
            result = self.client.post(f"/stores/{self.store}/visits/{visit_id}/orders", json={
                "source_key": f"auto-close-order-{number}",
                "items": [{"menu_item_id": str(menu), "quantity": 1}],
            })
            self.assertEqual(result.status_code, 201, result.text)
            orders.append(result.json()["order_id"])
        def pay(order_id, number):
            return self.client.post(
                f"/stores/{self.store}/visits/{visit_id}/orders/{order_id}/payments",
                json={"source_key": f"auto-close-payment-{number}", "amount": "10000.00",
                      "method_code": "card"},
            )
        first = pay(orders[0], 1)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertFalse(first.json()["visit_completed"])
        occupied = next(row for row in self.client.get(f"/stores/{self.store}/visits/tables").json()
                        if row["table_id"] == str(self.table))
        self.assertTrue(occupied["is_occupied"])
        second = pay(orders[1], 2)
        self.assertEqual(second.status_code, 201, second.text)
        self.assertFalse(second.json()["visit_completed"])
        self.assertEqual(self.conn.execute("SELECT status FROM visits WHERE id=%s", (visit_id,)).fetchone()["status"], "arrived")
        added = self.client.post(f"/stores/{self.store}/visits/{visit_id}/orders", json={
            "source_key": "after-payment-order", "items": [{"menu_item_id": str(menu), "quantity": 1}],
        })
        self.assertEqual(added.status_code, 201, added.text)
        departure_url = f"/stores/{self.store}/visits/{visit_id}/depart"
        self.assertEqual(self.client.post(departure_url).status_code, 409)
        self.assertEqual(pay(added.json()["order_id"], 3).status_code, 201)
        self.assertEqual(self.client.post(departure_url).status_code, 200)
        released = next(row for row in self.client.get(f"/stores/{self.store}/visits/tables").json()
                        if row["table_id"] == str(self.table))
        self.assertFalse(released["is_occupied"])
        self.assertEqual(self.conn.execute("SELECT status FROM visits WHERE id=%s", (visit_id,)).fetchone()["status"], "completed")
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM visit_events WHERE visit_id=%s AND event_type='visit_departed'", (visit_id,)).fetchone()["n"], 1)
        replay = pay(orders[1], 2)
        self.assertEqual(replay.json()["payment_id"], second.json()["payment_id"])
        self.assertTrue(replay.json()["visit_completed"])
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM payments WHERE store_id=%s AND source_key='auto-close-payment-2'", (self.store,)).fetchone()["n"], 1)
        denied = self.client.post(f"/stores/{self.store}/visits/{visit_id}/orders", json={
            "source_key": "after-auto-close", "items": [{"menu_item_id": str(menu), "quantity": 1}],
        })
        self.assertEqual(denied.status_code, 409, denied.text)

    def test_refund_retries_limit_and_store_net_report(self):
        visit = self.client.post(f"/stores/{self.store}/visits/walk-in", json={
            "source_key": "refund-visit", "table_id": str(self.table), "party_size": 1,
        })
        self.assertEqual(visit.status_code, 201, visit.text)
        visit_id = visit.json()["visit_id"]
        menu = self.add_menu("환불 테스트", "10000.00")
        order = self.client.post(f"/stores/{self.store}/visits/{visit_id}/orders", json={
            "source_key": "refund-order", "items": [{"menu_item_id": str(menu), "quantity": 1}],
        })
        self.assertEqual(order.status_code, 201, order.text)
        order_id = order.json()["order_id"]
        payment = self.client.post(
            f"/stores/{self.store}/visits/{visit_id}/orders/{order_id}/payments",
            json={"source_key": "refund-payment", "amount": "10000.00", "method_code": "card"},
        )
        self.assertEqual(payment.status_code, 201, payment.text)
        payment_id = payment.json()["payment_id"]
        url = f"/stores/{self.store}/visits/{visit_id}/orders/{order_id}/payments/{payment_id}/refunds"
        first = {"source_key": "refund-part", "amount": "4000.00", "reason": "테스트 부분 환불"}
        result = self.client.post(url, json=first)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(self.client.post(url, json=first).json()["refund_id"], result.json()["refund_id"])
        self.assertEqual(self.client.post(url, json={**first, "amount": "3000.00"}).status_code, 409)
        self.assertEqual(self.client.post(url, json={**first, "source_key": "refund-excess",
                                                      "amount": "6000.01"}).status_code, 409)
        self.assertEqual(self.client.post(url.replace(str(self.store), str(self.other_store)),
                                          json={**first, "source_key": "foreign"}).status_code, 403)
        final = self.client.post(url, json={**first, "source_key": "refund-rest", "amount": "6000.00"})
        self.assertEqual(final.status_code, 201, final.text)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS count FROM payment_adjustments WHERE payment_id=%s", (payment_id,),
        ).fetchone()["count"], 2)
        pos = self.client.get(f"/stores/{self.store}/visits/{visit_id}")
        self.assertEqual(pos.status_code, 200, pos.text)
        self.assertEqual(pos.json()["orders"][0]["payments"][0]["refundable_amount"], "0.00")
        self.assertEqual(self.conn.execute(
            "SELECT status FROM visits WHERE id=%s", (visit_id,),
        ).fetchone()["status"], "arrived")
        start = (self.now - timedelta(days=1)).isoformat()
        end = (self.now + timedelta(days=1)).isoformat()
        summary = self.client.get(f"/stores/{self.store}/crm/summary", params={"start": start, "end": end})
        self.assertEqual(summary.status_code, 200, summary.text)
        amount = summary.json()["paid_totals_by_currency"][0]
        self.assertEqual(str(amount["paid_amount"]), "10000.00")
        self.assertEqual(str(amount["refund_amount"]), "10000.00")
        self.assertEqual(str(amount["net_amount"]), "0.00")
        daily = self.client.get(f"/stores/{self.store}/crm/daily-report?days=7")
        self.assertEqual(daily.status_code, 200, daily.text)
        self.assertEqual(daily.json()["net_totals_by_currency"][0]["net_amount"], "0.00")
        cancelled = self.client.post(f"/stores/{self.store}/visits/{visit_id}/cancel",
                                     json={"reason": "Fully refunded"})
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/summary",
                                         params={"start": start, "end": end}).json()["visit_count"], 0)

    def test_no_show_counts_and_in_app_notification_ownership(self):
        reservation = uuid4()
        self.conn.execute(
            """INSERT INTO reservations
               (id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,
                scheduled_end,status)
               VALUES (%s,%s,%s,%s,2,%s,%s,'no_show')""",
            (reservation, self.store, self.customer, self.policy,
             self.now, self.now + timedelta(minutes=30)),
        )
        event = uuid4()
        self.conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (%s,%s,%s,'reservation_no_show','no_show',%s)""",
            (event, reservation, self.owner, self.now),
        )
        report = self.client.get(f"/stores/{self.store}/crm/no-show-report?days=7")
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(report.json()["reservation_count"], 1)
        self.assertEqual(report.json()["no_show_count"], 1)
        self.assertEqual(report.json()["grace_expired_count"], 0)
        self.assertEqual(self.client.get(f"/stores/{self.other_store}/crm/no-show-report").status_code, 403)
        self.switch_account(self.customer)
        inbox = self.client.get("/customer/me/notifications")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        self.assertEqual(inbox.json()["unread_count"], 1)
        self.assertEqual(inbox.json()["notifications"][0]["id"], str(event))
        read = self.client.patch(f"/customer/me/notifications/{event}/read")
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual(self.client.patch(f"/customer/me/notifications/{event}/read").status_code, 200)
        self.assertEqual(self.client.get("/customer/me/notifications").json()["unread_count"], 0)
        app_waitlist, anonymous_waitlist = uuid4(), uuid4()
        for entry_id, requester, queue in ((app_waitlist, self.customer, 1),
                                           (anonymous_waitlist, None, 2)):
            self.conn.execute(
                """INSERT INTO waitlist_entries
                   (id,store_id,requested_by_account_id,policy_id,service_date,queue_number,
                    party_size,status,is_active,registered_at,called_at)
                   VALUES (%s,%s,%s,%s,%s,%s,2,'called',true,%s,%s)""",
                (entry_id, self.store, requester, self.policy, self.now.date(), queue,
                 self.now, self.now),
            )
            self.conn.execute(
                """INSERT INTO waitlist_events
                   (id,waitlist_entry_id,actor_account_id,event_type,to_status,occurred_at)
                   VALUES (%s,%s,%s,'waitlist_called','called',%s)""",
                (uuid4(), entry_id, self.owner, self.now),
            )
        inbox = self.client.get("/customer/me/notifications").json()
        self.assertEqual(inbox["unread_count"], 1)
        self.assertTrue(any(item["source_id"] == str(app_waitlist)
                            for item in inbox["notifications"]))
        self.assertFalse(any(item["source_id"] == str(anonymous_waitlist)
                             for item in inbox["notifications"]))

    def test_split_payments_separate_visit_total_from_confirmed_people(self):
        primary_customer = uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'active')",
            (primary_customer, self.store, self.customer),
        )
        visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "split-visit", "table_id": str(self.table), "party_size": 2,
                  "verified_store_customer_id": str(primary_customer)},
        )
        self.assertEqual(visit.status_code, 201, visit.text)
        visit_id = visit.json()["visit_id"]
        primary_participant = self.conn.execute(
            "SELECT id FROM visit_customers WHERE visit_id=%s AND store_customer_id=%s",
            (visit_id, primary_customer),
        ).fetchone()["id"]
        companion_account, companion_customer, companion_participant = uuid4(), uuid4(), uuid4()
        self.conn.execute(
            "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Companion')",
            (companion_account,),
        )
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'active')",
            (companion_customer, self.store, companion_account),
        )
        self.conn.execute(
            """INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,
                      confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
               VALUES (%s,%s,%s,%s,'companion',%s,%s,%s)""",
            (companion_participant, self.store, visit_id, companion_customer,
             self.owner, companion_account, self.now),
        )
        menu = self.add_menu("공유 메뉴", "20000.00")
        order = self.client.post(
            f"/stores/{self.store}/visits/{visit_id}/orders",
            json={"source_key": "split-order", "items": [{"menu_item_id": str(menu), "quantity": 1}]},
        )
        self.assertEqual(order.status_code, 201, order.text)
        order_id = order.json()["order_id"]
        pay_url = f"/stores/{self.store}/visits/{visit_id}/orders/{order_id}/payments"
        first = {"source_key": "split-one", "amount": "8000.00", "method_code": "card",
                 "visit_customer_id": str(primary_participant)}
        second = {"source_key": "split-two", "amount": "7000.00", "method_code": "cash",
                  "visit_customer_id": str(companion_participant)}
        for payload in (first, second):
            result = self.client.post(pay_url, json=payload)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["visit_customer_id"], payload["visit_customer_id"])
        anonymous = {"source_key": "split-anonymous", "amount": "5000.00", "method_code": "cash"}
        last = self.client.post(pay_url, json=anonymous)
        self.assertEqual(last.status_code, 201, last.text)
        self.assertIsNone(last.json()["visit_customer_id"])
        self.assertEqual(self.client.post(pay_url, json=first).json()["payment_id"],
                         self.conn.execute("SELECT id FROM payments WHERE source_key='split-one'").fetchone()["id"].__str__())
        changed = self.client.post(pay_url, json={**first, "visit_customer_id": str(companion_participant)})
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.json()["error"]["code"], "PAYMENT_SOURCE_KEY_CONFLICT")
        excessive = self.client.post(pay_url, json={"source_key": "too-much", "amount": "1.00", "method_code": "cash"})
        self.assertEqual(excessive.status_code, 409)
        self.assertEqual(excessive.json()["error"]["code"], "PAYMENT_EXCEEDS_ORDER")
        wrong_customer = self.client.post(pay_url, json={"source_key": "wrong-person", "amount": "1.00",
                                                      "method_code": "cash", "visit_customer_id": str(uuid4())})
        self.assertEqual(wrong_customer.status_code, 409)
        self.assertEqual(wrong_customer.json()["error"]["code"], "PAYMENT_CUSTOMER_NOT_ON_VISIT")
        crm = self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}")
        self.assertEqual(crm.status_code, 200, crm.text)
        totals = crm.json()["payment_totals_by_currency"][0]
        self.assertEqual((totals["paid_amount"], totals["attributed_amount"],
                          totals["unattributed_amount"]), ("20000.00", "15000.00", "5000.00"))
        per_person = {row["visit_customer_id"]: row["personal_payments"][0]["amount"]
                      for row in crm.json()["customers"]}
        self.assertEqual(per_person[str(primary_participant)], "8000.00")
        self.assertEqual(per_person[str(companion_participant)], "7000.00")
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/customers/{primary_customer}").json()
                         ["personal_payment_totals_by_currency"][0]["amount"], "8000.00")
        self.switch_account(self.customer)
        personal = self.client.get("/customer/me/visits")
        self.assertEqual(personal.status_code, 200, personal.text)
        self.assertEqual(personal.json()[0]["personal_payments"], [{"currency": "KRW", "amount": "8000.00"}])
        self.switch_account(self.owner)
        first_payment_id = self.conn.execute(
            "SELECT id FROM payments WHERE store_id=%s AND source_key='split-one'",
            (self.store,),
        ).fetchone()["id"]
        refunded = self.client.post(
            f"{pay_url}/{first_payment_id}/refunds",
            json={"source_key": "split-first-refund", "amount": "3000.00", "reason": "일부 환불"},
        )
        self.assertEqual(refunded.status_code, 201, refunded.text)
        crm_after = self.client.get(f"/stores/{self.store}/crm/visits/{visit_id}")
        self.assertEqual(crm_after.status_code, 200, crm_after.text)
        remaining = {row["visit_customer_id"]: row["personal_payments"][0]["amount"]
                     for row in crm_after.json()["customers"]}
        self.assertEqual(remaining[str(primary_participant)], "5000.00")
        self.assertEqual(remaining[str(companion_participant)], "7000.00")
        self.assertEqual(self.client.get(f"/stores/{self.store}/crm/customers/{primary_customer}").json()
                         ["personal_payment_totals_by_currency"][0]["amount"], "5000.00")
        self.switch_account(self.customer)
        self.assertEqual(self.client.get("/customer/me/visits").json()[0]["personal_payments"],
                         [{"currency": "KRW", "amount": "5000.00"}])

    def test_order_edit_and_cancel_keep_audit_and_stop_at_first_payment(self):
        store_customer = uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'active')",
            (store_customer, self.store, self.customer),
        )
        visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "edit-visit", "table_id": str(self.table), "party_size": 2,
                  "verified_store_customer_id": str(store_customer)},
        )
        self.assertEqual(visit.status_code, 201, visit.text)
        visit_id = visit.json()["visit_id"]
        participant = self.conn.execute("SELECT id FROM visit_customers WHERE visit_id=%s", (visit_id,)).fetchone()["id"]
        menu = self.add_menu("수정 메뉴", "10000.00")
        order_url = f"/stores/{self.store}/visits/{visit_id}/orders"
        created = self.client.post(
            order_url, json={"source_key": "editable-order",
                             "items": [{"menu_item_id": str(menu), "quantity": 2}]},
        )
        self.assertEqual(created.status_code, 201, created.text)
        order_id = created.json()["order_id"]
        old_item = self.conn.execute("SELECT id FROM sales_order_items WHERE order_id=%s", (order_id,)).fetchone()["id"]
        self.conn.execute(
            """INSERT INTO item_customer_attributions
               (id,store_id,visit_id,order_item_id,visit_customer_id,attribution_kind,confirmed_at)
               VALUES (%s,%s,%s,%s,%s,'personal',%s)""",
            (uuid4(), self.store, visit_id, old_item, participant, self.now),
        )
        self.conn.execute("UPDATE menu_items SET current_price=12000 WHERE id=%s", (menu,))
        edit_url = f"{order_url}/{order_id}"
        edit = {"source_key": "edit-once", "items": [{"menu_item_id": str(menu), "quantity": 1}]}
        edited = self.client.patch(edit_url, json=edit)
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["net_amount"], "12000.00")
        event = self.conn.execute(
            "SELECT before_snapshot,after_snapshot FROM sales_order_events WHERE source_key='edit-once'",
        ).fetchone()
        self.assertEqual(event["before_snapshot"]["net_amount"], "20000.00")
        self.assertEqual(len(event["before_snapshot"]["item_customer_attributions"]), 1)
        self.assertEqual(event["after_snapshot"]["net_amount"], "12000.00")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM item_customer_attributions WHERE order_item_id=%s", (old_item,),
        ).fetchone()["n"], 0)
        self.conn.execute("UPDATE menu_items SET current_price=13000 WHERE id=%s", (menu,))
        self.assertEqual(self.client.patch(edit_url, json=edit).json()["net_amount"], "12000.00")
        changed = self.client.patch(edit_url, json={**edit, "items": [
            {"menu_item_id": str(menu), "quantity": 2}]})
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.json()["error"]["code"], "ORDER_CHANGE_SOURCE_KEY_CONFLICT")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM sales_order_events WHERE order_id=%s", (order_id,),
        ).fetchone()["n"], 1)
        cancelled = self.client.post(f"{edit_url}/cancel", json={"source_key": "cancel-once"})
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(self.client.post(f"{edit_url}/cancel", json={"source_key": "cancel-once"}).json(),
                         cancelled.json())
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM sales_order_events WHERE order_id=%s", (order_id,),
        ).fetchone()["n"], 2)
        self.assertEqual(self.client.post(
            f"{edit_url}/payments", json={"source_key": "cancelled-payment", "amount": "1.00",
                                         "method_code": "cash"},
        ).json()["error"]["code"], "ORDER_CANCELLED")

        paid_order = self.client.post(
            order_url, json={"source_key": "part-paid-order",
                             "items": [{"menu_item_id": str(menu), "quantity": 1}]},
        )
        self.assertEqual(paid_order.status_code, 201, paid_order.text)
        paid_id = paid_order.json()["order_id"]
        payment = self.client.post(
            f"{order_url}/{paid_id}/payments",
            json={"source_key": "first-part", "amount": "1.00", "method_code": "cash"},
        )
        self.assertEqual(payment.status_code, 201, payment.text)
        denied_edit = self.client.patch(
            f"{order_url}/{paid_id}", json={"source_key": "after-payment", "items": [
                {"menu_item_id": str(menu), "quantity": 2}]},
        )
        self.assertEqual(denied_edit.status_code, 409)
        self.assertEqual(denied_edit.json()["error"]["code"], "ORDER_HAS_PAYMENT")
        denied_cancel = self.client.post(
            f"{order_url}/{paid_id}/cancel", json={"source_key": "cancel-after-payment"},
        )
        self.assertEqual(denied_cancel.status_code, 409)
        self.assertEqual(denied_cancel.json()["error"]["code"], "ORDER_HAS_PAYMENT")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM sales_order_events WHERE order_id=%s", (paid_id,),
        ).fetchone()["n"], 0)

    def test_additional_round_stays_on_one_unpaid_order_and_one_payment(self):
        visit = self.client.post(
            f"/stores/{self.store}/visits/walk-in",
            json={"source_key": "round-visit", "table_id": str(self.table), "party_size": 2},
        )
        self.assertEqual(visit.status_code, 201, visit.text)
        visit_id = visit.json()["visit_id"]
        menu = self.add_menu("추가 주문 메뉴", "10000.00")
        orders_url = f"/stores/{self.store}/visits/{visit_id}/orders"
        first = self.client.post(orders_url, json={
            "source_key": "round-first", "items": [{"menu_item_id": str(menu), "quantity": 1}],
        })
        self.assertEqual(first.status_code, 201, first.text)
        order_id = first.json()["order_id"]
        append_url = f"{orders_url}/{order_id}/items"
        additional = {"source_key": "round-second", "items": [
            {"menu_item_id": str(menu), "quantity": 2}]}
        appended = self.client.post(append_url, json=additional)
        self.assertEqual(appended.status_code, 201, appended.text)
        self.assertEqual(appended.json()["order_id"], order_id)
        self.assertEqual(appended.json()["net_amount"], "30000.00")
        self.assertEqual(self.client.post(append_url, json=additional).json(), appended.json())
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM sales_orders WHERE visit_id=%s", (visit_id,),
        ).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) AS n FROM sales_order_items WHERE order_id=%s", (order_id,),
        ).fetchone()["n"], 2)
        event = self.conn.execute(
            "SELECT before_snapshot,after_snapshot FROM sales_order_events WHERE source_key='round-second'",
        ).fetchone()
        self.assertEqual(event["before_snapshot"]["net_amount"], "10000.00")
        self.assertEqual(event["after_snapshot"]["net_amount"], "30000.00")
        changed = self.client.post(append_url, json={**additional, "items": [
            {"menu_item_id": str(menu), "quantity": 1}]})
        self.assertEqual(changed.status_code, 409)
        payment = self.client.post(f"{orders_url}/{order_id}/payments", json={
            "source_key": "round-payment", "amount": "30000.00", "method_code": "card",
        })
        self.assertEqual(payment.status_code, 201, payment.text)
        self.assertFalse(payment.json()["visit_completed"])
        self.assertEqual(self.client.post(append_url, json={
            "source_key": "round-after-payment", "items": [
                {"menu_item_id": str(menu), "quantity": 1}],
        }).status_code, 409)

    def test_reservation_expiry_rewait_call_cancellation_and_new_admission(self):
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
        self.assertEqual(recalled.status_code, 409, recalled.text)
        journey = self.client.get(f"/stores/{self.store}/reservations/{reservation_id}/journey")
        self.assertEqual(journey.status_code, 200, journey.text)
        self.assertEqual(journey.json()["linked_waitlist_entries"][0]["id"], entry_id)

        new_entry = self.client.post(f"/stores/{self.store}/waitlist", json={
            "request_key": str(uuid4()), "party_size": 2,
        })
        self.assertEqual(new_entry.status_code, 201, new_entry.text)
        entry_id = new_entry.json()["id"]
        self.assertEqual(self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/call",
                                         json={"table_id": str(self.table)}).status_code, 200)
        admitted = self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/admit")
        self.assertEqual(admitted.status_code, 200, admitted.text)
        self.assertEqual(admitted.json()["status"], "admitted")
        visit_id = admitted.json()["visit_id"]
        self.assertEqual(self.client.post(f"/stores/{self.store}/waitlist/{entry_id}/admit").json()["visit_id"], visit_id)
        self.switch_account(self.customer)
        self.assertEqual(self.client.get(f"/customer/me/waitlist/{entry_id}").status_code, 404)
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
        meal = self.add_menu("meal", "10000.00")
        order = self.client.post(
            f"/stores/{self.store}/visits/{visit_id}/orders",
            json={"source_key": "integrated-order", "items":
                  [{"menu_item_id": str(meal), "quantity": 1}]},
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
            # The UTC store's open window starts one hour earlier and can cross midnight.
            (uuid4(), self.store, self.policy, (self.now - timedelta(hours=1)).date(),
             self.now - timedelta(minutes=8)),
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
        meal = self.add_menu("meal", "10000.00")
        drink = self.add_menu("drink", "3000.00")
        order_payload = {
            "source_key": "pos-order-1",
            "items": [{"menu_item_id": str(meal), "quantity": 2},
                      {"menu_item_id": str(drink), "quantity": 1}],
        }
        order_url = f"/stores/{self.store}/visits/{visit_id}/orders"
        order = self.client.post(order_url, json=order_payload)
        self.assertEqual(order.status_code, 201, order.text)
        order_id = order.json()["order_id"]
        self.assertEqual(order.json()["net_amount"], "23000.00")
        self.assertEqual(self.client.post(order_url, json=order_payload).json()["order_id"], order_id)
        changed_order = self.client.post(
            order_url, json={**order_payload, "items": [{"menu_item_id": str(meal), "quantity": 1}]},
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
