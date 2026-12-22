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

from merchant_planner import openai_areas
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
        if actions == ["admit_waitlist"]:
            from eatlog_api.domains import store_waitlist_calls as calls
            calls.call_waitlist_entry(self.store, entry, calls.CallRequest(table_id=self.table), {"id":self.account})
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
        self.merchant_case(["admit_waitlist"])

    @openai_areas("queue")
    def test_waitlist_card_name_call_approval(self):
        import json
        import httpx
        from eatlog_api.domains.ai import agent, sessions, read_views
        from eatlog_api.domains.ai.merchant.waitlist_reads import active_waitlist
        self.staff_owner()
        entry = uuid4()
        with self.connect() as conn:
            conn.execute("UPDATE accounts SET display_name='한가상' WHERE id=%s",(self.account,))
            conn.execute("UPDATE operating_policies SET waitlist_call_grace_minutes=10 WHERE store_id=%s",(self.store,))
            conn.execute("""INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                         queue_number,party_size,status,registered_at) SELECT %s,store_id,%s,id,current_date,2,2,'waiting',now()
                         FROM operating_policies WHERE store_id=%s""",(entry,self.account,self.store))
        session = self.client.get("/ai/sessions").json()[0]["id"]
        base=f"/ai/sessions/{session}"
        card=read_views.project("store_active_waitlist",active_waitlist(self.account,self.store))
        def assert_held(view):
            from fastapi import HTTPException
            with self.connect() as conn, self.assertRaises(HTTPException) as error:
                sessions._waitlist_call_reference(conn,self.account,self.store,"한가상 고객 호출해줘",[view],None)
            self.assertEqual(error.exception.detail["code"],"AI_CONTACT_CLARIFICATION_REQUIRED")
        assert_held({**card,"entries":card["entries"] * 2,"total_active":2})
        assert_held({**card,"more_results":True})
        def send(message):
            return self.client.post(base+"/messages",json={"message":message,"request_key":str(uuid4())})
        with patch.object(sessions,"respond",return_value={"answer":"대기 1팀","tools_used":[card["kind"]],"read_views":[card]}):
            self.assertEqual(send("대기중인 사람").status_code,201)
        original=self.business_snapshot()
        real_client=httpx.Client
        requests = []
        def roster(req):
            payload = json.loads(req.content)
            requests.append(payload)
            self.assertNotIn("한가상", str(payload))
            if len(requests) == 1:
                names = {tool["name"] for tool in payload["tools"]}
                self.assertIn("store_active_waitlist", names)
                self.assertNotIn("store_customers", names)
                item = dict(type="function_call", call_id="list", name="store_active_waitlist",
                            arguments=json.dumps({"status":"waiting", "offset":0}))
            else:
                item = dict(type="message", content=[dict(type="output_text",
                            text='{"answer":"대기 중인 팀입니다.","display_tools":[]}')])
            return httpx.Response(200, json=dict(status="completed", output=[item]))
        with patch.dict(os.environ,OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="test-model"), patch.object(
                agent.httpx,"Client",side_effect=lambda **kwargs:real_client(transport=httpx.MockTransport(roster))):
            response = send("대기 고객 목록")
        self.assertEqual(response.status_code, 201, response.text)
        visible = response.json()["read_views"]
        self.assertEqual([v["kind"] for v in visible], ["store_active_waitlist"])
        self.assertEqual(visible[0]["entries"][0]["entry_id"], str(entry))
        for status, label, size in (("called","호출",0), ("waiting","대기",1)):
            request = dict(message=label+" 목록 보기", request_key=str(uuid4()), queue_list=status)
            with patch.object(sessions, "respond", side_effect=AssertionError("Unexpected model call")):
                for _ in range(2):
                    listed = self.client.post(base+"/messages", json=request)
                    self.assertEqual(listed.status_code,201,listed.text)
                    view = listed.json()["read_views"][0]
                    self.assertEqual((view["queue_status"],len(view["entries"])),(status,size))
        # No manual queue calls in chat, even with a forged tool request.
        from eatlog_api.domains import store_waitlist_calls as calls
        from fastapi import HTTPException
        schema = write_preview.definition("merchant", include_records=True)["parameters"]
        self.assertNotIn("call_waitlist", schema["properties"]["request"]["discriminator"]["mapping"])
        with write_preview.preview_scope(session, self.account, "merchant", self.store), self.assertRaises(HTTPException) as denied:
            write_preview.prepare_preview(self.account, "merchant", self.store, {"request":dict(
                action="call_waitlist",entry_id=str(entry),table_id=str(self.table))})
        self.assertEqual(denied.exception.detail["code"], "AI_WAITLIST_CALL_DISABLED")
        self.assertEqual(original,self.business_snapshot())
        calls.call_waitlist_entry(self.store, entry, calls.CallRequest(table_id=self.table), {"id":self.account})
        assert_held(card)

        # Replay the live lookup followed by a policy lookup after automatic/manual call.
        before = self.business_snapshot()
        steps = []
        def already_called(req):
            payload = json.loads(req.content)
            steps.append(payload)
            if len(steps) == 1:
                item = dict(type="function_call", call_id="queue", name="store_active_waitlist",
                            arguments=json.dumps({"status":"all", "offset":0}))
            elif len(steps) == 2:
                self.assertEqual(json.loads(payload["input"][-1]["output"])["called_teams"], 1)
                item = dict(type="function_call", call_id="policy", name="store_recall_candidates", arguments="{}")
            else:
                self.assertEqual(json.loads(payload["input"][-1]["output"])["scope"], "policy_only")
                answer = "대기 중인 팀은 없고 1팀이 이미 호출 중입니다."
                if payload.get("text", {}).get("format", {}).get("type") == "json_schema":
                    answer = json.dumps({"answer":answer, "display_tools":[]})
                item = dict(type="message", content=[dict(type="output_text", text=answer)])
            return httpx.Response(200, json=dict(status="completed", output=[item]))
        with patch.dict(os.environ, OPENAI_API_KEY="fixture", EATLOG_OPENAI_MODEL="test-model"), patch.object(
                agent.httpx, "Client", side_effect=lambda **kwargs:real_client(transport=httpx.MockTransport(already_called))):
            response = send("웨이팅 고객 중 첫 순서인 팀 호출해줘")
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIn("이미 호출 중", response.json()["answer"])
        self.assertFalse(response.json().get("confirmations"))
        self.assertEqual(before, self.business_snapshot())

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
                "reviews","review_replies","complaints","complaint_messages","customer_notes","store_campaigns","issued_coupons",
                "store_review_reads","store_complaint_reads","store_staff_invitations","pos_arrivals","crm_ai_categories")
        if getattr(self,"track_records",False):
            tables+=("crm_ai_conversation_records",)
        with self.connect() as conn:
            return {table:conn.execute(sql.SQL("SELECT md5(COALESCE(string_agg(r::text, '|' ORDER BY r::text), '')) AS hash FROM {} r").format(
                sql.Identifier(table))).fetchone()["hash"] for table in tables}

    def staff_actions(self):
        session=self.client.post("/ai/sessions",json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]

        def prepare(action, *, context=None, **values):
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
                response=self.client.post(f"/ai/sessions/{session}/messages",json={
                    "message":"해당 고객 호출해줘" if context else "선택한 업무를 준비해 주세요",
                    "request_key":str(uuid4()), **({"screen_context":context} if context else {})})
            self.assertEqual(response.status_code,201,response.text)
            self.assertEqual(response.json()["answer"], "변경 내용을 확인해 주세요. 승인하시면 적용하겠습니다.")
            history = self.client.get(f"/ai/sessions/{session}/messages").json()["messages"]
            self.assertEqual(history[-1]["content"], response.json()["answer"])
            self.assertIsNotNone(history[-1]["display_at"])
            self.assertLessEqual(history[-2]["display_at"], history[-1]["display_at"])
            if action == "expire_waitlist_call":
                self.assertEqual(response.json()["confirmations"][0]["after"]["status"], "call_expired")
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

    @openai_areas("write", "menu")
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

    @openai_areas("write", "benefit")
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

    @openai_areas("staff")
    def test_owner_staff_roster_display_only(self):
        import httpx, json
        from eatlog_api.domains.ai import harness, sessions
        self.staff_owner()
        member = uuid4()
        with self.connect() as conn:
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','가상직원명')",(member,))
            conn.execute("""INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
                VALUES (%s,%s,%s,'hall','active','{"visits.read":true,"pos.manage":false}')""",(uuid4(), self.store,member))
        with self.assertRaises(HTTPException) as denied:
            harness.dispatch("store_staff_summary",{"show_roster":True},member,"merchant",self.store)
        self.assertEqual(denied.exception.status_code,403)
        session=self.client.post("/ai/sessions",json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]
        url=f"/ai/sessions/{session}/messages"
        sent=[]
        def respond(request):
            body=json.loads(request.content)
            sent.append(body)
            if len(sent)==1:
                self.assertIn("store_staff_summary",{tool["name"] for tool in body["tools"]})
                item=dict(type="function_call",name="store_staff_summary",call_id="staff",arguments='{"show_roster":true}')
            else:
                item=dict(type="message",content=[dict(type="output_text",text=json.dumps(dict(
                    answer="직원 명단을 확인하세요.",display_tools=[])))])
            return httpx.Response(200,json=dict(status="completed",output=[item]))
        client=httpx.Client
        with patch.dict(os.environ,OPENAI_API_KEY="offline-fixture"), patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(respond))):
            response=self.client.post(url,json={"message":"직원 명단 보여줘","request_key":str(uuid4())})
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(len(sent),2)
        self.assertNotIn("가상직원명",str(sent))
        self.assertNotIn(str(member),str(sent))
        card=response.json()["read_views"][0]
        self.assertIn({"display_name":"가상직원명","role_code":"hall","permissions":["visits.read"]},card["data"])
        self.assertNotIn(str(member),str(card))
        self.assertIn("가상직원명",self.client.get(url).text)
        with self.connect() as conn:
            self.assertNotIn("가상직원명",str(conn.execute("SELECT response_json FROM ai_turns").fetchall()))
            history=sessions.visible_history(conn,session,{"id":self.account},analysis_only=True)
            self.assertNotIn("가상직원명",str(history))
            conn.execute("UPDATE store_staff SET ended_at=now() WHERE account_id=%s",(member,))
        restored=self.client.get(url)
        self.assertEqual(restored.status_code,200)
        self.assertNotIn("가상직원명",restored.text)

    @openai_areas("staff", "write")
    def test_invitation_read_preview_and_revoke(self):
        from eatlog_api.domains.ai import harness
        from fastapi import HTTPException
        prepare, apply = self.staff_owner()
        ref = str(uuid4())
        with self.connect() as conn:
            conn.execute("""INSERT INTO store_staff_invitations
                (id,store_id,created_by_account_id,token_hash,role_code,expires_at)
                VALUES (%s,%s,%s,%s,'manager',now()+interval '1 hour')""",
                (ref,self.store,self.account,"a"*64))
        for user,store in [(uuid4(),self.store),(self.account,uuid4())]:
            with self.assertRaises(HTTPException):
                harness.dispatch("store_staff_summary",{},user,"merchant",store)
        result=harness.dispatch("store_staff_summary",{},self.account,"merchant",self.store)
        self.assertEqual(result["pending"][0]["id"],ref)
        self.assertNotIn("token",str(result))
        self.assertNotIn(str(self.account),str(result))
        stale = prepare("revoke_staff_invitation", invitation_id=ref)
        with self.connect() as conn:
            conn.execute("UPDATE store_staff_invitations SET expires_at=expires_at+interval '10 minutes' WHERE id=%s",(ref,))
        apply(stale, state="changed")
        apply(prepare("revoke_staff_invitation", invitation_id=ref))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM store_staff_invitations").fetchone()["status"], "revoked")

    @openai_areas("decision", "benefit")
    def test_recommended_coupon_to_explicit_approval(self):
        import json
        import httpx
        from eatlog_api.domains.ai import agent, business_decision
        self.staff_owner()
        session=self.client.post("/ai/sessions",json=dict(mode="merchant",store_id=str(self.store),request_key=str(uuid4()))).json()["id"]
        def ask(message,**extra):
            r=self.client.post(f"/ai/sessions/{session}/messages",json=dict(message=message,request_key=str(uuid4()),**extra))
            self.assertEqual(r.status_code,201,r.text)
            return r.json()
        calls=[]
        def model(req):
            body=json.loads(req.content)
            if not calls:
                self.assertIn(business_decision.TOOL,[t["name"] for t in body["tools"]])
                baseline=dict(action="현행",scope="baseline",benefit_hypothesis="비용 유지",cost_or_risk="이탈",measure="방문",stop_condition="방문 감소")
                opt=dict(baseline,action="재방문 정액 쿠폰",scope="pilot",coupon_amount=2000,coupon_minimum=30000)
                plan=dict(goal="고객 유지",proposal="단계 시험",alternatives=[baseline,opt])
                item=dict(type="function_call",name=business_decision.TOOL,call_id="option",arguments=json.dumps(plan))
            else:
                item=dict(type="message",content=[dict(type="output_text",text=json.dumps(dict(
                    answer="재방문 정액 쿠폰을 시험하세요.",option=2,next_step="pilot",display_tools=[])))])
            calls.append(item)
            return httpx.Response(200,json=dict(status="completed",output=[item]))
        real=httpx.Client
        with patch.dict(os.environ,{"OPENAI_API_KEY":"offline-fixture"}),patch.object(agent.httpx,"Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(model))):
            result=ask("재방문 촉진 대안의 비용과 위험을 따져줘")
            self.assertFalse(result["confirmations"])
            card = result["read_views"][0]
            self.assertEqual(card["selected_index"],2)
            self.assertEqual(business_decision.owner_options(card)[0][1]["action"],"재방문 정액 쿠폰")
            with self.campaign_choices("new",client_type=real):
                draft=ask("1안으로 쿠폰 만들어줘")
            self.assertEqual(draft["read_views"][0]["fields"],dict(discount_amount=2000,minimum_payment_amount=30000))
            self.assertFalse(draft["confirmations"])
            start=datetime.now(UTC).date()+timedelta(days=3)
            form=dict(action="create_campaign",title="제안 검증",start_date=str(start),end_date=str(start+timedelta(days=4)),
                      coupon=dict(name="재방문",**draft["read_views"][0]["fields"]))
            preview=ask("조건 확인",form=form)["confirmations"][0]
            self.assertEqual(preview["after"]["discount_amount"],2000)
            self.assertEqual(len(calls),2)
        with self.connect() as conn:
            self.assertFalse(conn.execute("SELECT id FROM store_campaigns WHERE title='제안 검증'").fetchone())
        url=f"/ai/sessions/{session}/confirmations/"+preview["confirmation_id"]
        self.assertEqual(self.client.post(url,json=dict(decision="confirm",store_id=str(self.store))).status_code,200)
        with self.connect() as conn:
            row=conn.execute("SELECT id,app_visible,discount_amount FROM store_campaigns WHERE title='제안 검증'").fetchone()
            self.assertEqual(row["discount_amount"],2000)
            self.assertFalse(row["app_visible"])
            self.assertFalse(conn.execute("SELECT id FROM issued_coupons WHERE campaign_id=%s",(row["id"],)).fetchone())

    def campaign_choices(self,*operations,client_type=None):
        import httpx,json
        from eatlog_api.domains.ai import workflow
        choices=iter(operations)
        client_type = client_type or httpx.Client
        original=client_type.post
        def choose(client,url,**kw):
            if not str(url).startswith("https://api.openai.com/"):
                return original(client,url,**kw)
            body=kw["json"]
            self.assertIn(workflow.FORM,{t["name"] for t in body["tools"]})
            self.assertIn(body.get("tool_choice"),(None,"auto"))
            choice=next(choices)
            args=choice if isinstance(choice,dict) else dict(operation=choice,coupon=True,analyze=False)
            out=dict(type="function_call",call_id="draft",name=workflow.FORM,arguments=json.dumps(args))
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[out]})
        return patch.object(client_type,"post",choose)

    @openai_areas("benefit")
    def test_prepare_previous_coupon_from_saved_answer(self):
        self.staff_owner()
        session=self.client.post("/ai/sessions",json=dict(mode="merchant",store_id=str(self.store),request_key=str(uuid4()))).json()["id"]
        path=f"/ai/sessions/{session}/messages"
        with patch("eatlog_api.domains.ai.sessions.respond",return_value={
                "answer":"2만원 이상 결제 시 3천원 할인 쿠폰을 추천합니다.","tools_used":[]}):
            first=self.client.post(path,json=dict(message="적합한 쿠폰을 추천해줘",request_key=str(uuid4())))
            self.assertEqual(first.status_code,201,first.text)
        with self.campaign_choices(dict(operation="new",coupon=True,analyze=False,terms_quote=None,
                recommendation_ref="추천한 쿠폰",option_quote=None,discount_quote="3천원",minimum_quote="2만원")):
            second=self.client.post(path,json=dict(message="추천한 쿠폰을 발급할 수 있게 준비해줘",request_key=str(uuid4())))
        self.assertEqual(second.status_code,201,second.text)
        self.assertFalse(second.json()["confirmations"])
        draft=second.json()["read_views"][0]["fields"]
        self.assertEqual((draft["discount_amount"],draft["minimum_payment_amount"]),(3000,20000))

    @openai_areas("benefit", "sales")
    def test_campaign_terms_form_and_months(self):
        self.staff_owner()
        session=self.client.post("/ai/sessions",json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]
        def ask(message,**kw):
            response=self.client.post(f"/ai/sessions/{session}/messages",json={"message":message,"request_key":str(uuid4()),**kw})
            self.assertEqual(response.status_code,201,response.text)
            return response.json()
        with self.campaign_choices("new"):
            first=ask("다음 주 월요일부터 일주일 동안 3만원 이상 결제하면 5천원 할인하는 쿠폰을 만들고 싶어.")
        card=first["read_views"][0]
        self.assertEqual(card["kind"],"campaign_input")
        self.assertEqual(card["fields"]["discount_amount"],5000)
        self.assertFalse(first["confirmations"])
        with self.campaign_choices("edit"):
            revised=ask("할인 금액을 3천원으로 바꿔줘")["read_views"][0]["fields"]
        self.assertEqual((revised["discount_amount"],revised["minimum_payment_amount"]),(3000,30000))
        with self.campaign_choices("edit"):
            limited=ask("발급 수량을 100개로 해줘")
        self.assertIn("수량",limited["answer"])
        approved=ask("내용 확인",form=dict(action="create_campaign",title="기간 한정",start_date=revised["start_date"],
            end_date=revised["end_date"],coupon=dict(name="방문 혜택",discount_amount=3000,minimum_payment_amount=30000)))
        pending=approved["confirmations"][0]
        self.assertEqual(pending["after"]["discount_amount"],3000)
        url=f"/ai/sessions/{session}/confirmations/"+pending["confirmation_id"]
        with self.connect() as conn:
            self.assertFalse(conn.execute("SELECT id FROM store_campaigns WHERE title='기간 한정'").fetchone())
        for _ in range(2):
            r=self.client.post(url,json={"decision":"confirm","store_id":str(self.store)})
            self.assertEqual(r.status_code,200,r.text)
        with self.connect() as conn:
            rows=conn.execute("SELECT id,app_visible,discount_amount,minimum_payment_amount FROM store_campaigns WHERE title='기간 한정'").fetchall()
            self.assertEqual(len(rows),1)
            self.assertFalse(rows[0]["app_visible"])
            self.assertEqual(rows[0]["discount_amount"],3000)
            self.assertFalse(conn.execute("SELECT id FROM issued_coupons WHERE campaign_id=%s",(rows[0]["id"],)).fetchone())
        with self.campaign_choices("new"):
            ask("쿠폰 하나 만들어줘")
        with self.campaign_choices("dismiss"):
            self.assertFalse(ask("쿠폰 생성 취소할게")["read_views"])
        import httpx, json
        from unittest.mock import patch
        original=httpx.Client.post
        def compare(client,url,**kw):
            if not str(url).startswith("https://api.openai.com/"):
                return original(client,url,**kw)
            body=kw["json"]
            if body["input"][-1].get("type")=="function_call_output":
                self.assertIn("지난달 전체",body["input"][-1]["output"])
                out=dict(type="message",content=[dict(type="output_text",text="지난달 전체와 이번 달을 비교했습니다.")])
            else:
                self.assertIn("compare_sales_months",{t["name"] for t in body["tools"]})
                self.assertIn(body.get("tool_choice"),(None,"auto"))
                out=dict(type="function_call",name="compare_sales_months",call_id="months",
                         arguments=json.dumps({"orders":True,"visits":True}))
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[out]})
        with patch.object(httpx.Client,"post",compare):
            comparison=ask("지난달과 이번 달 매출을 비교하고 시간대별 주문량과 방문객 수도 분석해줘.")
        self.assertIn("지난달 전체",comparison["answer"])
        self.assertEqual(set(comparison["tools_used"]),{"store_operations_report","store_pos_segments","store_recorded_payments"})
        self.assertFalse(any(v.get("previous") for v in comparison["read_views"]))

    @openai_areas("report", "benefit", "write")
    def test_agent_folder_and_campaign(self):
        from eatlog_api.domains.ai import harness
        prepare,apply=self.staff_owner()
        def index():
            return harness.dispatch("store_conversation_index",{},self.account,"merchant",self.store)
        apply(prepare("create_folder",name="시험 분류"))
        folder=next(f for f in index()["folders"] if f["name"]=="시험 분류")
        ref=str(folder["category_id"])
        apply(prepare("rename_folder",category_id=ref,name="수정 분류"))
        self.track_records=True
        record=str(index()["records"][0]["record_id"])
        apply(prepare("rename_record",record_id=record,title="변경된 제목"))
        apply(prepare("put_category",record_id=record,category_id=ref))
        self.assertTrue(any(str(r["category_id"])==ref and r["title"]=="변경된 제목" for r in index()["records"]))
        apply(prepare("remove_category",record_id=record))
        apply(prepare("delete_folder",category_id=ref))
        self.assertFalse(any(str(f["category_id"])==ref for f in index()["folders"]))
        apply(prepare("create_campaign",title="검증용 기획",starts_at="2099-01-01T00:00:00+09:00",ends_at="2099-01-02T00:00:00+09:00"))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM store_campaigns WHERE title='검증용 기획'").fetchone()["n"],1)

    @openai_areas("pos", "write")
    def test_agent_pos_arrivals(self):
        from eatlog_api.domains.ai import harness
        prepare,apply=self.staff_owner()
        def read(name):
            return harness.dispatch(name,{},self.account,"merchant",self.store)
        self.assertTrue(read("store_pos_tables")["tables"])
        apply(prepare("register_pos_arrival",party_size=2))
        arrival=next(r for r in read("store_pos_arrivals")["arrivals"] if r["kind"]=="walk_in")
        ref=str(arrival["arrival_id"])
        apply(prepare("call_pos_arrival",arrival_id=ref,table_id=str(self.table)))
        apply(prepare("admit_pos_arrival",arrival_id=ref))
        with self.connect() as conn:
            self.assertIsNotNone(conn.execute("SELECT visit_id FROM pos_arrivals WHERE id=%s",(ref,)).fetchone()["visit_id"])

    @openai_areas("pos", "write")
    def test_agent_expire_pos(self):
        prepare,apply=self.staff_owner()
        apply(prepare("register_pos_arrival",party_size=2))
        with self.connect() as conn:
            ref=str(conn.execute("SELECT id FROM pos_arrivals WHERE store_id=%s",(self.store,)).fetchone()["id"])
        apply(prepare("call_pos_arrival",arrival_id=ref,table_id=str(self.table)))
        with self.connect() as conn:
            conn.execute("""UPDATE pos_arrivals SET registered_at=now()-interval '40 minutes',
                called_at=now()-interval '30 minutes',call_expires_at=now()-interval '10 minutes' WHERE id=%s""",(ref,))
        apply(prepare("expire_pos_arrival",arrival_id=ref))
        with self.connect() as conn:
            self.assertIsNotNone(conn.execute("SELECT cancelled_at FROM pos_arrivals WHERE id=%s",(ref,)).fetchone()["cancelled_at"])

    @openai_areas("pos", "write")
    def test_change_unpaid_line(self):
        from eatlog_api.domains.ai import harness
        prepare,apply=self.staff_owner()
        apply(prepare("seat_walk_in",table_id=str(self.table),party_size=2))
        apply(prepare("create_menu_item",changes={"name":"시험 상품","current_price":"7000"}))
        with self.connect() as conn:
            visit=str(conn.execute("SELECT id FROM visits").fetchone()["id"])
            menu=str(conn.execute("SELECT id FROM menu_items").fetchone()["id"])
        apply(prepare("create_order",visit_id=visit,items=[dict(menu_item_id=menu,quantity=1)]))
        with self.connect() as conn:
            order=str(conn.execute("SELECT id FROM sales_orders").fetchone()["id"])
        data=harness.dispatch("store_order_detail",dict(record_id=order),self.account,"merchant",self.store)["order"]
        params=dict(visit_id=visit,order_id=order,order_item_id=data["items"][0]["id"],expected_revision=data["revision"])
        stale=prepare("change_unpaid_line",quantity=3,**params)
        apply(prepare("change_unpaid_line",quantity=2,**params))
        apply(stale,"changed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT net_amount FROM sales_orders").fetchone()["net_amount"],14000)

    @openai_areas("pos", "write")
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
        from eatlog_api.domains.ai import harness
        for dimension in ("hour", "weekday"):
            report = harness.dispatch("store_pos_segments", {"dimension":dimension,"menu_name":"검수 한상"},
                                      self.account, "merchant", self.store)
            self.assertEqual(report["segments"][0]["orders"],1)
            self.assertEqual(float(report["segments"][0]["item_amount"]),10000)
        arrivals=harness.dispatch("store_pos_arrivals",{},self.account,"merchant",self.store)
        self.assertEqual(arrivals["arrivals"][0]["party_size"],2)
        self.assertNotIn("display_name",str(arrivals))
        self.assertEqual(harness.dispatch("store_anonymous_visits",{},self.account,"merchant",self.store)["party_total"],2)
        self.assertEqual(harness.dispatch("store_phone_groups",{},self.account,"merchant",self.store)["status"],"no_results")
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

    @openai_areas("queue", "write")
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
            self.assertEqual(row, {"status":"call_expired","is_active":False})
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking",(entry,)).fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT status FROM reservations").fetchone()["status"],"grace_expired")

    @openai_areas("settings", "write")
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
        apply(prepare("replace_weekly_hours",edits=[{"days":["월"],"operation":"open","starts_at":"10:00","ends_at":"21:00"}]))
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

    @openai_areas("settings", "write")
    def test_weekly_edits_preserve_closures_and_weekends(self):
        prepare, apply = self.staff_owner()
        with self.connect() as conn:
            conn.execute("UPDATE operating_hours SET ends_at='22:00' WHERE store_id=%s",(self.store,))
            conn.execute("""INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                         VALUES (%s,%s,6,'break','12:00','13:00',false),(%s,%s,0,'break','16:00','16:30',false)""",
                         (uuid4(),self.store,uuid4(),self.store))
        def change(*edits):
            apply(prepare("replace_weekly_hours", edits=list(edits)))
            session = self.client.get("/ai/sessions").json()[0]["id"]
            receipt = self.client.get(f"/ai/sessions/{session}/messages").json()["messages"][-1]
            return receipt["content"], receipt["read_views"][0]["weekly_hours"]

        text, rows = change(dict(days=["일"],operation="close"))
        self.assertIn("일요일 정기휴무", text)
        self.assertFalse(any(r["weekday"]==6 for r in rows))
        text, rows = change(dict(days="영업일",operation="open",starts_at="09:00"))
        self.assertEqual([(r["weekday"],r["starts_at"],r["ends_at"]) for r in rows if r["kind"]=="open"],
                         [(d,"09:00:00","22:00:00") for d in range(6)])
        self.assertEqual([r["starts_at"] for r in rows if r["kind"]=="break"],["16:00:00"])
        text, rows = change(dict(days="평일",operation="break",starts_at="15:00",ends_at="17:00"),
                            dict(days=["토"],operation="open",ends_at="20:00"))
        self.assertEqual([r["weekday"] for r in rows if r["kind"]=="break"],list(range(5)))
        self.assertIn("토요일 09:00~20:00",text)
        self.assertNotIn("일요일",text)
        self.assertEqual(text.count("브레이크 15:00~17:00"),5)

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

    def test_called_reservation_keeps_hold_and_allows_owner_cancellation(self):
        from eatlog_api.domains.ai import harness
        url=self.prepare("create_reservation", request={"store_id":str(self.store), **self.selection()})
        self.assertEqual(self.confirm(url),"completed")
        with self.connect() as conn:
            row=conn.execute("UPDATE reservations SET status='called' WHERE booked_by_account_id=%s RETURNING id",
                             (self.account,)).fetchone()
        rid=str(row["id"])
        own=harness.dispatch("my_reservations", {"status":"called"},self.account,"customer")
        self.assertEqual(own["reservations"][0]["reservation_id"],rid)
        self.assertEqual(harness.dispatch("my_reservations",{"status":"called"},uuid4(),"customer")["reservations"],[])
        cancel=self.prepare("cancel_reservation",reservation_id=rid)
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s",(rid,)).fetchone()["status"],"called")
        self.assertEqual(self.confirm(cancel),"completed")
        self.assertEqual(self.confirm(cancel),"completed")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM reservations WHERE id=%s",(rid,)).fetchone()["status"],"cancelled")
            self.assertFalse(conn.execute("SELECT 1 FROM seat_allocations WHERE reservation_id=%s AND is_blocking",(rid,)).fetchone())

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

    def test_selected_reservation_call(self):
        prepare,apply=self.staff_owner()
        reservation=uuid4()
        with self.connect() as conn:
            conn.execute("""INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status)
                         SELECT %s,store_id,id,2,now()-interval '1 minute',now()+interval '29 minutes','confirmed'
                         FROM operating_policies WHERE store_id=%s""",(reservation,self.store))
            conn.execute("""INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
                         SELECT %s,store_id,%s,id,%s,now()-interval '1 minute',now()+interval '29 minutes','reserved'
                         FROM floor_plan_versions WHERE store_id=%s""",(uuid4(),self.table,reservation,self.store))
        url=prepare("call_reservation",reservation_id=str(reservation),context=dict(page="dashboard",
            selected_booking_kind="reservation",selected_booking_ref=str(reservation),selected_store_id=str(self.store)))
        apply(url)
        with self.connect() as conn:
            self.assertEqual(conn.execute("""SELECT count(*) AS n FROM reservation_events WHERE reservation_id=%s
                AND event_type='reservation_pos_called'""",(reservation,)).fetchone()["n"],1)
            self.assertEqual(conn.execute("""SELECT resource_id FROM seat_allocations WHERE reservation_id=%s
                AND status='called_hold'""",(reservation,)).fetchone()["resource_id"],self.table)

    def test_waitlist_signup_party_reply(self):
        import json
        import httpx
        from eatlog_api.domains.ai import agent
        with self.connect() as conn:
            conn.execute("""INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
                         VALUES (%s,%s,%s,now()-interval '1 day',now()+interval '1 day','test')""",(uuid4(),self.store,self.table))
        real_client=httpx.Client
        def ask(message, steps, **extra):
            def model(req):
                body=json.loads(req.content)
                name=steps.pop(0)
                if name:
                    self.assertIn(name,[t["name"] for t in body["tools"]])
                    if name==write_preview.TOOL_NAME:
                        self.assertEqual(body["tool_choice"]["name"],name)
                    item=dict(type="function_call",call_id=str(uuid4()),name=name,
                              arguments=json.dumps(dict(store_id=str(self.store),party_size=1) if name=="public_waitlist_policy" else dict()))
                else:
                    answer="몇 분인가요?"
                    if "text" in body:
                        answer=json.dumps(dict(answer=answer,display_tools=["public_waitlist_policy"]))
                    item=dict(type="message",content=[dict(type="output_text",text=answer)])
                return httpx.Response(200,json=dict(status="completed",output=[item]))
            with patch.dict(os.environ,OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="test-model"), patch.object(
                    agent.httpx,"Client",side_effect=lambda **kwargs:real_client(transport=httpx.MockTransport(model))):
                resp=self.client.post(f"/ai/sessions/{self.session}/messages",json=dict(message=message,request_key=str(uuid4()),**extra))
            self.assertEqual(resp.status_code,201,resp.text)
            self.assertFalse(steps)
            return resp.json()
        original=self.business_snapshot()
        first=ask("연동 시험 식당 웨이팅해줘",["public_waitlist_policy",None],
                  screen_context=dict(page="store_detail",selected_store_id=str(self.store)))
        self.assertFalse(first["confirmations"])
        second=ask("3명",["public_waitlist_policy",write_preview.TOOL_NAME])
        self.assertEqual(self.business_snapshot(),original)
        card=second["confirmations"][0]
        self.assertEqual(card["action"],"submit_waitlist")
        self.assertEqual(card["after"]["party_size"],3)
        url=f"/ai/sessions/{self.session}/confirmations/"+card["confirmation_id"]
        self.assertEqual(self.confirm(url),"completed")
        self.assertEqual(self.confirm(url),"completed")
        with self.connect() as conn:
            self.assertEqual([r["party_size"] for r in conn.execute("SELECT party_size FROM waitlist_entries")],[3])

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

    @openai_areas("feedback", "write")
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
        apply(prepare("mark_complaint_read",record_id=complaint))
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

    @openai_areas("booking", "write")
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

    @openai_areas("feedback", "write")
    def test_owned_review_deletion(self):
        visit, customer, assets = self.review_evidence()
        result = self.client.post(f"/customer/me/visits/{visit}/review",json={"rating":4,"body":"시험","receipt_asset_id":assets[0],"photo_asset_ids":assets[1:],"request_key":str(uuid4())})
        self.assertEqual(result.status_code,201,result.text)
        review_id = result.json()["id"]
        prepare,apply=self.staff_owner()
        apply(prepare("mark_review_read",record_id=review_id))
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
