import os
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from eatlog_api import auth
from eatlog_api.domains.ai.customer.extra_reads import public_waitlist_policy
from eatlog_api.main import app


class PostgresCustomerReadsTests(unittest.TestCase):
    def setUp(self):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn:
            self.skipTest("EATLOG_TEST_DATABASE_URL is not set")
        self.conn = psycopg.connect(dsn, row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        # Share the uncommitted fixtures with the HTTP handlers; leave no persistent rows.
        self.enterContext(patch.object(auth, "connection", side_effect=lambda: nullcontext(self.conn)))
        self.client = self.enterContext(TestClient(app))

    def sign_in(self, account_id):
        token = uuid4().hex
        self.conn.execute(
            """INSERT INTO auth_sessions(account_id, token_hash, expires_at)
               VALUES (%s, %s, now() + interval '1 hour')""",
            (account_id, auth.digest(token)),
        )
        self.client.cookies.set(auth.COOKIE, token)

    def create_store(self, name, status="active"):
        store_id = uuid4()
        self.conn.execute(
            "INSERT INTO stores(id, name, address, timezone, status) VALUES (%s, %s, 'Test', 'Asia/Seoul', %s)",
            (store_id, name, status),
        )
        return store_id

    def test_public_store_order(self):
        a, b, c, private, inactive = [self.create_store(n) for n in "ABCDE"]
        self.conn.execute("UPDATE stores SET is_published=false WHERE id=%s", (private,))
        self.conn.execute("UPDATE stores SET status='inactive' WHERE id=%s", (inactive,))
        for store, age in [(a, 5), (b, 10), (c, 2)]:
            self.conn.execute(
                "UPDATE stores SET created_at=now()-%s*interval '1 day' WHERE id=%s",
                (age, store))
        account = uuid4()
        self.conn.execute("INSERT INTO accounts(id,display_name,status,preferred_mode) VALUES (%s,'QA','active','store')",
                          (account,))
        self.conn.execute("INSERT INTO store_publication_events(id,store_id,actor_account_id) VALUES (%s,%s,%s)",
                          (uuid4(), b, account))
        customers = {store: uuid4() for store in (a, b, c)}
        for store, customer in customers.items():
            self.conn.execute(
                "INSERT INTO store_customers(id,store_id,status,current_account_id) VALUES (%s,%s,'active',%s)",
                (customer, store, account))
        for store, days, status, stars in [(a, 1, 'completed', 5), (a, 2, 'completed', 1),
                                           (b, 1, 'completed', 4), (b, 31, 'completed', None),
                                           (c, 1, 'cancelled', None), (c, 1, 'completed', 5)]:
            visit = uuid4()
            self.conn.execute(
                """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,2,'walk_in',now()-%s*interval '1 day',%s)""", (visit, store, days, status))
            if stars:
                self.conn.execute(
                    """INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,
                       confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
                       VALUES (%s,%s,%s,%s,'primary',%s,%s,now())""",
                    (uuid4(), store, visit, customers[store], account, account))
                self.conn.execute(
                    """INSERT INTO reviews(id,account_id,store_id,visit_id,request_key,rating,body,status,deleted_at)
                       VALUES (%s,%s,%s,%s,%s,%s,'qa',%s,%s)""",
                    (uuid4(), account, store, visit, uuid4(), stars,
                     'deleted' if store == c else 'published', datetime.now(UTC) if store == c else None))

        def order(sort, **params):
            return self.client.post("/customer/discovery/store-order", json={
                "store_ids": list(map(str, [private, c, b, a, inactive, a])), "sort": sort, **params})

        self.assertEqual(order("distance").status_code, 422)
        self.assertEqual(order("rating").json(), list(map(str, [b, a, c])))
        self.assertEqual(order("popular").json(), list(map(str, [a, c, b])))
        self.assertEqual(order("newest").json(), list(map(str, [b, c, a])))

    def test_linking_an_account_does_not_disclose_past_staff_confirmed_visits(self):
        store = self.create_store(f"Visit privacy {uuid4()}")
        customer, staff, store_customer = (uuid4() for _ in range(3))
        for account in (customer, staff):
            self.conn.execute(
                "INSERT INTO accounts(id, display_name, status, preferred_mode) VALUES (%s, 'Test', 'active', 'customer')",
                (account,),
            )
        self.conn.execute(
            """INSERT INTO store_staff(id, store_id, account_id, role_code, status)
               VALUES (%s, %s, %s, 'owner', 'active')""", (uuid4(), store, staff),
        )
        self.conn.execute(
            "INSERT INTO store_customers(id, store_id, status) VALUES (%s, %s, 'active')",
            (store_customer, store),
        )

        def record_visit(actor, arrived_at, confirmed_account_id=None):
            visit = uuid4()
            self.conn.execute(
                """INSERT INTO visits(id, store_id, party_size, entry_channel, arrived_at, status)
                   VALUES (%s, %s, 2, 'walk_in', %s, 'arrived')""", (visit, store, arrived_at),
            )
            self.conn.execute(
                """INSERT INTO visit_customers(id, store_id, visit_id, store_customer_id, party_role,
                   confirmed_by_account_id, account_id_at_confirmation, confirmed_at)
                   VALUES (%s, %s, %s, %s, 'primary', %s, %s, %s)""",
                (uuid4(), store, visit, store_customer, actor, confirmed_account_id, arrived_at),
            )
            return visit

        now = datetime.now(UTC)
        record_visit(staff, now - timedelta(days=1))
        self.conn.execute("UPDATE store_customers SET current_account_id = %s WHERE id = %s", (customer, store_customer))
        staff_confirmed_visit = record_visit(staff, now - timedelta(minutes=10), customer)
        own_visit = record_visit(customer, now, customer)

        self.sign_in(customer)
        history = self.client.get("/customer/me/visits")
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual([row["id"] for row in history.json()], [str(own_visit), str(staff_confirmed_visit)])

        self.sign_in(staff)
        history = self.client.get("/customer/me/visits", params={"account_id": str(customer)})
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json(), [])

    def test_search_selects_active_stores_and_menus(self):
        keyword = f"test-%_{uuid4().hex}"
        by_name = self.create_store(keyword)
        by_menu = self.create_store(f"menu store {uuid4()}")
        inactive_menu = self.create_store(f"inactive menu store {uuid4()}")
        self.create_store(keyword, "inactive")
        for store_id, active in ((by_menu, True), (by_menu, True), (inactive_menu, False)):
            self.conn.execute(
                """INSERT INTO menu_items(id, store_id, name, current_price, currency, is_active)
                   VALUES (%s, %s, %s, 1000, 'KRW', %s)""",
                (uuid4(), store_id, keyword, active),
            )

        response = self.client.get("/customer/stores", params={"q": keyword.upper()})

        self.assertEqual(response.status_code, 200)
        self.assertCountEqual([row["id"] for row in response.json()], [str(by_name), str(by_menu)])

    def test_public_store_lists_include_only_ready_representative_thumbnail(self):
        marker = uuid4().hex
        ready_store = self.create_store(f"{marker} ready")
        pending_store = self.create_store(f"{marker} pending")
        self.conn.execute("UPDATE stores SET address = %s WHERE id IN (%s, %s)",
                          (marker, ready_store, pending_store))
        ready_asset, pending_asset = uuid4(), uuid4()
        for store_id, asset_id, status in ((ready_store, ready_asset, "ready"),
                                           (pending_store, pending_asset, "processing")):
            self.conn.execute(
                """INSERT INTO media_assets(id, store_id, storage_key, mime_type, byte_size,
                   original_name, status) VALUES (%s, %s, %s, 'image/webp', 100, 'store.webp', %s)""",
                (asset_id, store_id, f"test/{asset_id}", status),
            )
            self.conn.execute(
                "INSERT INTO store_images(id, store_id, asset_id, display_order) VALUES (%s, %s, %s, 0)",
                (uuid4(), store_id, asset_id),
            )

        expected = f"/customer/store-images/{ready_asset}/thumb"
        search = self.client.get("/customer/stores", params={"q": marker})
        discovery = self.client.get("/customer/discovery/stores", params={"region": marker})
        self.assertEqual(search.status_code, 200, search.text)
        self.assertEqual(discovery.status_code, 200, discovery.text)
        for response in (search, discovery):
            by_id = {item["id"]: item for item in response.json()}
            self.assertEqual(by_id[str(ready_store)]["thumbnail_url"], expected)
            self.assertIsNone(by_id[str(pending_store)]["thumbnail_url"])

    def test_catalog_reads_and_patch_preflight_use_the_actual_app(self):
        region = uuid4().hex
        store = self.create_store(region)
        self.conn.execute("UPDATE stores SET address = %s, latitude = 37, longitude = 127 WHERE id = %s", (region, store))
        farther = self.create_store(str(uuid4()))
        self.conn.execute("UPDATE stores SET latitude = 37.10, longitude = 127 WHERE id = %s", (farther,))
        self.conn.execute(
            """INSERT INTO operating_exceptions(id, store_id, service_date, is_closed)
               VALUES (%s, %s, '2026-12-10', true)""", (uuid4(), store),
        )
        result = self.client.get("/customer/discovery/stores", params={"region": region})
        self.assertEqual(result.status_code, 200)
        self.assertEqual([item["id"] for item in result.json()], [str(store)])
        nearby = self.client.get("/customer/discovery/stores", params={"latitude": 37, "longitude": 127})
        self.assertEqual(nearby.status_code, 200)
        self.assertIn(str(store), [item["id"] for item in nearby.json()])
        self.assertNotIn(str(farther), [item["id"] for item in nearby.json()])
        detail = self.client.get(f"/customer/stores/{store}")
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(detail.json()["hours_exceptions"][0]["is_closed"])
        preflight = self.client.options(f"/customer/me/reservations/{uuid4()}", headers={
            "origin": "http://localhost:5173", "access-control-request-method": "PATCH",
        })
        self.assertEqual(preflight.status_code, 200)
        self.assertIn("PATCH", preflight.headers["access-control-allow-methods"])

    def test_session_scopes_reservations_to_the_authenticated_account(self):
        store_id = self.create_store(f"reservation store {uuid4()}")
        policy_id = uuid4()
        start = datetime(2026, 12, 4, 9, tzinfo=UTC)
        self.conn.execute(
            """INSERT INTO operating_policies(id, store_id, version, reservation_enabled, waitlist_enabled,
                                              confirmation_mode, booking_unit, effective_from)
               VALUES (%s, %s, 1, true, true, 'test-mode', 'table', %s)""",
            (policy_id, store_id, start),
        )
        accounts = [uuid4(), uuid4()]
        reservations = [uuid4(), uuid4()]
        for account_id, reservation_id in zip(accounts, reservations, strict=True):
            self.conn.execute(
                "INSERT INTO accounts(id, display_name, status, preferred_mode) VALUES (%s, 'Test', 'active', 'customer')",
                (account_id,),
            )
            self.conn.execute(
                """INSERT INTO reservations(id, store_id, policy_id, booked_by_account_id, party_size,
                                            scheduled_start, scheduled_end, status)
                   VALUES (%s, %s, %s, %s, 2, %s, %s, 'test-status')""",
                (reservation_id, store_id, policy_id, account_id, start, start + timedelta(hours=1)),
            )

        url = "/customer/me/reservations"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(f"{url}/{reservations[0]}").status_code, 401)
        self.sign_in(accounts[0])

        response = self.client.get(url, params={"account_id": str(accounts[1])})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json()], [str(reservations[0])])

        detail = self.client.get(f"{url}/{reservations[0]}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json(), response.json()[0])
        other = self.client.get(f"{url}/{reservations[1]}", params={"account_id": str(accounts[1])})
        missing = self.client.get(f"{url}/{uuid4()}")
        self.assertEqual(other.status_code, 404)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(other.json(), missing.json())

    def test_waitlist_and_visit_history_do_not_expose_other_customers(self):
        store = self.create_store(str(uuid4()))
        policy, own, other = (uuid4() for _ in range(3))
        self.conn.execute(
            """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,
                 confirmation_mode,booking_unit,effective_from,occupancy_minutes,slot_minutes,
                 no_show_grace_minutes,waitlist_call_grace_minutes)
               VALUES (%s,%s,1,true,true,'test-mode','table',now(),60,15,5,7)""", (policy, store),
        )
        entries = []
        visits = []
        participants = []
        for account, number in ((other, 1), (own, 2)):
            entry, visit, customer = (uuid4() for _ in range(3))
            entries.append(entry)
            visits.append(visit)
            participant = uuid4()
            participants.append(participant)
            self.conn.execute(
                "INSERT INTO accounts(id,display_name,status,preferred_mode) VALUES (%s,'Test','active','customer')",
                (account,),
            )
            self.conn.execute(
                """INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                   queue_number,party_size,status,registered_at)
                   VALUES (%s,%s,%s,%s,current_date,%s,2,'test-waiting',now())""",
                (entry, store, account, policy, number),
            )
            self.conn.execute(
                """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,2,'test-walk-in',now(),'test-arrived')""", (visit, store),
            )
            self.conn.execute(
                "INSERT INTO store_customers(id,store_id,current_account_id,status) VALUES (%s,%s,%s,'test-active')",
                (customer, store, account),
            )
            self.conn.execute(
                """INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,
                   confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
                   VALUES (%s,%s,%s,%s,'test-guest',%s,%s,now())""",
                (participant, store, visit, customer, account, account),
            )
        order = uuid4()
        self.conn.execute(
            """INSERT INTO sales_orders(id,store_id,visit_id,origin,ordered_at,status,currency,
                   gross_amount,discount_amount,net_amount)
               VALUES (%s,%s,%s,'test-pos',now(),'test-paid','KRW',2000,0,2000)""",
            (order, store, visits[1]),
        )
        personal_item = uuid4()
        for item, name in ((personal_item, "Personal meal"), (uuid4(), "Shared meal")):
            self.conn.execute(
                """INSERT INTO sales_order_items(id,store_id,visit_id,order_id,name_snapshot,quantity,
                       unit_price,discount_amount,line_amount,status)
                   VALUES (%s,%s,%s,%s,%s,1,1000,0,1000,'test-paid')""",
                (item, store, visits[1], order, name),
            )
        self.conn.execute(
            """INSERT INTO item_customer_attributions(id,store_id,visit_id,order_item_id,
                   visit_customer_id,attribution_kind,confirmed_at)
               VALUES (%s,%s,%s,%s,%s,'test-personal',now())""",
            (uuid4(), store, visits[1], personal_item, participants[1]),
        )
        self.assertEqual(self.client.get("/customer/me/waitlist").status_code, 401)
        self.sign_in(own)
        policy_response = self.client.get(f"/customer/stores/{store}/booking-policy")
        self.assertEqual(policy_response.status_code, 200)
        self.assertEqual(policy_response.json()["reservation_duration_minutes"], 60)
        self.assertEqual(policy_response.json()["waitlist_call_grace_minutes"], 7)
        self.assertEqual(public_waitlist_policy(store)["waitlist_call_grace_minutes"], 7)
        own_status = self.client.get(f"/customer/me/waitlist/{entries[1]}")
        self.assertEqual(own_status.status_code, 200)
        self.assertEqual(own_status.json()["position"], 2)
        self.assertEqual(own_status.json()["waiting_team_count"], 2)
        listing = self.client.get("/customer/me/waitlist", params={"account_id": str(other)})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json(), [own_status.json()])
        self.assertEqual(listing.json()[0]["status"], "test-waiting")
        self.assertEqual(self.client.get(f"/customer/me/waitlist/{entries[0]}").status_code, 404)
        history = self.client.get("/customer/me/visits", params={"account_id": str(other)})
        self.assertEqual(history.status_code, 200)
        self.assertEqual([row["id"] for row in history.json()], [str(visits[1])])
        self.assertEqual(history.json()[0]["menu_items"], [{"name": "Personal meal"}])
        self.assertIsNone(history.json()[0]["thumbnail_url"])
        asset = uuid4()
        self.conn.execute(
            """INSERT INTO media_assets(id, store_id, storage_key, mime_type, byte_size, original_name, status)
               VALUES (%s, %s, %s, 'image/webp', 100, 'store.webp', 'ready')""",
            (asset, store, f"menu/{asset}"),
        )
        self.conn.execute(
            "INSERT INTO store_images(id, store_id, asset_id, display_order) VALUES (%s, %s, %s, 0)",
            (uuid4(), store, asset),
        )
        for published, status, expected in (
            (True, "active", f"/customer/store-images/{asset}/thumb"),
            (False, "active", None), (True, "inactive", None),
        ):
            self.conn.execute("UPDATE stores SET is_published=%s, status=%s WHERE id=%s",
                              (published, status, store))
            rows = self.client.get("/customer/me/visits").json()
            self.assertEqual([(row["id"], row["thumbnail_url"]) for row in rows], [(str(visits[1]), expected)])
        self.conn.execute("UPDATE stores SET status='active',is_published=true WHERE id=%s", (store,))
        self.conn.execute(
            "UPDATE waitlist_entries SET status='called',called_at=now()-interval '8 minutes' WHERE id=%s",
            (entries[1],),
        )
        self.assertFalse(self.client.get(f"/customer/me/waitlist/{entries[1]}").json()["is_called"])
