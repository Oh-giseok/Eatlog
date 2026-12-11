"""Independent PostgreSQL transactions for customer confirmation and replay."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from eatlog_api import auth
from eatlog_api.domains.ai import customer_decisions, write_preview
from eatlog_api.main import app


class CustomerDecisionsDB(TestCase):
    def setUp(self):
        self.dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not self.dsn or not conninfo_to_dict(self.dsn)["dbname"].endswith("_test"):
            self.skipTest("Dedicated test database required")
        media = self.enterContext(TemporaryDirectory(prefix="eatlog-approval-media-"))
        self.enterContext(patch.dict(os.environ, {"EATLOG_MEDIA_ROOT":media}))
        self.schema = "approval_test_" + uuid4().hex
        with psycopg.connect(self.dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.drop_schema)
        self.enterContext(patch.object(auth, "connection", side_effect=self.connect))
        self.account, self.store, self.table, plan = [uuid4() for _ in range(4)]
        self.token = uuid4().hex
        now = datetime.now(UTC)
        self.start = (now + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
        with self.connect() as conn:
            for path in sorted((Path(__file__).resolve().parents[1] / "database/migrations").glob("[0-9]*.sql")):
                conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','시험 고객')", (self.account,))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",(auth.digest(self.token),self.account))
            conn.execute("INSERT INTO stores(id,name,address,timezone,status,is_published) VALUES (%s,'연동 시험 식당','시험 주소','UTC','active',true)",(self.store,))
            conn.execute("""INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,
                         booking_unit,no_show_grace_minutes,occupancy_minutes,slot_minutes,effective_from)
                         VALUES (%s,%s,1,true,true,'instant','table',10,30,15,now()-interval '1 day')""",(uuid4(),self.store))
            conn.execute("""INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height,effective_from)
                         VALUES (%s,%s,1,'published',100,100,now()-interval '1 day')""",(plan,self.store))
            conn.execute("INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity) VALUES (%s,%s,'table','T1',1,4)",(self.table,self.store))
            conn.execute("""INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
                         VALUES (%s,%s,%s,%s,0,0,10,10,0,'rectangle')""",(uuid4(),self.store,plan,self.table))
            for day in range(7):
                conn.execute("INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight) VALUES (%s,%s,%s,'open','00:00','23:59:59',false)",(uuid4(),self.store,day))
        self.client = self.enterContext(TestClient(app, raise_server_exceptions=False))
        self.client.cookies.set(auth.COOKIE, self.token)
        resp = self.client.post("/ai/sessions", json={"mode":"customer","request_key":str(uuid4())})
        self.session = resp.json()["id"]

    def connect(self):
        return psycopg.connect(self.dsn, options=f"-c search_path={self.schema},public", row_factory=dict_row)

    def drop_schema(self):
        with psycopg.connect(self.dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))

    def prepare(self, action, **args):
        request = {"action":action, **args}
        def simulated_response(*unused, **kwargs):
            card = write_preview.prepare_preview(self.account, "customer", None, {"request":request})
            write_preview.remember_request(request)
            return {"answer":"요청을 확인해 주세요.", "confirmations":[card], "tools_used":[write_preview.TOOL_NAME]}
        with patch("eatlog_api.domains.ai.sessions.respond", side_effect=simulated_response):
            result = self.client.post(f"/ai/sessions/{self.session}/messages",json={"message":"확인", "request_key":str(uuid4())})
        self.assertEqual(result.status_code,201,result.text)
        self.assertNotIn("_customer_decision",result.json())
        return f"/ai/sessions/{self.session}/confirmations/"+result.json()["confirmations"][0]["confirmation_id"]

    def selection(self,party=2):
        return {"table_id":str(self.table),"scheduled_start":self.start.isoformat(),"party_size":party}

    def confirm(self,url):
        result=self.client.post(url,json={"decision":"confirm"})
        self.assertEqual(result.status_code,200,result.text)
        return result.json()["state"]

    def merchant_case(self, actions, *, live=False):
        with self.connect() as conn:
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
                         (uuid4(), self.store, self.account))
            conn.execute("UPDATE operating_policies SET waitlist_call_grace_minutes=10 WHERE store_id=%s", (self.store,))
            entry = uuid4()
            conn.execute("""INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                         queue_number,party_size,status,registered_at) SELECT %s,store_id,%s,id,current_date,1,2,'waiting',now()
                         FROM operating_policies WHERE store_id=%s""", (entry,self.account,self.store))
        session = self.client.post("/ai/sessions",json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]
        reservation=uuid4()
        if any("reservation" in action for action in actions):
            with self.connect() as conn:
                conn.execute("""INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status)
                             SELECT %s,store_id,id,2,now()-interval '1 minute',now()+interval '29 minutes','confirmed'
                             FROM operating_policies WHERE store_id=%s""",(reservation,self.store))
                conn.execute("""INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
                             SELECT %s,store_id,%s,id,%s,now()-interval '1 minute',now()+interval '29 minutes','reserved'
                             FROM floor_plan_versions WHERE store_id=%s""",(uuid4(),self.table,reservation,self.store))
        if "recall_waitlist" in actions:
            with self.connect() as conn:
                conn.execute("UPDATE waitlist_entries SET status='call_expired',called_at=now()-interval '20 minutes',is_active=false WHERE id=%s",(entry,))
            from eatlog_api.domains.ai import tools
            recovery = tools.execute("store_recall_candidates", {}, self.account, "merchant", self.store)
            self.assertEqual(recovery["entries"], [])
            from eatlog_api.domains.ai import read_views
            self.assertIsNone(read_views.project("store_recall_candidates", recovery))
            original = self.business_snapshot()
        for action in actions:
            args = {"action":action,"entry_id":str(entry)}
            if "reservation" in action:
                args = {"action":action, "reservation_id":str(reservation)}
            if "cancel" in action:
                args["reason"]="고객 요청"
            if action in ("call_waitlist","recall_waitlist"):
                args["table_id"] = str(self.table)
            def respond(*unused, **kwargs):
                card = write_preview.prepare_preview(self.account,"merchant",self.store,{"request":args})
                write_preview.remember_request(args)
                return {"answer":"확인해 주세요.", "confirmations":[card],"tools_used":[write_preview.TOOL_NAME]}
            from contextlib import nullcontext
            questions={"call_waitlist":"현재 첫 번째 대기 팀을 T1 테이블로 호출해 주세요.",
                       "admit_waitlist":"방금 호출한 1번 대기 팀을 입장 처리해 주세요.",
                       "recall_waitlist":"호출 만료된 1번 대기 팀을 T1 테이블로 재호출해 주세요.",
                       "staff_cancel_waitlist":"대기 번호 1번을 고객 요청 사유로 취소해 주세요.",
                       "admit_reservation":"현재 입장 가능한 예약을 조회하고 T1의 2명 예약을 입장 처리해 주세요.",
                       "staff_cancel_reservation":"오늘 T1 테이블의 2명 예약을 고객 요청 사유로 취소해 주세요."}
            with nullcontext() if live else patch("eatlog_api.domains.ai.sessions.respond",side_effect=respond):
                result=self.client.post(f"/ai/sessions/{session}/messages",json={"message":questions[action],"request_key":str(uuid4())})
            if action == "recall_waitlist":
                self.assertEqual(result.status_code, 409, result.text)
                self.assertEqual(result.json()["error"]["code"], "WAITLIST_STATE_CONFLICT")
                self.assertEqual(self.business_snapshot(), original)
                history = self.client.get(f"/ai/sessions/{session}/messages").json()["messages"]
                self.assertFalse(any(m.get("confirmations") for m in history))
                return
            self.assertEqual(result.status_code,201,result.text)
            self.assertTrue(result.json().get("confirmations"),(result.json().get("answer"),result.json().get("tools_used")))
            url=f"/ai/sessions/{session}/confirmations/"+result.json()["confirmations"][0]["confirmation_id"]
            self.assertEqual(self.client.post(url,json={"decision":"confirm","store_id":str(uuid4())}).status_code,403)
            with self.connect() as conn:
                conn.execute("UPDATE store_staff SET role_code='staff',permissions='{}' WHERE account_id=%s",(self.account,))
            decision={"decision":"confirm","store_id":str(self.store)}
            self.assertEqual(self.client.post(url,json=decision).status_code,403)
            with self.connect() as conn:
                conn.execute("UPDATE store_staff SET role_code='owner' WHERE account_id=%s",(self.account,))
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _: self.client.post(url,json=decision),range(2)))
            for result in results:
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(result.json()["state"],"completed",result.text)
        with self.connect() as conn:
            status = conn.execute("SELECT status FROM waitlist_entries WHERE id=%s",(entry,)).fetchone()["status"]
            if actions[-1] in ("call_waitlist","recall_waitlist","admit_waitlist","staff_cancel_waitlist"):
                self.assertEqual(status, {"call_waitlist":"called","recall_waitlist":"called","admit_waitlist":"admitted","staff_cancel_waitlist":"cancelled"}[actions[-1]])
            else:
                self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s",(reservation,)).fetchone()["status"],
                                 "admitted" if actions[-1]=="admit_reservation" else "cancelled")
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM ai_messages WHERE session_id=%s AND content=%s",
                                         (session,customer_decisions.SUCCESS_MESSAGES[actions[-1]])).fetchone()["n"],1)

    def test_merchant_call_and_admission(self):
        self.merchant_case(["call_waitlist","admit_waitlist"])

    def test_merchant_recall(self):
        self.merchant_case(["recall_waitlist"])

    def test_merchant_waitlist_cancel(self):
        self.merchant_case(["staff_cancel_waitlist"])

    def test_merchant_reservation_cancel(self):
        self.merchant_case(["staff_cancel_reservation"])

    def test_merchant_reservation_admission(self):
        self.merchant_case(["admit_reservation"])

    def staff_owner(self):
        with self.connect() as conn:
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",(uuid4(),self.store,self.account))
        return self.staff_actions()

    def business_snapshot(self):
        # Separate test schema per case. Compare committed business rows without including AI turns or audit.
        tables=("stores","operating_policies","operating_hours","operating_exceptions","seating_resources",
                "menu_items","reservations","waitlist_entries","visits","seat_allocations","sales_orders","sales_order_items",
                "reviews","review_replies","complaints","complaint_messages","customer_notes","store_campaigns","issued_coupons")
        with self.connect() as conn:
            return {table:conn.execute(sql.SQL("SELECT md5(COALESCE(string_agg(r::text, '|' ORDER BY r::text), '')) AS hash FROM {} r").format(
                sql.Identifier(table))).fetchone()["hash"] for table in tables}

    def staff_actions(self):
        session=self.client.post("/ai/sessions",json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]

        def prepare(action, **values):
            request={"action":action,**values}
            original=self.business_snapshot()
            import json
            import httpx
            from eatlog_api.domains.ai import agent
            real_client=httpx.Client
            def model(http_request):
                self.assertEqual(str(http_request.url),"https://api.openai.com/v1/responses")
                schema=next(tool for tool in json.loads(http_request.content)["tools"] if tool["name"]==write_preview.TOOL_NAME)
                self.assertIn(action,schema["parameters"]["properties"]["request"]["discriminator"]["mapping"])
                call={"type":"function_call","name":write_preview.TOOL_NAME,"call_id":"fixture-call",
                      "arguments":json.dumps({"request":request})}
                return httpx.Response(200,json={"id":"fixture-response","status":"completed","output":[call]})
            with patch.dict(os.environ,{"OPENAI_API_KEY":"offline-fixture","EATLOG_OPENAI_MODEL":"gpt-6-luna"}), patch.object(
                    agent.httpx,"Client",side_effect=lambda **kwargs:real_client(transport=httpx.MockTransport(model))):
                response=self.client.post(f"/ai/sessions/{session}/messages",json={"message":"선택한 업무를 준비해 주세요","request_key":str(uuid4())})
            self.assertEqual(response.status_code,201,response.text)
            self.assertEqual(response.json()["answer"], "변경 내용을 확인해 주세요. 승인하시면 적용하겠습니다.")
            history = self.client.get(f"/ai/sessions/{session}/messages").json()["messages"]
            self.assertEqual(history[-1]["content"], response.json()["answer"])
            self.assertIsNotNone(history[-1]["display_at"])
            self.assertLessEqual(history[-2]["display_at"], history[-1]["display_at"])
            self.assertEqual(original,self.business_snapshot(),"Preview changed business data")
            return f"/ai/sessions/{session}/confirmations/"+response.json()["confirmations"][0]["confirmation_id"]

        def apply(url, state="completed"):
            original=self.business_snapshot()
            denied=self.client.post(url,json={"decision":"confirm","store_id":str(uuid4())})
            self.assertEqual(denied.status_code,403)
            self.assertEqual(self.business_snapshot(),original)
            for attempt in range(2):
                response=self.client.post(url,json={"decision":"confirm","store_id":str(self.store)})
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json()["state"],state,response.text)
                current=self.business_snapshot()
                if attempt==0 and state=="completed":
                    self.assertNotEqual(current,original)
                else:
                    self.assertEqual(current,original,"Decision replay or rejection changed business rows")
                original=current

        return prepare,apply

    def test_representative_menu_changed_after_preview_requires_new_approval(self):
        prepare, apply = self.staff_owner()
        for index in range(3):
            apply(prepare("create_menu_item", changes={
                "name": f"대표 메뉴 검수 {index}", "current_price": "5000", "is_representative": index == 0,
            }))
        with self.connect() as conn:
            ids = [row["id"] for row in conn.execute("SELECT id FROM menu_items ORDER BY name")]
        decision = prepare("update_menu_item", menu_id=str(ids[2]), changes={"is_representative": True})
        with self.connect() as conn:
            conn.execute("UPDATE menu_items SET is_representative=false WHERE id=%s", (ids[0],))
            conn.execute("UPDATE menu_items SET is_representative=true WHERE id=%s", (ids[1],))
        response = self.client.post(decision, json={"decision": "confirm", "store_id": str(self.store)})
        self.assertEqual(response.json()["state"], "changed", response.text)
        with self.connect() as conn:
            chosen = conn.execute("SELECT id FROM menu_items WHERE is_representative").fetchone()["id"]
        self.assertEqual(chosen, ids[1])

    def test_campaign_and_membership_policy_approval(self):
        prepare, apply = self.staff_owner()
        apply(prepare("update_membership_earn_rate", changes={"earn_rate_bps": 275}))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT membership_earn_rate_bps FROM stores WHERE id=%s",(self.store,)).fetchone()["membership_earn_rate_bps"],275)
        def member():
            with self.connect() as conn:
                customer = uuid4()
                conn.execute("INSERT INTO store_customers(id,store_id,status,display_name) VALUES (%s,%s,'active','검수 회원')",(customer,self.store))
                conn.execute("INSERT INTO store_memberships(id,store_id,store_customer_id,phone_lookup_hash,registered_by_account_id) VALUES (%s,%s,%s,%s,%s)",
                             (uuid4(),self.store,customer,uuid4().hex*2,self.account))
        now=datetime.now(UTC)
        response=self.client.post(f"/stores/{self.store}/campaigns",json={"request_key":str(uuid4()),"title":"지역 회원 검수","starts_at":now.isoformat(),
                "ends_at":(now+timedelta(days=3)).isoformat()})
        self.assertEqual(response.status_code,201,response.text)
        member()
        params={"campaign_title":"지역 회원 검수","audience":"all_active_unissued_members","coupon":{"name":"회원 할인","discount_amount":100,"minimum_payment_amount":500}}
        pending=prepare("issue_campaign_coupons",**params)
        member()
        apply(pending,"changed")
        apply(prepare("issue_campaign_coupons",**params))
        apply(prepare("set_campaign_app_visibility",campaign_title="지역 회원 검수",app_visible=True))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM issued_coupons").fetchone()["n"],2)
            self.assertTrue(conn.execute("SELECT app_visible FROM store_campaigns").fetchone()["app_visible"])

    def test_staff_pos_and_walkin(self):
        prepare,apply=self.staff_owner()
        apply(prepare("seat_walk_in",table_id=str(self.table),party_size=2))
        apply(prepare("create_menu_item",changes={"name":"검수 한상","current_price":"10000"}))
        with self.connect() as conn:
            visit=str(conn.execute("SELECT id FROM visits").fetchone()["id"])
            menu=str(conn.execute("SELECT id FROM menu_items").fetchone()["id"])
        def items(q):
            return [{"menu_item_id":menu,"quantity":q}]
        apply(prepare("create_order",visit_id=visit,items=items(1)))
        with self.connect() as conn:
            orders=conn.execute("SELECT id,gross_amount FROM sales_orders").fetchall()
            self.assertEqual([o["gross_amount"] for o in orders],[10000])
            order=str(orders[0]["id"])
        for action,q,total in [("update_order",2,20000),("append_order_items",1,30000)]:
            apply(prepare(action,visit_id=visit,order_id=order,items=items(q)))
            with self.connect() as conn:
                self.assertEqual(conn.execute("SELECT gross_amount FROM sales_orders WHERE id=%s",(order,)).fetchone()["gross_amount"],total)
        apply(prepare("cancel_order",visit_id=visit,order_id=order))
        from eatlog_api.domains.ai import merchant_records
        with self.connect() as conn:
            with self.assertRaises(HTTPException) as denied:
                merchant_records.prepare(conn, self.store, self.account, {"action":"depart_visit","visit_id":visit})
            self.assertEqual(denied.exception.detail["code"], "VISIT_CANCEL_REQUIRED")
            self.assertIsNone(conn.execute("SELECT completed_at FROM visits").fetchone()["completed_at"])
        apply(prepare("create_order",visit_id=visit,items=items(1)))
        with self.connect() as conn:
            paid_order = conn.execute("SELECT id FROM sales_orders WHERE id <> %s", (order,)).fetchone()["id"]
        payment = self.client.post(f"/stores/{self.store}/visits/{visit}/orders/{paid_order}/payments",
                                   json={"source_key":"fixture-depart","amount":"10000.00","method_code":"cash"})
        self.assertEqual(payment.status_code, 201, payment.text)
        apply(prepare("depart_visit",visit_id=visit))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM sales_orders WHERE id=%s", (order,)).fetchone()["status"],"cancelled")
            self.assertIsNotNone(conn.execute("SELECT completed_at FROM visits").fetchone()["completed_at"])

    def test_staff_waiting_and_expirations(self):
        prepare,apply=self.staff_owner()
        with self.connect() as conn:
            conn.execute("UPDATE operating_policies SET waitlist_call_grace_minutes=10,no_show_grace_minutes=10 WHERE store_id=%s",(self.store,))
        apply(prepare("create_walk_in_waitlist",party_size=2))
        with self.connect() as conn:
            rows=conn.execute("SELECT id,party_size FROM waitlist_entries").fetchall()
            self.assertEqual([r["party_size"] for r in rows],[2])
            entry=str(rows[0]["id"])
        apply(prepare("edit_waitlist_entry",entry_id=entry,changes={"party_size":3}))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT party_size FROM waitlist_entries").fetchone()["party_size"],3)
            conn.execute("UPDATE waitlist_entries SET status='called',called_at=now()-interval '20 minutes' WHERE id=%s",(entry,))
            conn.execute("""INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status)
                         SELECT %s,store_id,%s,id,%s,now()-interval '20 minutes',now()-interval '10 minutes','called_hold'
                         FROM floor_plan_versions WHERE store_id=%s""",(uuid4(),self.table,entry,self.store))
            reservation=uuid4()
            conn.execute("""INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status)
                         SELECT %s,store_id,id,2,now()-interval '20 minutes',now()+interval '10 minutes','confirmed'
                         FROM operating_policies WHERE store_id=%s""",(reservation,self.store))
        apply(prepare("expire_waitlist_call",entry_id=entry))
        with self.connect() as conn:
            conn.execute("""INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
                         SELECT %s,store_id,%s,id,%s,now()-interval '20 minutes',now()+interval '10 minutes','reserved'
                         FROM floor_plan_versions WHERE store_id=%s""",(uuid4(),self.table,reservation,self.store))
        apply(prepare("expire_reservation_grace",reservation_id=str(reservation)))
        with self.connect() as conn:
            row = conn.execute("SELECT status,is_active FROM waitlist_entries WHERE id=%s", (entry,)).fetchone()
            self.assertEqual(row, {"status":"cancelled","is_active":False})
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking",(entry,)).fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT status FROM reservations").fetchone()["status"],"grace_expired")

    def test_staff_settings_against_settings_screen(self):
        from eatlog_api.domains import store_hours, store_layout, store_menu, store_policies, store_settings
        with self.connect() as conn:
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,permissions,status) VALUES (%s,%s,%s,'staff',%s,'active')",
                         (uuid4(),self.store,self.account,'{"stores.settings.manage":true,"stores.settings.read":true}'))
            conn.execute("UPDATE operating_policies SET waitlist_call_grace_minutes=10 WHERE store_id=%s",(self.store,))
            conn.execute("UPDATE operating_hours SET ends_at='23:59' WHERE store_id=%s",(self.store,))
        account={"id":self.account}
        prepare,apply=self.staff_actions()
        apply(prepare("update_settings",changes={"address":"검수 주소"}))
        self.assertEqual(store_settings.get_settings(self.store,account)["address"],"검수 주소")
        apply(prepare("create_menu_item",changes={"name":"정원 한상","current_price":"12000"}))
        menus=store_menu.list_menu_settings(self.store,account)
        self.assertEqual(len(menus),1)
        item=menus[0]["menu_item_id"]
        apply(prepare("update_menu_item",menu_id=str(item),changes={"current_price":"13000"}))
        self.assertEqual(store_menu.list_menu_settings(self.store,account)[0]["current_price"],13000)
        apply(prepare("create_menu_item",changes={"name":"둘째 메뉴","current_price":"1000"}))
        apply(prepare("delete_menu_item",menu_id=str(item)))
        self.assertEqual([m["name"] for m in store_menu.list_menu_settings(self.store,account)],["둘째 메뉴"])
        apply(prepare("create_table",changes={"label":"창가","min_capacity":1,"max_capacity":3}))
        apply(prepare("update_table",table_id=str(self.table),changes={"max_capacity":6}))
        self.assertEqual({r["label"]:r["max_capacity"] for r in store_layout.list_tables(self.store,account)},{"T1":6,"창가":3})
        apply(prepare("publish_policy",changes={"occupancy_minutes":90}))
        with self.connect() as conn:
            policy=store_policies.list_policies(conn,self.store)["current_policy"]
            self.assertEqual((policy["occupancy_minutes"],policy["slot_minutes"]),(90,15))
        apply(prepare("replace_weekly_hours",weekdays=[0],period_kind="open",periods=[{"weekday":0,"starts_at":"10:00","ends_at":"21:00","period_kind":"open"}]))
        session = self.client.get("/ai/sessions").json()[0]["id"]
        receipt = self.client.get(f"/ai/sessions/{session}/messages").json()["messages"][-1]
        self.assertIn("10:00~21:00", receipt["content"])
        self.assertEqual(receipt["read_views"][0]["weekly_hours"][0]["starts_at"], "10:00:00")
        periods=store_hours.get_hours(self.store,account)["periods"]
        self.assertEqual(len(periods),7)
        self.assertEqual(str(periods[0]["starts_at"]),"10:00:00")
        apply(prepare("put_exception",service_date="2030-12-25",changes={"is_closed":True}))
        self.assertTrue(store_hours.get_hours(self.store,account)["exceptions"][0]["is_closed"])
        apply(prepare("delete_exception",service_date="2030-12-25"))
        self.assertEqual(store_hours.get_hours(self.store,account)["exceptions"],[])
        activation=(datetime.now(UTC)+timedelta(days=4)).isoformat()
        apply(prepare("publish_policy",changes={"waitlist_call_grace_minutes":15},effective_from=activation))
        with self.connect() as conn:
            versions=store_policies.list_policies(conn,self.store)
            self.assertEqual(versions["current_policy"]["waitlist_call_grace_minutes"],10)
            self.assertEqual(versions["pending_policy"]["waitlist_call_grace_minutes"],15)
        url=prepare("update_settings",changes={"address":"재승인 주소"})
        store_settings.update_settings(self.store,store_settings.BasicStoreUpdate(address="다른 직원 변경"),account)
        apply(url,"changed")
        self.assertEqual(store_settings.get_settings(self.store,account)["address"],"다른 직원 변경")

    def test_structured_selection_requires_current_conversation_offer(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "unit-test", "EATLOG_OPENAI_MODEL": "gpt-6-luna"}):
            response = self.client.post(f"/ai/sessions/{self.session}/messages", json={
                "request_key": str(uuid4()), "message": "선택한 좌석 예약 내용을 확인할게요.",
                "screen_context": {"page": "reservation", "reservation_step": "select_table",
                                   "selected_store_id": str(self.store), "reservation_start": self.start.isoformat(),
                                   "selected_table_id": str(self.table), "party_size": 2}})
        self.assertEqual(response.status_code, 409)
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"], 0)

    def test_booking_lifecycle_and_atomic_replay(self):
        url=self.prepare("create_reservation",request={"store_id":str(self.store),**self.selection()})
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"],0)
        actual=customer_decisions._invoke_shared_service
        def interrupt(*args):
            actual(*args)
            raise RuntimeError("rollback after business write")
        with patch.object(customer_decisions,"_invoke_shared_service",side_effect=interrupt):
            self.assertEqual(self.client.post(url,json={"decision":"confirm"}).status_code,500)
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"],0)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(self.confirm,[url,url])),["completed","completed"])
        with self.connect() as conn:
            records=conn.execute("SELECT id FROM reservations").fetchall()
            self.assertEqual(len(records),1)
        rid=str(records[0]["id"])
        changed=self.prepare("change_reservation",reservation_id=rid,selection=self.selection(3))
        self.assertEqual(self.confirm(changed),"completed")
        cancel=self.prepare("cancel_reservation",reservation_id=rid)
        self.assertEqual(self.confirm(cancel),"completed")
        history=self.client.get(f"/ai/sessions/{self.session}/messages").json()["messages"]
        approvals = [m for m in history if m.get("confirmations")]
        self.assertEqual(len(approvals), 3)
        self.assertTrue(all(m["confirmations"][0]["state"] == "completed" for m in approvals))
        receipts = [m for m in history if m["role"] == "assistant" and not m.get("confirmations")]
        self.assertEqual([m["content"] for m in receipts], ["예약이 확정되었습니다!", "예약이 변경되었습니다.", "예약이 취소되었습니다."])
        self.assertEqual(receipts[0]["read_views"], [{"kind": "reservation_completed", "status": "confirmed",
                         "store_name": "연동 시험 식당", "table_label": "T1", "party_size": 2, "timezone":"UTC",
                         "scheduled_start": self.start.isoformat().replace("+00:00","Z")}])
        with self.connect() as conn:
            row=conn.execute("SELECT status,party_size FROM reservations WHERE id=%s",(rid,)).fetchone()
            self.assertEqual(row,{"status":"cancelled","party_size":3})

    def test_service_rejection_is_terminal(self):
        from fastapi import HTTPException
        url = self.prepare("submit_inquiry",store_id=str(self.store),subject="시험",body="확인")
        with patch.object(customer_decisions.records,"execute",side_effect=HTTPException(422,detail="invalid")):
            self.assertEqual(self.confirm(url),"failed")
        self.assertEqual(self.confirm(url),"failed")
        history = self.client.get(f"/ai/sessions/{self.session}/messages").json()["messages"]
        self.assertFalse(any(m["content"] in customer_decisions.SUCCESS_MESSAGES.values() for m in history))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM complaints").fetchone()["n"],0)

    def test_receipt_survives_process_restart(self):
        import subprocess
        import sys
        from psycopg.conninfo import make_conninfo

        url = self.prepare("create_reservation", request={"store_id":str(self.store), **self.selection()})
        self.assertEqual(self.confirm(url), "completed")
        env = {**os.environ, "DATABASE_URL":make_conninfo(self.dsn, options=f"-c search_path={self.schema},public")}
        code = """
