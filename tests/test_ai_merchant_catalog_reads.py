import json
import os
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException
import httpx
import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from merchant_planner import shadow_shortlist
from eatlog_api.domains.ai import agent, harness, progress, read_views, sessions, tools
from eatlog_api.domains.ai.merchant import catalog_reads, seat_reads


class Connection:
    def __init__(self, now, plans, tables, parents, allocations, blocks):
        self.now, self.plans, self.tables = now, plans, tables
        self.parents, self.allocations, self.blocks = parents, allocations, blocks

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self):
        return self

    def execute(self, query, params=None):
        self.query = query
        if "statement_timestamp() AS now" in query:
            self.rows = [{"now": self.now}]
        elif "FROM floor_plan_versions" in query:
            self.rows = self.plans
        elif "FROM floor_plan_placements p" in query:
            self.rows = self.tables
        elif "SELECT id,parent_resource_id FROM seating_resources" in query:
            self.rows = self.parents
        elif "FROM seat_allocations a" in query:
            self.rows = self.allocations
        elif "FROM seating_blocks" in query:
            self.rows = self.blocks
        else:
            raise AssertionError(query)
        return self

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


class MerchantCatalogReadTests(unittest.TestCase):
    def test_seat_geometry_is_card_only(self):
        from eatlog_api.domains.ai import privacy
        from eatlog_api.domains.ai.merchant import operations_reads

        rows = [dict(table_id=str(uuid4()), label=str(i), pos_state="occupied",
                     floor_plan_id=1, canvas_width=800, canvas_height=500,
                     x=i * 120, y=100, width=96, height=70, rotation=i * 90, shape_code="rect")
                for i in range(2)]
        with patch.object(operations_reads.store_visit_writes, "list_pos_tables", return_value=rows):
            result = operations_reads.pos_tables(uuid4(), uuid4())
            view = read_views.project("store_pos_tables", result)
            placements = view["seat_layout"]["placements"]
            self.assertEqual([(p["x"], p["rotation"]) for p in placements], [(0, 0), (120, 90)])
            self.assertNotIn("table_id", placements[0])
            self.assertNotIn("seat_layout", privacy.ModelBoundary().minimize(result))
            rows[1]["floor_plan_id"] = 2
            self.assertNotIn("seat_layout", operations_reads.pos_tables(uuid4(), uuid4()))
        self.assertEqual(seat_reads.floor_snapshot({}, rows), {})

    @shadow_shortlist
    def test_model_function_call_reaches_merchant_card_and_verified_progress(self):
        requests, events = [], []
        def provider(request):
            payload = json.loads(request.content)
            requests.append(payload)
            if len(requests) == 1:
                return httpx.Response(200, json={"status": "completed", "output": [{
                    "type": "function_call", "call_id": "call-menu", "name": "store_pos_menu",
                    "arguments": "{}"}]})
            return httpx.Response(200, json={"status": "completed", "output": [{
                "type": "message", "content": [{"type": "output_text", "text": "현재 판매 가격은 150,000원입니다."}]}]})
        menu = {"status": "ok", "scope": "active_pos_menus_only", "active_count": 1,
                "matched_count": 1, "shown": 1, "more_results": False,
                "menus": [{"name": "Soup", "description": "Test", "price": "150000.00",
                           "currency": "KRW", "is_active": True}]}
        client = httpx.Client
        lookup = MagicMock(return_value=menu)
        token = progress.listen(events.append)
        try:
            with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "gpt-6-luna"}), \
                 patch.object(agent.httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(provider))), \
                 patch.dict(tools.MERCHANT_SPECS["store_pos_menu"], {"handler": lookup}):
                answer = agent.respond("우리 매장 Soup 가격 알려줘", [], "merchant", uuid4(), uuid4())
        finally:
            progress.stop(token)
        self.assertIn("store_pos_menu", [item["name"] for item in requests[0]["tools"]])
        lookup.assert_called_once()
        self.assertEqual(answer["read_views"][0]["menus"][0]["price"], "150000.00")
        self.assertIn("150000.00", requests[1]["input"][-1]["output"])
        self.assertIn({"stage": "completed", "tool": "store_pos_menu", "message": progress.LABELS["store_pos_menu"]}, events)
        self.assertFalse(answer["reservation_execution_available"])

    def test_menu_counts_price_scope_and_pagination(self):
        store, account = uuid4(), uuid4()
        rows = [{"name": "순대국", "description": "보통", "current_price": 150000,
                 "currency": "KRW", "is_active": True},
                {"name": "옛 메뉴", "description": None, "current_price": 9000,
                 "currency": "KRW", "is_active": False}]
        with patch.object(catalog_reads.store_menu, "list_menu_settings", return_value=rows) as settings, \
             patch.object(catalog_reads.store_menu, "list_pos_menu", return_value=rows[:1]) as pos:
            all_menus = catalog_reads.store_menu_settings(account, store)
            selling = catalog_reads.store_pos_menu(account, store, "순대")
            empty = catalog_reads.store_menu_settings(account, store, "없는 메뉴")
            later = catalog_reads.store_menu_settings(account, store, offset=1)
        self.assertEqual((all_menus["registered_count"], all_menus["active_count"], all_menus["inactive_count"]), (2, 1, 1))
        self.assertEqual(all_menus["menus"][0]["price"], "150000")
        self.assertEqual(selling["menus"][0]["is_active"], True)
        self.assertNotIn("inactive_count", selling)
        self.assertEqual(empty["status"], "no_results")
        self.assertEqual(later["registered_count"], 2)
        self.assertEqual(later["shown"], 1)
        settings.assert_called_with(store, {"id": account})
        pos.assert_called_once_with(store, {"id": account})
        with patch.object(catalog_reads.store_menu, "list_menu_settings", return_value=[]):
            self.assertEqual(catalog_reads.store_menu_settings(account, store)["registered_count"], 0)
        with patch.object(catalog_reads.store_menu, "list_menu_settings", return_value=rows[:1] * 51):
            page = catalog_reads.store_menu_settings(account, store)
            self.assertEqual((page["registered_count"], page["shown"], page["more_results"]), (51, 50, True))

    def test_current_policy_ignores_pending_and_missing(self):
        account, store = uuid4(), uuid4()
        current = {key: None for key in ("version", "effective_from", "reservation_enabled", "waitlist_enabled", "confirmation_mode", "booking_unit", "slot_minutes", "occupancy_minutes", "no_show_grace_minutes", "waitlist_call_grace_minutes", "cancellation_rule")}
        current.update(version=3, slot_minutes=30)
        with patch.object(catalog_reads.store_policies, "get_policies", return_value={"current_policy": current, "pending_policy": {"version": 4}}) as lookup:
            result = catalog_reads.store_current_policy(account, store)
            self.assertEqual(result["policy"]["version"], 3)
            self.assertNotIn("pending_policy", result)
            lookup.assert_called_once_with(store, {"id": account})
        with patch.object(catalog_reads.store_policies, "get_policies", return_value={"current_policy": None, "pending_policy": current}):
            self.assertEqual(catalog_reads.store_current_policy(account, store)["status"], "not_configured")

    def test_called_reservation_still_blocks_seat(self):
        resource = uuid4()
        table = {"id":resource,"label":"T1","parent_resource_id":None,"min_capacity":1,"max_capacity":2}
        hold = {"resource_id":resource,"reservation_id":uuid4(),"reservation_status":"called",
                "visit_id":None,"waitlist_entry_id":None}
        conn = Connection(datetime.now(timezone.utc),[{"id":uuid4(),"version":1}],[table],[table],[hold],[])
        with patch.object(seat_reads.auth,"connection",return_value=conn), patch.object(seat_reads,"authorize"):
            seats=seat_reads.store_current_seats(uuid4(),uuid4())
        self.assertEqual(seats["counts"]["reservation_hold"],1)
        self.assertEqual(seats["counts"]["free"],0)

    def test_current_seats_distinguish_holds_restrictions_and_overdue_arrival(self):
        now = datetime.now(timezone.utc)
        ids = [uuid4() for _ in range(7)]
        tables = [{"id": value, "parent_resource_id": ids[0] if index == 6 else None,
                   "label": f"T{index}", "min_capacity": 1, "max_capacity": 4,
                   "x": 0, "y": 0, "width": 1, "height": 1, "rotation": 0,
                   "shape_code": "rectangle"} for index, value in enumerate(ids)]
        def alloc(index, **changes):
            return {"resource_id": ids[index], "reservation_id": None,
                    "waitlist_entry_id": None, "visit_id": None,
                    "released_at": None, "visit_status": None,
                    "reservation_status": None, "waitlist_status": None, **changes}
        allocations = [alloc(0, visit_id=uuid4(), visit_status="arrived"),
                       alloc(1, reservation_id=uuid4(), reservation_status="confirmed"),
                       alloc(2, waitlist_entry_id=uuid4(), waitlist_status="called"),
                       alloc(6, reservation_id=uuid4(), reservation_status="confirmed")]
        conn = Connection(now, [{"id": uuid4(), "version": 2}], tables,
                          [{"id": row["id"], "parent_resource_id": row["parent_resource_id"]} for row in tables],
                          allocations, [{"resource_id": ids[3]}])
        with patch.object(seat_reads.auth, "connection", return_value=conn), \
             patch.object(seat_reads, "authorize") as permission:
            result = seat_reads.store_current_seats(uuid4(), uuid4())
        self.assertEqual(result["counts"], {"free": 2, "occupied": 0, "reservation_hold": 1,
                                             "waitlist_hold": 1, "restricted": 1, "unknown": 2})
        self.assertEqual(result["tables"][0]["state"], "unknown")
        permission.assert_called_once()
        self.assertEqual(permission.call_args.args[-1], "seating.manage")

    def test_history_permissions_rechecked_after_revocation(self):
        class HistoryConnection:
            def execute(self, query, params):
                self.query, self.params = query, params
                return self

            def fetchall(self):
                return [{"tools_used": ["store_pos_menu", "store_current_seats"]}]

        conn = HistoryConnection()
        with patch("eatlog_api.domains.store_visit_writes.authorize", side_effect=HTTPException(403)) as permission:
            with self.assertRaises(HTTPException):
                sessions.check_merchant_history_permissions(conn, uuid4(), uuid4(), uuid4())
        self.assertEqual(permission.call_args.args[-1], "pos.manage")
        self.assertIn("response_json->'tools_used'", conn.query)

    def test_seat_permission_denied_before_query_and_customer_tool_denied(self):
        conn = Connection(datetime.now(timezone.utc), [], [], [], [], [])
        with patch.object(seat_reads.auth, "connection", return_value=conn), \
             patch.object(seat_reads, "authorize", side_effect=HTTPException(403)):
            with self.assertRaises(HTTPException):
                seat_reads.store_current_seats(uuid4(), uuid4())
        for name in ("store_menu_settings", "store_pos_menu", "store_current_policy", "store_layout_overview", "store_current_seats"):
            self.assertIn(name, harness.registry("merchant"))
            self.assertNotIn(name, harness.registry("customer"))
            with self.assertRaises(ValueError):
                harness.dispatch(name, {}, uuid4(), "customer")

    def test_layout_does_not_use_future_plan_or_double_count_parent(self):
        now = datetime.now(timezone.utc)
        parent, child = uuid4(), uuid4()
        account, store = uuid4(), uuid4()
        tables = [{"table_id": parent, "label": "합석", "min_capacity": 1, "max_capacity": 4, "is_active": True},
                  {"table_id": child, "label": "개별", "min_capacity": 1, "max_capacity": 2, "is_active": True}]
        plans = [{"status": "published", "version": 1, "effective_from": now - timedelta(days=1),
                  "effective_to": None, "canvas_width": 100, "canvas_height": 100, "placements": []},
                 {"status": "published", "version": 2, "effective_from": now + timedelta(days=1),
                  "effective_to": None, "canvas_width": 100, "canvas_height": 100, "placements": []}]
        conn = Connection(now, [], [], [{"id": parent, "parent_resource_id": None},
                                           {"id": child, "parent_resource_id": parent}], [], [])
        with patch.object(catalog_reads.store_layout, "list_tables", return_value=tables), \
             patch.object(catalog_reads.store_layout, "list_plans", return_value=plans), \
             patch.object(catalog_reads.auth, "connection", return_value=conn), \
             patch.object(catalog_reads, "authorize"):
            result = catalog_reads.store_layout_overview(account, store)
        self.assertEqual(result["plan_version"], 1)
        self.assertEqual(result["max_capacity_without_parent_duplicates"], 2)
        self.assertEqual(result["registered_count"], 2)
        self.assertEqual(read_views.project("store_layout_overview", result)["plan_version"], 1)


