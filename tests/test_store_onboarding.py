"""A02/M01 registration flow against a dedicated *_test PostgreSQL database."""

import hashlib
import io
import os
import secrets
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import psycopg
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))


class StoreOnboardingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn or not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
            raise RuntimeError("EATLOG_TEST_DATABASE_URL must name a dedicated *_test database")
        os.environ.update({
            "DATABASE_URL": dsn, "EATLOG_AUTH_DEV_MODE": "1", "EATLOG_COOKIE_SECURE": "0",
            "EATLOG_PERSON_KEY_SECRET": "test-only-secret-value-never-use-in-production",
        })
        from eatlog_api.main import app
        cls.app, cls.dsn = app, dsn

    def social_account(self):
        client = TestClient(self.app)
        pending = secrets.token_urlsafe(32)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO auth_pending_social(token_hash,provider,provider_subject,expires_at)
                   VALUES (%s,'kakao',%s,%s)""",
                (hashlib.sha256(pending.encode()).hexdigest(), "onboarding-" + uuid4().hex,
                 datetime.now(timezone.utc) + timedelta(minutes=10)),
            )
        client.cookies.set("eatlog_pending_social", pending, path="/")
        response = client.post("/auth/social/complete", json={
            "display_name": "가상 매장 소유자", "preferred_mode": "customer",
        })
        self.assertEqual(response.status_code, 201, response.text)
        return client, response.json()["account_id"]

    def test_registration_to_crm_access_and_private_customer_boundary(self):
        owner, account_id = self.social_account()
        self.assertEqual(owner.get("/auth/me").json()["available_stores"], [])
        self.assertEqual(owner.get("/auth/me").json()["account"]["preferred_mode"], "customer")
        self.assertEqual(owner.post("/stores", json={"name": "무인증", "address": "테스트"}).status_code, 422)
        self.assertEqual(TestClient(self.app).post("/stores", json={"name": "비로그인", "address": "테스트"}, headers={"Idempotency-Key": uuid4().hex}).status_code, 401)
        key = uuid4().hex
        body = {"name": "가상 등록 매장 " + uuid4().hex[:8], "address": "서울시 테스트로 1"}
        created = owner.post("/stores", json=body, headers={"Idempotency-Key": key})
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        self.assertEqual(created.json()["role_code"], "owner")
        repeated = owner.post("/stores", json=body, headers={"Idempotency-Key": key})
        self.assertEqual(repeated.status_code, 201, repeated.text)
        self.assertEqual(repeated.json(), created.json())
        conflict = owner.post("/stores", json={**body, "name": "다른 매장"}, headers={"Idempotency-Key": key})
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["error"]["code"], "IDEMPOTENCY_CONFLICT")
        with psycopg.connect(self.dsn) as conn:
            store = conn.execute("SELECT is_published FROM stores WHERE id=%s", (store_id,)).fetchone()
            self.assertEqual(store, (False,))
            self.assertEqual(conn.execute("SELECT count(*) FROM store_staff WHERE store_id=%s AND account_id=%s AND role_code='owner'", (store_id, account_id)).fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM store_registration_requests WHERE store_id=%s", (store_id,)).fetchone()[0], 1)
        own_stores = owner.get("/auth/me").json()["available_stores"]
        self.assertEqual([row["store_id"] for row in own_stores], [store_id])
        self.assertEqual(owner.get("/auth/me").json()["account"]["preferred_mode"], "customer")
        self.assertEqual(owner.get(f"/auth/stores/{store_id}/access").status_code, 200)
        self.assertEqual(owner.get(f"/customer/stores?q={body['name']}").json(), [])
        self.assertEqual(owner.get(f"/customer/stores/{store_id}").status_code, 404)
        other, _ = self.social_account()
        self.assertEqual(other.get(f"/auth/stores/{store_id}/access").status_code, 403)
        self.assertEqual(other.post("/stores", json=body, headers={"Idempotency-Key": key}).status_code, 201)
        self.assertEqual(owner.post("/auth/logout").status_code, 204)
        self.assertEqual(owner.get(f"/auth/stores/{store_id}/access").status_code, 401)

    def test_concurrent_retry_creates_one_store(self):
        owner, account_id = self.social_account()
        key = uuid4().hex
        body = {"name": "동시 등록 " + uuid4().hex[:8], "address": "서울시 테스트로 2"}
        cookie = owner.cookies.get("eatlog_session")
        self.assertIsNotNone(cookie)

        def send():
            client = TestClient(self.app)
            client.cookies.set("eatlog_session", cookie)
            return client.post("/stores", json=body, headers={"Idempotency-Key": key})

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: send(), range(2)))
        self.assertEqual([result.status_code for result in responses], [201, 201])
        self.assertEqual(responses[0].json(), responses[1].json())
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM store_registration_requests WHERE account_id=%s AND request_key=%s",
                (account_id, key),
            ).fetchone()[0], 1)

    def test_visit_purposes_are_optional_separate_and_replaceable(self):
        owner, _ = self.social_account()
        other, _ = self.social_account()
        me = "/customer/me/visit-purposes"
        self.assertEqual(TestClient(self.app).get(me).status_code, 401)
        empty = {"visit_purposes": []}
        self.assertEqual(owner.get(me).json(), empty)
        choices = {"visit_purposes": ["데이트", "혼밥"]}
        self.assertEqual(owner.put(me, json=choices).json(), choices)
        self.assertEqual(other.get(me).json(), empty)
        for invalid in [None, ["없는 목적"], ["혼밥", "혼밥"]]:
            self.assertEqual(owner.put(me, json={"visit_purposes": invalid}).status_code, 422)
        self.assertEqual(owner.get(me).json(), choices)
        name = "목적" + uuid4().hex[:8]
        store = owner.post("/stores", json={"name": name, "address": "수원시 팔달구"},
                           headers={"Idempotency-Key": uuid4().hex}).json()["store_id"]
        settings = f"/stores/{store}/settings"
        public = f"/customer/stores/{store}"
        self.assertEqual(owner.get(settings).json()["visit_purposes"], [])
        tags = {"visit_purposes": ["가족 외식", "친구 모임"]}
        self.assertEqual(other.patch(settings, json=tags).status_code, 403)
        self.assertEqual(owner.patch(settings, json=tags).json()["visit_purposes"], tags["visit_purposes"])
        self.assertEqual(owner.patch(settings, json={"name": name}).json()["visit_purposes"], tags["visit_purposes"])
        self.assertEqual(other.get(public).status_code, 404)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (store,))
        self.assertEqual(other.get(public).json()["visit_purposes"], tags["visit_purposes"])
        self.assertEqual(other.get("/customer/stores", params={"q": name}).json()[0]["visit_purposes"], tags["visit_purposes"])
        self.assertTrue(owner.patch(settings, json=empty).json()["is_published"])
        self.assertEqual(other.get(public).json()["visit_purposes"], [])
        self.assertEqual(owner.get(me).json(), choices)
        self.assertEqual(owner.put(me, json=empty).json(), empty)
        self.assertEqual(owner.get(me).json(), empty)

    def test_basic_settings_update_progress_and_store_permissions(self):
        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "설정 전 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        path = f"/stores/{store_id}/settings"

        initial = owner.get(path)
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertEqual(initial.json()["role_code"], "owner")
        self.assertFalse(initial.json()["is_published"])
        self.assertEqual(initial.json()["setup_progress"], {
            "basic_info": True, "food_category": False, "active_tables": False,
            "published_floor_plan": False, "active_menu_items": False,
            "operating_hours": False, "effective_policy": False,
        })
        self.assertEqual(owner.patch(path, json={"name": "  "}).status_code, 422)
        self.assertEqual(owner.patch(path, json={"timezone": "Invalid/Zone"}).status_code, 422)
        self.assertEqual(owner.patch(path, json={"is_published": True}).status_code, 422)
        self.assertEqual(owner.patch(path, json={}).status_code, 422)
        self.assertEqual(owner.patch(path, json={"food_category": "전체"}).status_code, 422)
        self.assertEqual(owner.patch(path, json={"food_category": None}).status_code, 422)
        new_name = "변경된 가상 매장 " + uuid4().hex[:8]
        changed = owner.patch(path, json={"name": f" {new_name} ", "timezone": "Asia/Seoul",
                                          "food_category": "한식"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["name"], new_name)
        self.assertEqual(changed.json()["food_category"], "한식")
        self.assertTrue(changed.json()["setup_progress"]["food_category"])
        replaced = owner.patch(path, json={"food_category": "일식"})
        self.assertEqual(replaced.status_code, 200, replaced.text)
        self.assertEqual(replaced.json()["food_category"], "일식")
        with psycopg.connect(self.dsn) as conn:
            categories = conn.execute(
                """SELECT fc.name FROM store_food_categories sfc
                   JOIN food_categories fc ON fc.id=sfc.food_category_id
                   WHERE sfc.store_id=%s""", (store_id,),
            ).fetchall()
        self.assertEqual(categories, [("일식",)])
        self.assertFalse(changed.json()["is_published"])
        self.assertEqual(owner.get(path).json()["name"], new_name)

        other, other_id = self.social_account()
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(other.patch(path, json={"name": "불법 변경"}).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO store_staff(id,store_id,account_id,role_code,status) "
                "VALUES (%s,%s,%s,'manager','active')",
                (uuid4(), store_id, other_id),
            )
        self.assertEqual(other.get(path).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "UPDATE store_staff SET permissions=%s WHERE store_id=%s AND account_id=%s",
                ('{"stores.settings.read": true}', store_id, other_id),
            )
        self.assertEqual(other.get(path).status_code, 200)
        self.assertEqual(other.patch(path, json={"name": "권한 없음"}).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "UPDATE store_staff SET permissions=%s WHERE store_id=%s AND account_id=%s",
                ('{"stores.settings.read": true, "stores.settings.manage": true}', store_id, other_id),
            )
        self.assertEqual(other.patch(path, json={"address": "서울시 테스트로 7"}).status_code, 200)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "UPDATE store_staff SET status='inactive' WHERE store_id=%s AND account_id=%s",
                (store_id, other_id),
            )
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(TestClient(self.app).get(path).status_code, 401)

    def test_table_layout_publish_and_pos_share_the_same_store_tables(self):
        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "좌석 설정 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        root = f"/stores/{store_id}/settings"
        pos_path = f"/stores/{store_id}/visits/tables"
        self.assertEqual(owner.get(pos_path).json(), [])

        table = owner.post(f"{root}/tables", json={
            "label": "창가 1", "min_capacity": 1, "max_capacity": 4,
        })
        self.assertEqual(table.status_code, 201, table.text)
        table_id = table.json()["table_id"]
        self.assertEqual(owner.get(f"{root}/tables").json()[0]["table_id"], table_id)
        booking_tables = f"/stores/{store_id}/reservations/tables"
        self.assertEqual(owner.get(booking_tables).json(), [])
        self.assertEqual(owner.get(f"{root}").json()["setup_progress"]["active_tables"], True)
        self.assertEqual(owner.post(f"{root}/tables", json={
            "label": "창가 1", "min_capacity": 1, "max_capacity": 4,
        }).status_code, 409)
        self.assertEqual(owner.patch(f"{root}/tables/{table_id}", json={
            "max_capacity": 0,
        }).status_code, 422)

        draft = owner.post(f"{root}/floor-plans/drafts", json={
            "canvas_width": 600, "canvas_height": 400,
        })
        self.assertEqual(draft.status_code, 201, draft.text)
        plan_id = draft.json()["floor_plan_id"]
        self.assertEqual(owner.post(f"{root}/floor-plans/drafts", json={
            "canvas_width": 600, "canvas_height": 400,
        }).status_code, 409)
        bad = owner.put(f"{root}/floor-plans/{plan_id}/placements", json={"placements": [{
            "table_id": table_id, "x": 590, "y": 20, "width": 80, "height": 80,
        }]})
        self.assertEqual(bad.status_code, 422, bad.text)
        placed = owner.put(f"{root}/floor-plans/{plan_id}/placements", json={"placements": [{
            "table_id": table_id, "x": 20, "y": 20, "width": 80, "height": 80,
        }]})
        self.assertEqual(placed.status_code, 200, placed.text)
        self.assertEqual(len(placed.json()["placements"]), 1)
        published = owner.post(f"{root}/floor-plans/{plan_id}/publish")
        self.assertEqual(published.status_code, 200, published.text)
        self.assertEqual(published.json()["status"], "published")
        self.assertEqual([item["table_id"] for item in owner.get(booking_tables).json()], [table_id])
        self.assertEqual(owner.get(f"{root}").json()["setup_progress"]["published_floor_plan"], True)
        pos = owner.get(pos_path)
        self.assertEqual(pos.status_code, 200, pos.text)
        self.assertEqual([(item["table_id"], item["label"], item["max_capacity"])
                          for item in pos.json()], [(table_id, "창가 1", 4)])
        self.assertFalse(pos.json()[0]["is_blocked"])
        self.assertFalse(pos.json()[0]["is_occupied"])
        self.assertEqual((pos.json()[0]["canvas_width"], pos.json()[0]["canvas_height"]), (600, 400))
        self.assertIsNone(pos.json()[0]["visit_id"])
        self.assertIsNone(pos.json()[0]["current_party_size"])
        walk_in = owner.post(f"/stores/{store_id}/visits/walk-in", json={
            "source_key": "pos-before-hours-" + uuid4().hex,
            "table_id": table_id, "party_size": 2,
        })
        self.assertEqual(walk_in.status_code, 201, walk_in.text)
        walk_in_id = walk_in.json()["visit_id"]
        self.assertIn(walk_in_id, [item["id"] for item in owner.get(f"/stores/{store_id}/crm/visits").json()])
        self.assertEqual(owner.get(pos_path).json()[0]["current_party_size"], 2)
        self.assertEqual(owner.post(f"/stores/{store_id}/visits/{walk_in_id}/cancel",
                                    json={"reason": "Left without ordering"}).status_code, 200)
        self.assertEqual(owner.put(f"{root}/floor-plans/{plan_id}/placements", json={
            "placements": [],
        }).status_code, 409)
        self.assertEqual(owner.post(f"{root}/floor-plans/{plan_id}/publish").status_code, 409)

        second = owner.post(f"{root}/floor-plans/drafts", json={
            "canvas_width": 600, "canvas_height": 400,
        })
        self.assertEqual(second.status_code, 201, second.text)
        second_id = second.json()["floor_plan_id"]
        self.assertEqual(owner.put(f"{root}/floor-plans/{second_id}/placements", json={
            "placements": [{"table_id": table_id, "x": 40, "y": 40, "width": 80, "height": 80}],
        }).status_code, 200)
        visit_id = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,2,'walk_in',now(),'arrived')""", (visit_id, store_id),
            )
            conn.execute(
                """INSERT INTO seat_allocations
                   (id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,status)
                   VALUES (%s,%s,%s,%s,%s,now(),'infinity','occupied')""",
                (uuid4(), store_id, table_id, plan_id, visit_id),
            )
        occupied = owner.get(pos_path).json()[0]
        self.assertTrue(occupied["is_blocked"])
        self.assertTrue(occupied["is_occupied"])
        self.assertEqual(occupied["visit_id"], str(visit_id))
        self.assertEqual(occupied["current_party_size"], 2)
        self.assertEqual(owner.patch(f"{root}/tables/{table_id}", json={
            "max_capacity": 6,
        }).json()["error"]["code"], "TABLE_HAS_ACTIVE_ALLOCATION")
        self.assertEqual(owner.post(f"{root}/floor-plans/{second_id}/publish").json()["error"]["code"],
                         "FLOOR_PLAN_HAS_ACTIVE_ALLOCATION")

        other, _ = self.social_account()
        self.assertEqual(other.get(f"{root}/tables").status_code, 403)
        self.assertEqual(other.get(f"{root}/floor-plans").status_code, 403)
        self.assertEqual(other.post(f"{root}/tables", json={
            "label": "타 매장", "min_capacity": 1, "max_capacity": 2,
        }).status_code, 403)

    def test_menu_settings_feed_pos_and_preserve_order_price_snapshot(self):
        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "메뉴 설정 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        settings_path = f"/stores/{store_id}/settings/menu"
        pos_path = f"/stores/{store_id}/pos/menu"
        self.assertEqual(owner.get(pos_path).json(), [])
        self.assertEqual(owner.post(settings_path, json={
            "name": "가격 없음", "current_price": "0", "currency": "KRW",
        }).status_code, 422)
        menu = owner.post(settings_path, json={
            "name": "  김치찌개  ", "description": " 점심 ",
            "current_price": "10000.00", "currency": "KRW",
        })
        self.assertEqual(menu.status_code, 201, menu.text)
        menu_id = menu.json()["menu_item_id"]
        self.assertEqual(menu.json()["name"], "김치찌개")
        self.assertEqual(menu.json()["current_price"], "10000.00")
        self.assertEqual(owner.get(f"/stores/{store_id}/settings").json()["setup_progress"]["active_menu_items"], True)
        self.assertEqual(owner.get(pos_path).json()[0]["menu_item_id"], menu_id)

        visit_id = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,2,'walk_in',now(),'arrived')""", (visit_id, store_id),
            )
        orders_path = f"/stores/{store_id}/visits/{visit_id}/orders"
        self.assertEqual(owner.post(orders_path, json={
            "source_key": uuid4().hex,
            "items": [{"menu_item_id": menu_id, "quantity": 1, "unit_price": "1"}],
        }).status_code, 422)
        first_key = uuid4().hex
        first_body = {
            "source_key": first_key,
            "items": [{"menu_item_id": menu_id, "quantity": 2}],
        }
        first = owner.post(orders_path, json=first_body)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(first.json()["net_amount"], "20000.00")

        updated = owner.patch(f"{settings_path}/{menu_id}", json={"current_price": "12000.00"})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(owner.get(pos_path).json()[0]["current_price"], "12000.00")
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute(
                "SELECT unit_price FROM sales_order_items WHERE order_id=%s AND menu_item_id=%s",
                (first.json()["order_id"], menu_id),
            ).fetchone()[0], 10000)
        second = owner.post(orders_path, json={
            "source_key": uuid4().hex,
            "items": [{"menu_item_id": menu_id, "quantity": 1}],
        })
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(second.json()["net_amount"], "12000.00")

        self.assertEqual(owner.patch(f"{settings_path}/{menu_id}", json={
            "is_active": False,
        }).status_code, 200)
        self.assertEqual(owner.get(pos_path).json(), [])
        self.assertFalse(owner.get(settings_path).json()[0]["is_active"])
        self.assertEqual(owner.post(orders_path, json={
            "source_key": uuid4().hex,
            "items": [{"menu_item_id": menu_id, "quantity": 1}],
        }).status_code, 409)

        other, _ = self.social_account()
        self.assertEqual(other.get(settings_path).status_code, 403)
        self.assertEqual(other.get(pos_path).status_code, 403)
        self.assertEqual(other.patch(f"{settings_path}/{menu_id}", json={
            "current_price": "1",
        }).status_code, 403)
        self.assertEqual(other.delete(f"{settings_path}/{menu_id}").status_code, 403)
        deleted = owner.delete(f"{settings_path}/{menu_id}")
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.assertEqual(owner.get(settings_path).json(), [])
        self.assertEqual(owner.get(pos_path).json(), [])
        self.assertEqual(owner.get(f"/stores/{store_id}/settings").json()["setup_progress"]["active_menu_items"], False)
        self.assertEqual(owner.delete(f"{settings_path}/{menu_id}").status_code, 404)
        with psycopg.connect(self.dsn) as conn:
            self.assertIsNone(conn.execute("SELECT id FROM menu_items WHERE id=%s", (menu_id,)).fetchone())
            rows = conn.execute(
                """SELECT menu_item_id,menu_item_id_snapshot,name_snapshot,unit_price
                   FROM sales_order_items WHERE order_id IN (%s,%s) ORDER BY unit_price""",
                (first.json()["order_id"], second.json()["order_id"]),
            ).fetchall()
            self.assertEqual(rows, [(None, UUID(menu_id), "김치찌개", 10000),
                                    (None, UUID(menu_id), "김치찌개", 12000)])
        replay = owner.post(orders_path, json=first_body)
        self.assertEqual(replay.status_code, 201, replay.text)
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(owner.post(orders_path, json={
            "source_key": uuid4().hex,
            "items": [{"menu_item_id": menu_id, "quantity": 1}],
        }).status_code, 409)

    def test_menu_image_file_metadata_and_customer_visibility(self):
        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "이미지 매장 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        image = Image.new("RGB", (1000, 800), "orange")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        source = buffer.getvalue()
        cache_dir = Path(__file__).resolve().parents[1] / ".cache"
        cache_dir.mkdir(exist_ok=True)
        old_root = os.environ.get("EATLOG_MEDIA_ROOT")
        try:
            with tempfile.TemporaryDirectory(dir=cache_dir) as folder:
                os.environ["EATLOG_MEDIA_ROOT"] = folder
                upload_path = f"/stores/{store_id}/settings/menu-images"
                self.assertEqual(owner.post(upload_path, content=b"not an image",
                                            headers={"Content-Type": "image/png"}).status_code, 422)
                uploaded = owner.post(upload_path, content=source,
                                      headers={"Content-Type": "image/png", "X-File-Name": "menu.png"})
                self.assertEqual(uploaded.status_code, 201, uploaded.text)
                asset_id = uploaded.json()["asset_id"]
                preview = owner.get(uploaded.json()["preview_url"])
                self.assertEqual(preview.status_code, 200, preview.text)
                self.assertEqual(preview.headers["content-type"], "image/webp")
                self.assertEqual(preview.headers["cdn-cache-control"], "no-store")
                self.assertLessEqual(max(Image.open(io.BytesIO(preview.content)).size), 480)
                self.assertTrue((Path(folder) / "menu" / asset_id / "full.webp").is_file())
                with psycopg.connect(self.dsn) as conn:
                    row = conn.execute(
                        "SELECT storage_key,mime_type,byte_size FROM media_assets WHERE id=%s",
                        (asset_id,),
                    ).fetchone()
                    self.assertEqual(row[0], f"menu/{asset_id}")
                    self.assertEqual(row[1], "image/webp")
                    self.assertGreater(row[2], 0)
                public_path = f"/customer/menu-images/{asset_id}/thumb"
                self.assertEqual(owner.get(public_path).status_code, 404)
                other, _ = self.social_account()
                other_store = other.post("/stores", json={
                    "name": "다른 이미지 매장 " + uuid4().hex[:8], "address": "서울",
                }, headers={"Idempotency-Key": uuid4().hex})
                self.assertEqual(other_store.status_code, 201, other_store.text)
                other_store_id = other_store.json()["store_id"]
                self.assertEqual(other.get(uploaded.json()["preview_url"]).status_code, 403)
                self.assertEqual(other.post(f"/stores/{other_store_id}/settings/menu", json={
                    "name": "타 매장 이미지", "current_price": "9000", "image_asset_id": asset_id,
                }).json()["error"]["code"], "MENU_IMAGE_UNAVAILABLE")
                menu = owner.post(f"/stores/{store_id}/settings/menu", json={
                    "name": "이미지 메뉴", "current_price": "9000", "image_asset_id": asset_id,
                })
                self.assertEqual(menu.status_code, 201, menu.text)
                self.assertEqual(menu.json()["image_asset_id"], asset_id)
                pos_menu = owner.get(f"/stores/{store_id}/pos/menu").json()[0]
                self.assertIn(asset_id, pos_menu["image_url"])
                self.assertEqual(owner.get(pos_menu["image_url"]).status_code, 200)
                backup_menu = owner.post(f"/stores/{store_id}/settings/menu", json={
                    "name": "보조 메뉴", "current_price": "7000",
                })
                self.assertEqual(backup_menu.status_code, 201, backup_menu.text)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (store_id,))
                detail = owner.get(f"/customer/stores/{store_id}")
                self.assertEqual(detail.status_code, 200, detail.text)
                self.assertEqual(next(item for item in detail.json()["menu"]
                                      if item["name"] == "이미지 메뉴")["image_url"], public_path)
                self.assertEqual(owner.get(public_path).status_code, 200)
                owner.patch(f"/stores/{store_id}/settings/menu/{menu.json()['menu_item_id']}",
                            json={"is_active": False})
                self.assertEqual(owner.get(public_path).status_code, 404)
                second_menu = owner.post(f"/stores/{store_id}/settings/menu", json={
                    "name": "공유 이미지 메뉴", "current_price": "8000", "image_asset_id": asset_id,
                })
                self.assertEqual(second_menu.status_code, 201, second_menu.text)
                self.assertEqual(owner.delete(
                    f"/stores/{store_id}/settings/menu/{menu.json()['menu_item_id']}"
                ).status_code, 204)
                self.assertEqual(owner.get(public_path).status_code, 200)
                self.assertTrue((Path(folder) / "menu" / asset_id / "full.webp").is_file())
                self.assertEqual(owner.delete(
                    f"/stores/{store_id}/settings/menu/{second_menu.json()['menu_item_id']}"
                ).status_code, 204)
                self.assertEqual(owner.get(public_path).status_code, 404)
                self.assertFalse((Path(folder) / "menu" / asset_id).exists())
                with psycopg.connect(self.dsn) as conn:
                    self.assertIsNone(conn.execute(
                        "SELECT id FROM media_assets WHERE id=%s", (asset_id,),
                    ).fetchone())
        finally:
            if old_root is None:
                os.environ.pop("EATLOG_MEDIA_ROOT", None)
            else:
                os.environ["EATLOG_MEDIA_ROOT"] = old_root

    def test_representative_photo_is_private_until_publication_and_updates_customer_detail(self):
        owner, _ = self.social_account()
        other, _ = self.social_account()
        store_id = owner.post("/stores", json={
            "name": "대표사진 매장 " + uuid4().hex[:8], "address": "서울",
        }, headers={"Idempotency-Key": uuid4().hex}).json()["store_id"]
        other_store_id = other.post("/stores", json={
            "name": "다른 대표사진 매장 " + uuid4().hex[:8], "address": "서울",
        }, headers={"Idempotency-Key": uuid4().hex}).json()["store_id"]
        buffer = io.BytesIO()
        Image.new("RGB", (640, 400), "blue").save(buffer, format="PNG")
        cache_dir = Path(__file__).resolve().parents[1] / ".cache"
        cache_dir.mkdir(exist_ok=True)
        old_root = os.environ.get("EATLOG_MEDIA_ROOT")
        try:
            with tempfile.TemporaryDirectory(dir=cache_dir) as folder:
                os.environ["EATLOG_MEDIA_ROOT"] = folder
                upload = owner.post(f"/stores/{store_id}/settings/store-images",
                                    content=buffer.getvalue(), headers={"Content-Type": "image/png"})
                self.assertEqual(upload.status_code, 201, upload.text)
                asset_id = upload.json()["asset_id"]
                public_url = f"/customer/store-images/{asset_id}/full"
                self.assertEqual(owner.get(public_url).status_code, 404)
                self.assertEqual(other.put(f"/stores/{other_store_id}/settings/representative-image",
                                           json={"asset_id": asset_id}).status_code, 422)
                saved = owner.put(f"/stores/{store_id}/settings/representative-image",
                                  json={"asset_id": asset_id})
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertEqual(owner.get(f"/stores/{store_id}/settings").json()["representative_image_asset_id"], asset_id)
                self.assertEqual(owner.get(public_url).status_code, 404)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (store_id,))
                detail = owner.get(f"/customer/stores/{store_id}")
                self.assertEqual(detail.status_code, 200, detail.text)
                self.assertEqual(detail.json()["image_urls"], [public_url])
                photo = owner.get(public_url)
                self.assertEqual(photo.status_code, 200)
                conditional = {"If-None-Match": photo.headers["etag"]}
                self.assertEqual(owner.get(public_url, headers=conditional).status_code, 304)
                self.assertEqual(owner.delete(f"/stores/{store_id}/settings/representative-image").status_code, 204)
                self.assertEqual(owner.get(public_url, headers=conditional).status_code, 404)
                self.assertEqual(owner.get(public_url).status_code, 404)
                self.assertEqual(owner.get(f"/customer/stores/{store_id}").json()["image_urls"], [])
        finally:
            if old_root is None:
                os.environ.pop("EATLOG_MEDIA_ROOT", None)
            else:
                os.environ["EATLOG_MEDIA_ROOT"] = old_root

    def test_operating_hours_exceptions_and_booking_share_settings(self):
        from eatlog_api.domains.booking.booking_schedule import operating_windows

        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "영업시간 매장 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        path = f"/stores/{store_id}/settings/hours"
        self.assertEqual(owner.get(path).json()["periods"], [])
        weekly = {"periods": [
            {"weekday": 0, "period_kind": "open", "starts_at": "09:00", "ends_at": "18:00"},
            {"weekday": 0, "period_kind": "break", "starts_at": "12:00", "ends_at": "13:00"},
            {"weekday": 1, "period_kind": "open", "starts_at": "22:00", "ends_at": "02:00",
             "crosses_midnight": True},
        ]}
        saved = owner.put(path, json=weekly)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(len(saved.json()["periods"]), 3)
        pos_hours = owner.get(f"/stores/{store_id}/pos/hours").json()
        self.assertEqual(pos_hours["periods"], saved.json()["periods"])
        self.assertEqual(pos_hours["exceptions"], saved.json()["exceptions"])
        self.assertEqual(pos_hours["timezone"], "Asia/Seoul")
        self.assertIn(pos_hours["current_status"], {"open", "break", "closed"})
        self.assertEqual(owner.get(f"/stores/{store_id}/settings").json()["setup_progress"]["operating_hours"], True)
        self.assertEqual(owner.put(path, json={"periods": [
            *weekly["periods"],
            {"weekday": 0, "period_kind": "open", "starts_at": "17:00", "ends_at": "20:00"},
        ]}).status_code, 422)
        self.assertEqual(owner.put(path, json={"periods": [
            {"weekday": 0, "period_kind": "break", "starts_at": "12:00", "ends_at": "13:00"},
        ]}).status_code, 422)
        self.assertEqual(owner.put(path, json={"periods": [
            {"weekday": 0, "period_kind": "open", "starts_at": "22:00", "ends_at": "02:00",
             "crosses_midnight": False},
        ]}).status_code, 422)
        self.assertEqual(len(owner.get(path).json()["periods"]), 3)

        zone = ZoneInfo("Asia/Seoul")
        monday = datetime(2026, 12, 7, 11, tzinfo=zone)
        wednesday = datetime(2026, 12, 9, 1, tzinfo=zone)
        with psycopg.connect(self.dsn, row_factory=psycopg.rows.dict_row) as conn:
            self.assertEqual(len(operating_windows(conn, UUID(store_id), monday)[0][3]), 1)
            self.assertEqual(operating_windows(conn, UUID(store_id), wednesday)[0][0].isoformat(),
                             "2026-12-08")

        exception_path = f"{path}/exceptions/2026-12-07"
        self.assertEqual(owner.put(exception_path, json={
            "is_closed": False, "starts_at": "10:00", "ends_at": "14:00", "note": "특별 영업",
        }).status_code, 200)
        with psycopg.connect(self.dsn, row_factory=psycopg.rows.dict_row) as conn:
            windows = operating_windows(conn, UUID(store_id), monday)
            self.assertEqual(len(windows), 1)
            self.assertEqual(windows[0][3], [])
        self.assertEqual(owner.put(exception_path, json={
            "is_closed": True, "note": "휴무",
        }).status_code, 200)
        with psycopg.connect(self.dsn, row_factory=psycopg.rows.dict_row) as conn:
            self.assertEqual(operating_windows(conn, UUID(store_id), monday), [])
        self.assertEqual(owner.delete(exception_path).status_code, 204)
        self.assertEqual(owner.delete(exception_path).status_code, 404)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (store_id,))
        detail = owner.get(f"/customer/stores/{store_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(len(detail.json()["weekly_hours"]), 3)
        other, _ = self.social_account()
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(other.get(f"/stores/{store_id}/pos/hours").status_code, 403)
        self.assertEqual(other.put(path, json=weekly).status_code, 403)
        self.assertEqual(other.put(exception_path, json={"is_closed": True}).status_code, 403)

    def test_policy_versions_publish_without_rewriting_existing_reservations_or_waitlist(self):
        from eatlog_api.domains.booking.booking_schedule import active_policy_id

        owner, account_id = self.social_account()
        created = owner.post(
            "/stores", json={"name": "정책 매장 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        path = f"/stores/{store_id}/settings/policies"
        self.assertIsNone(owner.get(path).json()["current_policy"])
        first_body = {
            "request_key": str(uuid4()), "activation": "now",
            "reservation_enabled": True, "waitlist_enabled": True,
            "confirmation_mode": "instant", "booking_unit": "table",
            "slot_minutes": 30, "occupancy_minutes": 90,
            "no_show_grace_minutes": 15, "waitlist_call_grace_minutes": 7,
        }
        self.assertEqual(owner.post(path, json={**first_body, "slot_minutes": None}).status_code, 422)
        first_response = owner.post(path, json=first_body)
        self.assertEqual(first_response.status_code, 201, first_response.text)
        first = first_response.json()["current_policy"]
        self.assertEqual(first_response.json()["published_policy"]["id"], first["id"])
        self.assertEqual(first["version"], 1)
        self.assertEqual(first["waitlist_call_grace_minutes"], 7)
        self.assertTrue(owner.get(f"/stores/{store_id}/settings").json()["setup_progress"]["effective_policy"])

        reservation_id, waitlist_id = uuid4(), uuid4()
        tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
        with psycopg.connect(self.dsn, row_factory=psycopg.rows.dict_row) as conn:
            conn.execute(
                """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,%s,2,%s,%s,'confirmed')""",
                (reservation_id, store_id, account_id, first["id"], tomorrow,
                 tomorrow + timedelta(minutes=90)),
            )
            conn.execute(
                """INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,
                   service_date,queue_number,party_size,status,registered_at)
                   VALUES (%s,%s,%s,%s,%s,1,2,'waiting',now())""",
                (waitlist_id, store_id, account_id, first["id"], tomorrow.date()),
            )

        second_body = {**first_body, "request_key": str(uuid4()),
                       "reservation_enabled": False, "waitlist_enabled": False,
                       "slot_minutes": None, "occupancy_minutes": None,
                       "no_show_grace_minutes": None, "waitlist_call_grace_minutes": None}
        second_response = owner.post(path, json=second_body)
        self.assertEqual(second_response.status_code, 201, second_response.text)
        second = second_response.json()["current_policy"]
        self.assertEqual(second["version"], 2)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(owner.post(path, json=second_body).json()["current_policy"]["id"], second["id"])
        self.assertEqual(owner.post(path, json={**second_body, "waitlist_enabled": True,
                                                "waitlist_call_grace_minutes": 12}).status_code, 409)

        with psycopg.connect(self.dsn, row_factory=psycopg.rows.dict_row) as conn:
            self.assertEqual(str(active_policy_id(conn, UUID(store_id))), second["id"])
            original = conn.execute(
                "SELECT no_show_grace_minutes,waitlist_call_grace_minutes,effective_to FROM operating_policies WHERE id=%s",
                (first["id"],),
            ).fetchone()
            self.assertEqual(original["no_show_grace_minutes"], 15)
            self.assertEqual(original["waitlist_call_grace_minutes"], 7)
            self.assertIsNotNone(original["effective_to"])
            self.assertEqual(str(conn.execute("SELECT policy_id FROM reservations WHERE id=%s",
                                              (reservation_id,)).fetchone()["policy_id"]), first["id"])
            self.assertEqual(str(conn.execute("SELECT policy_id FROM waitlist_entries WHERE id=%s",
                                              (waitlist_id,)).fetchone()["policy_id"]), first["id"])
            with self.assertRaises(psycopg.errors.ExclusionViolation):
                conn.execute(
                    """INSERT INTO operating_policies(id,store_id,version,reservation_enabled,
                       waitlist_enabled,confirmation_mode,booking_unit,effective_from)
                       VALUES (%s,%s,99,false,false,'test','table',now())""",
                    (uuid4(), store_id),
                )
            conn.rollback()

        pending_body = {**first_body, "request_key": str(uuid4()), "activation": "scheduled",
                        "effective_from": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()}
        pending_response = owner.post(path, json=pending_body)
        self.assertEqual(pending_response.status_code, 201, pending_response.text)
        self.assertEqual(pending_response.json()["current_policy"]["id"], second["id"])
        self.assertEqual(pending_response.json()["pending_policy"]["version"], 3)
        self.assertEqual(owner.post(path, json=first_body).json()["published_policy"]["id"], first["id"])
        self.assertEqual(owner.post(path, json={**pending_body, "request_key": str(uuid4())}).status_code, 409)
        self.assertEqual(owner.post(path, json={**pending_body, "effective_from": tomorrow.isoformat(),
                                                "request_key": str(uuid4())}).status_code, 409)
        other, other_id = self.social_account()
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(other.post(path, json=first_body).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
                   VALUES (%s,%s,%s,'manager','active','{"stores.settings.read": true}'::jsonb)""",
                (uuid4(), store_id, other_id),
            )
        self.assertEqual(other.get(path).status_code, 200)

        self.assertEqual(other.post(path, json=first_body).status_code, 403)

    def test_publication_readiness_requires_real_menu_table_plan_hours_and_policy(self):
        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "공개 준비 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        root = f"/stores/{store_id}/settings"
        path = f"{root}/publication-readiness"

        initial = owner.get(path)
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertFalse(initial.json()["ready"])
        self.assertFalse(initial.json()["is_published"])
        self.assertEqual(set(initial.json()["missing"]), {
            "food_category", "active_tables", "published_floor_plan", "active_menu_items",
            "operating_hours", "effective_policy",
        })
        premature = owner.post(f"{root}/publication")
        self.assertEqual(premature.status_code, 409)
        self.assertEqual(premature.json()["error"]["code"], "STORE_PUBLICATION_NOT_READY")
        self.assertFalse(owner.get(f"{root}").json()["is_published"])

        menu_name = "메뉴 " + uuid4().hex[:8]
        menu = owner.post(f"{root}/menu", json={"name": menu_name, "current_price": "9000"})
        self.assertEqual(menu.status_code, 201, menu.text)
        table = owner.post(f"{root}/tables", json={
            "label": "T1", "min_capacity": 1, "max_capacity": 4,
        })
        self.assertEqual(table.status_code, 201, table.text)
        self.assertIn("published_floor_plan", owner.get(path).json()["missing"])
        plan = owner.post(f"{root}/floor-plans/drafts", json={
            "canvas_width": 600, "canvas_height": 400,
        })
        self.assertEqual(plan.status_code, 201, plan.text)
        plan_id = plan.json()["floor_plan_id"]
        placed = owner.put(f"{root}/floor-plans/{plan_id}/placements", json={
            "placements": [{"table_id": table.json()["table_id"],
                            "x": 20, "y": 20, "width": 80, "height": 80}],
        })
        self.assertEqual(placed.status_code, 200, placed.text)
        self.assertIn("published_floor_plan", owner.get(path).json()["missing"])
        self.assertEqual(owner.post(f"{root}/floor-plans/{plan_id}/publish").status_code, 200)
        hours = {"periods": [{"weekday": 0, "period_kind": "open",
                              "starts_at": "09:00", "ends_at": "18:00"}]}
        self.assertEqual(owner.put(f"{root}/hours", json=hours).status_code, 200)
        policy = owner.post(f"{root}/policies", json={
            "request_key": str(uuid4()), "activation": "now", "reservation_enabled": True,
            "waitlist_enabled": True, "confirmation_mode": "instant", "booking_unit": "table",
            "slot_minutes": 30, "occupancy_minutes": 90,
            "no_show_grace_minutes": 15, "waitlist_call_grace_minutes": 10,
        })
        self.assertEqual(policy.status_code, 201, policy.text)

        self.assertEqual(owner.get(path).json()["missing"], ["food_category"])
        self.assertEqual(owner.patch(root, json={"food_category": "한식"}).status_code, 200)

        ready = owner.get(path)
        self.assertEqual(ready.status_code, 200, ready.text)
        self.assertTrue(ready.json()["ready"])
        self.assertEqual(ready.json()["missing"], [])
        self.assertTrue(all(check["complete"] for check in ready.json()["checks"]))
        self.assertFalse(ready.json()["is_published"])
        self.assertEqual(owner.get(f"/customer/stores/{store_id}").status_code, 404)

        menu_id = menu.json()["menu_item_id"]
        self.assertEqual(owner.patch(f"{root}/menu/{menu_id}", json={"is_active": False}).status_code, 200)
        self.assertEqual(owner.get(path).json()["missing"], ["active_menu_items"])
        self.assertEqual(owner.patch(f"{root}/menu/{menu_id}", json={"is_active": True}).status_code, 200)
        self.assertEqual(owner.patch(f"{root}/tables/{table.json()['table_id']}",
                                     json={"is_active": False}).status_code, 200)
        self.assertIn("published_floor_plan", owner.get(path).json()["missing"])
        self.assertEqual(owner.patch(f"{root}/tables/{table.json()['table_id']}",
                                     json={"is_active": True}).status_code, 200)
        self.assertEqual(owner.put(f"{root}/hours", json={"periods": []}).status_code, 200)
        self.assertEqual(owner.get(path).json()["missing"], ["operating_hours"])
        self.assertEqual(owner.put(f"{root}/hours", json=hours).status_code, 200)
        self.assertTrue(owner.get(path).json()["ready"])

        other, other_id = self.social_account()
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(TestClient(self.app).get(path).status_code, 401)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
                   VALUES (%s,%s,%s,'manager','active','{"stores.settings.read": true, "stores.settings.manage": true}'::jsonb)""",
                (uuid4(), store_id, other_id),
            )
        self.assertEqual(other.get(path).status_code, 200)
        self.assertEqual(other.post(f"{root}/publication").status_code, 403)

        session_cookie = owner.cookies.get("eatlog_session")
        def publish_concurrently():
            client = TestClient(self.app)
            client.cookies.set("eatlog_session", session_cookie)
            return client.post(f"{root}/publication")
        with ThreadPoolExecutor(max_workers=2) as executor:
            published = list(executor.map(lambda _: publish_concurrently(), range(2)))
        self.assertEqual([response.status_code for response in published], [200, 200])
        self.assertTrue(all(response.json()["is_published"] and response.json()["ready"]
                            for response in published))
        self.assertEqual(owner.post(f"{root}/publication").status_code, 200)
        self.assertEqual(len(owner.get(f"/customer/stores?q={created.json()['name']}").json()), 1)
        self.assertEqual([row["id"] for row in owner.get(f"/customer/stores?q={menu_name}").json()], [store_id])
        korean = owner.get("/customer/discovery/stores", params={"region": "서울", "category": "한식"})
        japanese = owner.get("/customer/discovery/stores", params={"region": "서울", "category": "일식"})
        self.assertIn(store_id, [row["id"] for row in korean.json()])
        self.assertNotIn(store_id, [row["id"] for row in japanese.json()])
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM store_publication_events WHERE store_id=%s AND actor_account_id=%s",
                (store_id, owner.get("/auth/me").json()["account"]["id"]),
            ).fetchone()[0], 1)
        self.assertEqual(owner.get(f"/customer/stores/{store_id}").status_code, 200)
        self.assertEqual(owner.patch(f"{root}/menu/{menu_id}",
                                     json={"is_active": False}).json()["error"]["code"],
                         "PUBLISHED_STORE_REQUIRES_SETTINGS")
        self.assertEqual(owner.delete(f"{root}/menu/{menu_id}").status_code, 409)
        self.assertEqual(owner.patch(f"{root}/tables/{table.json()['table_id']}",
                                     json={"is_active": False}).status_code, 409)
        self.assertEqual(owner.put(f"{root}/hours", json={"periods": []}).status_code, 409)
        self.assertTrue(owner.get(path).json()["ready"])
        extra = owner.post(f"{root}/menu", json={"name": "추가 메뉴", "current_price": "8000"})
        self.assertEqual(extra.status_code, 201, extra.text)
        self.assertEqual(owner.patch(f"{root}/menu/{menu_id}",
                                     json={"is_active": False}).status_code, 200)
        self.assertEqual(owner.patch(f"{root}/menu/{extra.json()['menu_item_id']}",
                                     json={"is_active": False}).status_code, 409)

    def test_legacy_public_store_can_improve_but_cannot_lose_its_last_menu(self):
        owner, _ = self.social_account()
        created = owner.post(
            "/stores", json={"name": "기존 공개 " + uuid4().hex[:8], "address": "서울"},
            headers={"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(created.status_code, 201, created.text)
        store_id = created.json()["store_id"]
        root = f"/stores/{store_id}/settings"
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE stores SET is_published=true WHERE id=%s", (store_id,))
        menu = owner.post(f"{root}/menu", json={"name": "첫 메뉴", "current_price": "9000"})
        self.assertEqual(menu.status_code, 201, menu.text)
        self.assertFalse(owner.get(f"{root}/publication-readiness").json()["ready"])
        self.assertEqual(owner.delete(f"{root}/menu/{menu.json()['menu_item_id']}").status_code, 409)
        self.assertEqual(len(owner.get(f"{root}/menu").json()), 1)


if __name__ == "__main__":
    unittest.main()