import json, sys
from fastapi import HTTPException
from fastapi.testclient import TestClient
from eatlog_api import auth
from eatlog_api.main import app
url, token = json.load(sys.stdin)
with TestClient(app) as client:
    client.cookies.set(auth.COOKIE, token)
    reply = client.post(url, json={"decision":"confirm"})
    reply.raise_for_status()
    assert reply.json()["state"] == "completed"
"""
        import json
        subprocess.run([sys.executable, "-c", code], input=json.dumps([url,self.token]), text=True,
                       check=True, capture_output=True, env=env, timeout=30)
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"],1)

    def test_waitlist_and_cancelled_decision(self):
        with self.connect() as conn:
            conn.execute("""INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
                         VALUES (%s,%s,%s,now()-interval '1 day',now()+interval '1 day','test')""",(uuid4(),self.store,self.table))
        request={"store_id":str(self.store),"party_size":2}
        first=self.prepare("submit_waitlist",request=request)
        self.assertEqual(self.client.post(first,json={"decision":"cancel"}).json()["state"],"cancelled")
        self.assertEqual(self.confirm(first),"cancelled")
        url=self.prepare("submit_waitlist",request=request)
        self.assertEqual(self.confirm(url),"completed")
        with self.connect() as conn:
            rows=conn.execute("SELECT id,status FROM waitlist_entries").fetchall()
            self.assertEqual([r["status"] for r in rows],["waiting"])
        cancel=self.prepare("cancel_waitlist",entry_id=str(rows[0]["id"]))
        self.assertEqual(self.confirm(cancel),"completed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM waitlist_entries").fetchone()["status"],"cancelled")

    def test_inquiry_and_inbox(self):
        inquiry = self.prepare("submit_inquiry", store_id=str(self.store), subject="테스트 제목", body="확정한 내용")
        self.assertEqual(self.confirm(inquiry), "completed")
        self.assertEqual(self.confirm(inquiry), "completed")
        self.assertEqual(self.confirm(self.prepare("create_reservation", request={"store_id": str(self.store), **self.selection()})), "completed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT subject,body FROM complaints").fetchall(), [{"subject":"테스트 제목", "body":"확정한 내용"}])
            nid = conn.execute("SELECT id FROM notifications WHERE account_id=%s", (self.account,)).fetchone()["id"]
        prepare,apply=self.staff_owner()
        with self.connect() as conn:
            complaint=str(conn.execute("SELECT id FROM complaints").fetchone()["id"])
        for visibility in ("public","internal"):
            apply(prepare("add_store_message",complaint_id=complaint,visibility=visibility,body="검수 메시지 "+visibility))
        apply(prepare("resolve_complaint",complaint_id=complaint))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM complaints WHERE id=%s",(complaint,)).fetchone()["status"],"resolved")
        mark = self.prepare("read_notification", notification_id=str(nid))
        self.assertEqual(self.confirm(mark), "completed")
        with self.connect() as conn:
            self.assertIsNotNone(conn.execute("SELECT read_at FROM notifications WHERE id=%s",(nid,)).fetchone()["read_at"])

    def review_evidence(self):
        from PIL import Image
        from io import BytesIO
        visit, customer = uuid4(), uuid4()
        with self.connect() as conn:
            conn.execute("INSERT INTO store_customers(id,store_id,current_account_id,display_name,status) VALUES (%s,%s,%s,'시험','active')", (customer,self.store,self.account))
            conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',now(),'arrived')", (visit,self.store))
            conn.execute("INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at,account_id_at_confirmation) VALUES (%s,%s,%s,%s,'primary',now(),%s)", (uuid4(),self.store,visit,customer,self.account))
        image = BytesIO()
        Image.new("RGB",(10,10),"blue").save(image,format="PNG")
        assets = []
        for _ in range(2):
            result = self.client.post(f"/customer/me/visits/{visit}/review-images",content=image.getvalue(),headers={"Content-Type":"image/png"})
            self.assertEqual(result.status_code,201,result.text)
            assets.append(result.json()["asset_id"])
        return visit, customer, assets

    def form_offer(self, session, question, tool):
        import json
        import httpx
        from eatlog_api.domains.ai import agent
        client = httpx.Client
        calls = []
        def model(req):
            payload = json.loads(req.content)
            calls.append(payload)
            if len(calls)==1:
                self.assertIn(tool,[row["name"] for row in payload["tools"]])
                out = [{"type":"function_call","name":tool,"arguments":"{}","call_id":"form"}]
            else:
                out = [{"type":"message","content":[{"type":"output_text","text":"입력할 내용을 선택해 주세요."}]}]
            return httpx.Response(200,json={"status":"completed","output":out})
        with patch.dict(os.environ,OPENAI_API_KEY="offline",EATLOG_OPENAI_MODEL="gpt-6-luna"),patch.object(agent.httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(model))):
            res = self.client.post(f"/ai/sessions/{session}/messages",json={"request_key":str(uuid4()),"message":question})
        self.assertEqual(res.status_code,201,res.text)
        self.assertIn(tool,res.json()["tools_used"])
        return next(v for v in res.json()["read_views"] if v["kind"]==tool)

    def form_lifecycle(self, session, form, store=None):
        endpoint=f"/ai/sessions/{session}/messages"
        def prepare():
            with patch("eatlog_api.domains.ai.sessions.respond", side_effect=AssertionError("form called model")):
                response=self.client.post(endpoint,json={"request_key":str(uuid4()),"message":"내용 확인","form":form})
            self.assertEqual(response.status_code,201,response.text)
            return response.json()["confirmations"][0]
        state_before = self.business_snapshot()
        decision={"decision":"cancel","store_id":store}
        card=prepare()
        path=f"/ai/sessions/{session}/confirmations/"
        self.assertEqual(self.client.post(path+card["confirmation_id"],json=decision).json()["state"],"cancelled")
        card=prepare()
        self.assertEqual(self.business_snapshot(),state_before)
        if store:
            self.assertEqual(self.client.post(path+card["confirmation_id"],json={"decision":"confirm","store_id":str(uuid4())}).status_code,403)
            self.assertNotIn(form["contact_phone"],str(self.client.get(endpoint).json()))
        decision["decision"]="confirm"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.client.post(path+card["confirmation_id"],json=decision),range(2)))
        for result in results:
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["state"],"completed",result.text)
        history=self.client.get(endpoint).json()["messages"]
        self.assertEqual(sum(row["content"]==customer_decisions.SUCCESS_MESSAGES[form["action"]] for row in history),1)

    def test_first_review_from_form(self):
        visit, _, assets=self.review_evidence()
        offer=self.form_offer(self.session,"리뷰를 작성하고 싶어요","my_reviewable_visits")
        self.assertEqual([row["visit_id"] for row in offer["visits"]],[str(visit)])
        form={"action":"create_review","visit_id":str(visit),"rating":5,"body":"검수 리뷰","receipt_asset_id":assets[0],"photo_asset_ids":assets[1:]}
        for invalid in ({"visit_id":str(uuid4())},{"photo_asset_ids":[str(uuid4())]}):
            res=self.client.post(f"/ai/sessions/{self.session}/messages",json={"request_key":str(uuid4()),"message":"입력 확인","form":{**form,**invalid}})
            self.assertIn(res.status_code,(409,422),res.text)
        self.form_lifecycle(self.session,form)
        own=self.client.get("/customer/me/reviews").json()
        self.assertEqual([(r["body"],r["visit_id"],r["rating"]) for r in own],[("검수 리뷰",str(visit),5)])
        self.assertEqual({r["asset_id"] for r in own[0]["media"]},set(assets))
        from eatlog_api.domains.ai import harness
        self.assertEqual(harness.dispatch("my_reviewable_visits",{},self.account,"customer")["visits"],[])
        receipts=harness.dispatch("my_review_receipts",{},self.account,"customer")
        self.assertEqual([row["asset_id"] for row in receipts["receipts"]],[assets[0]])
        self.assertEqual(harness.dispatch("my_review_receipts",{},uuid4(),"customer")["receipts"],[])
        self.assertEqual(self.client.get(f"/review-images/{assets[0]}/full").status_code,200)

    def test_phone_booking_from_form(self):
        from eatlog_api.domains.ai import harness
        from fastapi import HTTPException
        for tool in ("store_publication_readiness","store_pos_hours","store_phone_booking_form"):
            with self.assertRaises(HTTPException):
                harness.dispatch(tool,{},self.account,"merchant",self.store)
        self.staff_owner()
        self.enterContext(patch.dict(os.environ,EATLOG_PERSON_KEY_SECRET="local-fixture-"*4))
        sid=self.client.post("/ai/sessions",json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]
        view=self.form_offer(sid,"전화 예약을 등록해 줘","store_phone_booking_form")
        self.assertEqual(view["store_id"],str(self.store))
        params={"store_id":str(self.store),"service_date":str(self.start.date()),"party_size":2}
        path=f"/ai/sessions/{sid}/phone-availability"
        slots=self.client.get(path,params=params)
        self.assertEqual(slots.status_code,200,slots.text)
        start=next(row["scheduled_start"] for row in slots.json()["slots"] if row["available_table_count"]>0)
        plan=self.client.get(path,params={**params,"scheduled_start":start}).json()
        self.assertIn(str(self.table),[r["table_id"] for r in plan["tables"] if r["is_available"]])
        form={"action":"create_phone_reservation","store_id":str(self.store),"contact_name":"시험","contact_phone":"010-0000-0100",
              "scheduled_start":start,"table_id":str(self.table),"party_size":2}
        self.form_lifecycle(sid,form,str(self.store))
        rows=self.client.get(f"/stores/{self.store}/reservations").json()
        self.assertEqual([(r["contact_name_snapshot"],r["contact_phone_snapshot"],r["table_id"],r["booked_by_account_id"]) for r in rows],
                         [("시험","010-0000-0100",str(self.table),None)])
        self.assertEqual(harness.dispatch("store_reservation_tables",{},self.account,"merchant",self.store)["tables"][0]["label"],"T1")
        self.assertEqual(harness.dispatch("store_floor_plan_versions",{},self.account,"merchant",self.store)["plans"][0]["version"],1)
        self.assertIsNone(harness.dispatch("store_policy_versions",{},self.account,"merchant",self.store)["pending_version"])
        for tool in ("store_publication_readiness","store_pos_hours"):
            self.assertEqual(harness.dispatch(tool,{},self.account,"merchant",self.store)["status"],"ok")
        journey=harness.dispatch("store_reservation_journey",{"record_id":rows[0]["reservation_id"]},self.account,"merchant",self.store)
        self.assertIn("phone_reservation_created",[e["event"] for e in journey["events"]])

    def test_owned_review_deletion(self):
        visit, customer, assets = self.review_evidence()
        result = self.client.post(f"/customer/me/visits/{visit}/review",json={"rating":4,"body":"시험","receipt_asset_id":assets[0],"photo_asset_ids":assets[1:],"request_key":str(uuid4())})
        self.assertEqual(result.status_code,201,result.text)
        review_id = result.json()["id"]
        prepare,apply=self.staff_owner()
        for action in ("create_reply","edit_reply","delete_reply"):
            args={} if action=="delete_reply" else {"body":"검수 답변 "+action}
            apply(prepare(action,review_id=review_id,**args))
        apply(prepare("create_note",customer_id=str(customer),body="첫 메모"))
        with self.connect() as conn:
            notes=conn.execute("SELECT id,body FROM customer_notes WHERE store_customer_id=%s",(customer,)).fetchall()
            self.assertEqual([n["body"] for n in notes],["첫 메모"])
        apply(prepare("update_note",customer_id=str(customer),note_id=str(notes[0]["id"]),body="변경한 메모"))

        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT body FROM customer_notes WHERE id=%s",(notes[0]["id"],)).fetchone()["body"],"변경한 메모")

        edit = self.prepare("edit_review",review_id=review_id,rating=3)
        self.assertEqual(self.confirm(edit),"completed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT rating,body FROM reviews WHERE id=%s",(review_id,)).fetchone(), {"rating":3,"body":"시험"})
            self.assertEqual({str(row["asset_id"]) for row in conn.execute("SELECT asset_id FROM review_media WHERE review_id=%s",(review_id,))}, set(assets))
        url = self.prepare("delete_review",review_id=review_id)
        self.assertEqual(self.confirm(url),"completed")
        self.assertEqual(self.confirm(url),"completed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM reviews WHERE id=%s",(review_id,)).fetchone()["status"],"deleted")

    def test_decision_scope_expiry_and_stale_conditions(self):
        request = {"store_id":str(self.store), **self.selection()}
        old = self.prepare("create_reservation",request=request)
        newer = self.prepare("create_reservation",request=request)
        self.assertEqual(self.confirm(old),"changed")
        self.assertEqual(self.client.post(newer,json={"decision":"confirm","party_size":9}).status_code,422)
        foreign = self.enterContext(TestClient(app,raise_server_exceptions=False))
        self.assertEqual(foreign.post(newer,json={"decision":"confirm"}).status_code,401)
        outsider, token = uuid4(), uuid4().hex
        with self.connect() as conn:
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','다른 시험 고객')",(outsider,))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",(auth.digest(token),outsider))
        foreign.cookies.set(auth.COOKIE,token)
        self.assertIn(foreign.post(newer,json={"decision":"confirm"}).status_code,(403,404))
        with self.connect() as conn:
            conn.execute("""UPDATE ai_turns SET response_json=jsonb_set(response_json,'{confirmations,0,expires_at}',to_jsonb((now()-interval '1 second')::text)) WHERE id=%s""",(newer.rsplit('/',1)[1],))
        self.assertEqual(self.confirm(newer),"expired")
        changed = self.prepare("create_reservation",request=request)
        with self.connect() as conn:
            conn.execute("INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason) VALUES (%s,%s,%s,%s,%s,'test')",(uuid4(),self.store,self.table,self.start,self.start+timedelta(hours=1)))
        self.assertEqual(self.confirm(changed),"changed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"],0)