class MerchantCatalogDatabaseTests(unittest.TestCase):
    def test_isolated_database_read_scope_and_live_seats(self):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
        if not dsn:
            self.skipTest("Dedicated test DB required")
        settings = conninfo_to_dict(dsn)
        if settings.get("host") not in ("localhost", "127.0.0.1", "::1") or not settings.get("dbname", "").endswith("_test"):
            raise RuntimeError("Refusing writes outside loopback *_test database")
        with psycopg.connect(dsn, row_factory=dict_row) as conn:
            try:
                owner, staff, store, other = uuid4(), uuid4(), uuid4(), uuid4()
                now = datetime.now(timezone.utc)
                for account in (owner, staff):
                    conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Test')", (account,))
                for location in (store, other):
                    conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Test','Test','Asia/Seoul','active')", (location,))
                conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')", (uuid4(), store, owner))
                conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions) VALUES (%s,%s,%s,'staff','active',%s::jsonb)", (uuid4(), store, staff, '{"pos.manage":true}'))
                for location, name, price, active in ((store, "Soup", 150000, True), (store, "Hidden", 9000, False), (other, "Foreign", 100, True)):
                    conn.execute("INSERT INTO menu_items(id,store_id,name,description,current_price,currency,is_active) VALUES (%s,%s,%s,'Test',%s,'KRW',%s)", (uuid4(), location, name, price, active))
                policy = uuid4()
                conn.execute("""INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,slot_minutes,occupancy_minutes,no_show_grace_minutes,waitlist_call_grace_minutes,effective_from,effective_to)
                    VALUES (%s,%s,1,true,true,'instant','table',30,90,15,10,%s,%s)""", (policy, store, now - timedelta(days=1), now + timedelta(days=1)))
                conn.execute("""INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,slot_minutes,occupancy_minutes,no_show_grace_minutes,waitlist_call_grace_minutes,effective_from)
                    VALUES (%s,%s,2,true,true,'instant','table',45,90,15,10,%s)""", (uuid4(), store, now + timedelta(days=1)))
                plan = uuid4()
                conn.execute("INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height,effective_from) VALUES (%s,%s,1,'published',100,100,%s)", (plan, store, now - timedelta(days=1)))
                ids = [uuid4() for _ in range(5)]
                for index, table in enumerate(ids):
                    conn.execute("INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity,is_active) VALUES (%s,%s,'table',%s,1,4,true)", (table, store, f'T{index}'))
                    conn.execute("INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code) VALUES (%s,%s,%s,%s,0,0,1,1,0,'rectangle')", (uuid4(), store, plan, table))
                visit = uuid4()
                conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')", (visit, store, now - timedelta(hours=2)))
                conn.execute("INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,status,is_blocking) VALUES (%s,%s,%s,%s,%s,%s,%s,'occupied',true)", (uuid4(), store, ids[0], plan, visit, now - timedelta(hours=2), now - timedelta(minutes=1)))
                reservation = uuid4()
                conn.execute("INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,2,%s,%s,'confirmed')", (reservation, store, policy, now - timedelta(minutes=10), now + timedelta(minutes=50)))
                conn.execute("INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status,is_blocking) VALUES (%s,%s,%s,%s,%s,%s,%s,'reserved',true)", (uuid4(), store, ids[1], plan, reservation, now - timedelta(minutes=10), now + timedelta(minutes=50)))
                waiting = uuid4()
                conn.execute("INSERT INTO waitlist_entries(id,store_id,policy_id,service_date,queue_number,party_size,status,registered_at) VALUES (%s,%s,%s,%s,1,2,'called',%s)", (waiting, store, policy, now.date(), now - timedelta(minutes=15)))
                conn.execute("INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status,is_blocking) VALUES (%s,%s,%s,%s,%s,%s,%s,'held',true)", (uuid4(), store, ids[2], plan, waiting, now - timedelta(minutes=5), now + timedelta(minutes=5)))
                conn.execute("INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason) VALUES (%s,%s,%s,%s,%s,'Test')", (uuid4(), store, ids[3], now - timedelta(minutes=5), now + timedelta(minutes=30)))

                @contextmanager
                def reuse_connection():
                    yield conn

                with patch.object(catalog_reads.auth, "connection", side_effect=reuse_connection):
                    menu = catalog_reads.store_menu_settings(owner, store)
                    self.assertEqual((menu["registered_count"], menu["active_count"]), (2, 1))
                    self.assertEqual({item["name"]: item["price"] for item in menu["menus"]}["Soup"], "150000.00")
                    self.assertEqual(catalog_reads.store_pos_menu(staff, store)["active_count"], 1)
                    with self.assertRaises(HTTPException):
                        catalog_reads.store_menu_settings(staff, store)
                    self.assertEqual(catalog_reads.store_current_policy(owner, store)["policy"]["slot_minutes"], 30)
                    self.assertEqual(catalog_reads.store_layout_overview(owner, store)["registered_count"], 5)
                    seats = seat_reads.store_current_seats(owner, store)
                    self.assertEqual(len(seats["seat_layout"]["placements"]), 5)
                    self.assertEqual(seats["counts"], {"free": 1, "occupied": 1, "reservation_hold": 1,
                                                       "waitlist_hold": 1, "restricted": 1, "unknown": 0})
                    with self.assertRaises(HTTPException):
                        seat_reads.store_current_seats(staff, store)
                    with self.assertRaises(HTTPException):
                        catalog_reads.store_menu_settings(owner, other)
                    conversation, turn = uuid4(), uuid4()
                    conn.execute("INSERT INTO ai_sessions(id,account_id,request_key,mode,store_id) VALUES (%s,%s,%s,'merchant',%s)", (conversation, staff, uuid4(), store))
                    conn.execute("""INSERT INTO ai_turns(id,session_id,request_key,request_digest,status,response_json,completed_at)
                        VALUES (%s,%s,%s,%s,'completed',%s::jsonb,now())""", (turn, conversation, uuid4(), "0" * 64, '{"tools_used":["store_menu_settings"]}'))
                    with self.assertRaises(HTTPException):
                        sessions.load_session(conn, conversation, staff)
            finally:
                conn.rollback()


if __name__ == "__main__":
    unittest.main()
