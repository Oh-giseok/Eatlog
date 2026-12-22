"""AI conversation ownership, expiry, deletion, and retry boundaries in *_test DB."""

import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient

from merchant_planner import openai_areas
from eatlog_api import auth
from eatlog_api.domains.ai import agent
from eatlog_api.main import app


class AISessionDBTests(unittest.TestCase):
    def setUp(self):
        self.title_api = self.enterContext(patch("eatlog_api.domains.ai.conversation_reports.manus_report.draft",
                                                side_effect=httpx.ConnectError("offline")))
        self.dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
        if not self.dsn or not psycopg.conninfo.conninfo_to_dict(self.dsn).get("dbname", "").endswith("_test"):
            self.skipTest("Dedicated *_test database required")
        self.owner, self.other, self.store = uuid4(), uuid4(), uuid4()
        self.tokens = {self.owner: uuid4().hex, self.other: uuid4().hex}
        with psycopg.connect(self.dsn) as conn:
            for account_id in self.tokens:
                conn.execute(
                    """INSERT INTO accounts(id,status,preferred_mode,display_name)
                       VALUES (%s,'active','customer','AI test')""", (account_id,),
                )
                conn.execute(
                    "INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                    (auth.digest(self.tokens[account_id]), account_id,
                     datetime.now(UTC) + timedelta(hours=1)),
                )
            conn.execute(
                """INSERT INTO stores(id,name,address,timezone,status)
                   VALUES (%s,'AI test store','Test','Asia/Seoul','active')""", (self.store,),
            )
            conn.execute(
                """INSERT INTO store_staff(id,store_id,account_id,role_code,status)
                   VALUES (%s,%s,%s,'owner','active')""", (uuid4(), self.store, self.owner),
            )

    def client(self, account_id):
        client = TestClient(app)
        client.cookies.set(auth.COOKIE, self.tokens[account_id])
        return client

    def test_followup_uses_session_snapshot_without_persisting_model_context(self):
        from eatlog_api.domains.ai import sessions, harness
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        path = f"/ai/sessions/{sid}/messages"
        view = {"kind":"store_visit_summary","start":"2026-12-11T05:00:00+00:00",
                "end":"2026-12-18T05:00:00+00:00","visit_count":8,
                "paid_totals_by_currency":[{"currency":"KRW","paid_amount":"880000","refund_amount":"0","net_amount":"880000"}]}
        with patch.object(sessions,"respond",return_value={"answer":"기간 집계입니다.",
                    "tools_used":["store_sales_summary"],"read_views":[view]}) as model:
            self.assertEqual(owner.post(path,json={"message":"매출분석","request_key":str(uuid4())}).status_code,201)
            model.return_value = {"answer":"이전 기간 집계입니다.","tools_used":[]}
            self.assertEqual(owner.post(path,json={"message":"뭐라고?","request_key":str(uuid4())}).status_code,201)
            history = model.call_args.kwargs["trusted_history"]
            offset, facts = harness.recent_evidence(history)
            self.assertEqual(offset,1)
            self.assertEqual(facts["reads"],["store_sales_summary"])
            self.assertEqual(facts["recorded_at"],history[-1]["created_at"])
            self.assertIn(["순결제액","880000","KRW"],facts["metrics"][0]["values"])
            self.assertEqual(history[-1]["content"],"기간 집계입니다.")

    def test_clarification_state_only_survives_until_next_turn(self):
        from eatlog_api.domains.ai import sessions
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant", "store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        path = f"/ai/sessions/{sid}/messages"
        with patch.object(sessions, "respond", return_value={"answer":"어떤 업무인가요?",
                          "_slots":{"jev_clarify":True}, "tools_used":[]}) as model:
            for message, pending in (("그거",False), ("예약이요",True), ("고마워",False)):
                result = owner.post(path, json={"message":message, "request_key":str(uuid4())})
                self.assertEqual(result.status_code, 201, result.text)
                history = model.call_args.kwargs["trusted_history"]
                self.assertEqual(bool(history and history[-1].get("_slots", {}).get("jev_clarify")), pending)
                model.return_value = {"answer":"확인했습니다.", "tools_used":[]}

    def test_unique_crm_name_binds_without_sending_name(self):
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        ref = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO store_customers(id,store_id,status,display_name,current_account_id) "
                         "VALUES (%s,%s,'active','한가상',%s)", (ref,self.store,self.owner))
        with patch("eatlog_api.domains.ai.sessions.respond",return_value={"answer":"확인했습니다.","tools_used":[]}) as model:
            for suffix,query in [("", "한가상 고객 정보 알려줘"),("/stream","한가상 고객의 방문 이력을 분석해줘")]:
                response = owner.post(f"/ai/sessions/{sid}/messages"+suffix,json={"message":query,"request_key":str(uuid4())})
                self.assertEqual(response.status_code,200 if suffix else 201,response.text)
                self.assertNotIn("AI_CONTACT_CLARIFICATION_REQUIRED",response.text)
                self.assertEqual(model.call_args.args[0],query.replace("한가상","선택한"))
                self.assertEqual(str(model.call_args.args[5].selected_customer_ref),str(ref))
            self.assertEqual(model.call_count,2)
        with psycopg.connect(self.dsn) as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM ai_messages WHERE session_id=%s AND content LIKE %s",
                                          (sid,"%한가상%")).fetchone())

    def test_contact_hold_precedes_model_and_persistence(self):
        self._check_contact_hold(("한가상 고객에게 쿠폰 발급", "한가상 고객 상세"))

    def test_reservation_reference_is_local_and_not_a_crm_selection(self):
        from eatlog_api.domains.ai import sessions
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        path = f"/ai/sessions/{sid}/messages"
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO store_customers(id,store_id,status,display_name) "
                         "VALUES (%s,%s,'active','한가상')", (uuid4(),self.store))
        row = {"customer_label":"한가상","reservation_id":str(uuid4()),"party_size":1,
               "status":"confirmed","scheduled_start":"2026-12-18T05:50:00+00:00"}
        card = {"kind":"store_today_reservation_people","scope":"all","timezone":"Asia/Seoul",
                "date":"2026-12-18","total":1,"reservations":[row]}
        with patch.object(sessions,"respond",return_value={"answer":"예약 목록에서 확인하세요.",
                    "tools_used":[card["kind"]],"read_views":[card]}) as model:
            self.assertEqual(owner.post(path,json={"message":"예약한 사람 누구야","request_key":str(uuid4())}).status_code,201)
            for query in ("미가상 고객 예약", "한가상 고객에게 쿠폰 발급"):
                self.assertEqual(owner.post(path,json={"message":query,"request_key":str(uuid4())}).status_code,422)
            model.return_value = {"answer":"오후 2시 50분 예약입니다.","tools_used":[]}
            result = owner.post(path,json={"message":"한가상 고객 예약","request_key":str(uuid4())})
            self.assertEqual(result.status_code,201,result.text)
            self.assertEqual(model.call_count,2)
            self.assertNotIn("한가상",model.call_args.args[0])
            ref = model.call_args.kwargs["trusted_history"][-1]["reservation_reference"]
            self.assertEqual(ref["local_time"],"오후 2시 50분")
            self.assertNotIn("한가상",str(ref))
        with psycopg.connect(self.dsn) as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM ai_messages WHERE session_id=%s AND content LIKE %s",
                                          (sid,"%한가상%")).fetchone())
            question = "한가상 고객 예약"
            for invalid in ({**card,"total":2},{**card,"total":2,"reservations":[row,row]}):
                self.assertEqual(sessions._reservation_reference(conn,self.owner,self.store,question,[invalid]),(question,None))

    def test_contact_hold_without_local_recognizer(self):
        self._check_contact_hold(("한가상 고객에게 쿠폰 발급", "한가상 고객 상세"))
        from eatlog_api.domains.ai import privacy
        privacy.check_merchant_input("재고나 고객 수")

    def _check_contact_hold(self, messages):
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        base = f"/ai/sessions/{sid}"
        with psycopg.connect(self.dsn) as conn:
            # Two registered namesakes and one unlinked visitor. Only the two
            # registered customers may appear in the merchant selector.
            for account in (self.owner, self.other, None):
                conn.execute("INSERT INTO store_customers(id,store_id,status,display_name,current_account_id) "
                             "VALUES (%s,%s,'active','한가상',%s)", (uuid4(),self.store,account))
        with patch("eatlog_api.domains.ai.sessions.respond") as model:
            for path in ("/messages", "/messages/stream"):
                for message in messages:
                    response = owner.post(base+path,json={"message":message,"request_key":str(uuid4())})
                    self.assertIn("AI_CONTACT_CLARIFICATION_REQUIRED",response.text)
                    self.assertNotIn(message,response.text)
                    self.assertEqual(response.status_code, 200 if path.endswith("stream") else 422)
            args = {"kind":"store_customer_name_candidates", "offset":0, "name":"한가상"}
            page = owner.post(base+"/read-page",json=args)
            self.assertEqual(page.status_code,200)
            self.assertEqual(len(page.json()["candidates"]),2)
            self.assertEqual(page.headers["cache-control"], "no-store")
            self.assertEqual(self.client(self.other).post(base+"/read-page",json=args).status_code,404)
            self.assertEqual(owner.post(base+"/read-page",json=dict(args,name="미가상")).json()["total"],0)
            model.assert_not_called()
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_turns WHERE session_id=%s",(sid,)).fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_messages WHERE session_id=%s",(sid,)).fetchone()[0],0)

    def test_cumulative_chat_save_updates_formats_preserves_old_link(self):
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="fixture", EATLOG_OPENAI_MODEL="gpt-6-luna"))
        self.enterContext(patch.dict(os.environ, MANUS_API_KEY="fixture"))
        def title_response(instructions, schema, material):
            self.assertIn("report_title",schema["properties"])
            body = json.dumps(material, ensure_ascii=False)
            title = "결제 실적과 환불 현황"
            if "메뉴 구성을" in body:
                self.assertIn("방문 기록과 운영 시간",body)
                title = "결제 실적과 매출 30% 성장 전략 보고서"
            return json.dumps(dict(report_title=title, summary="결제 실적을 검토했습니다.",
                analysis_sections=[dict(category="AI 분석",heading="실적",body="매장 기록입니다.",messages=[2])]))
        self.title_api.side_effect = title_response
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        listing = f"/stores/{self.store}/crm/ai-conversations/records/{sid}/artifacts"

        def ask(message, **result):
            if "report_command" in result:
                result["report_request"] = {"target":"current_analysis","selection":"explicit",
                                            "formats":[result.pop("report_command")]}
                result["tools_used"] = ["save_conversation_report"]
            with patch("eatlog_api.domains.ai.sessions.respond", return_value={
                    "tools_used":[], "answer":"방문 기록과 운영 시간을 비교해 보세요.", **result}):
                response = owner.post(f"/ai/sessions/{sid}/messages",json={
                    "message":message,"request_key":str(uuid4())})
                self.assertEqual(response.status_code,201,response.text)
                return response.json().get("report_card")

        ask("매출 분석", tools_used=["store_recorded_payments"], read_views=[{
            "kind":"store_recorded_payments","period":{"start_date":"2026-11-17","end_date":"2026-12-16"},
            "current":[{"currency":"KRW","paid_amount":"2110000","refund_amount":"160000","net_amount":"1950000"}],
            "previous":[],"previous_start":"2026-10-18","previous_end":"2026-11-17"}])
        old = ask("PDF 저장",report_command="pdf")
        ask("Word",report_command="docx")
        url = listing+"/"+old["report_id"]+"/pdf"
        original = owner.get(url).content
        self.assertTrue(original.startswith(b"%PDF"))
        ask("매출을 30% 증가시키려면?", answer="메뉴 구성을 바꿔 추가 주문을 시험하세요.")
        new = ask("PDF 저장",report_command="pdf")
        self.assertNotEqual(new["report_id"], old["report_id"])
        self.assertEqual(set(new["formats"]), {"pdf","docx"})
        self.assertEqual(owner.get(url).content, original)
        self.assertEqual(ask("PDF 저장",report_command="pdf")["report_id"],new["report_id"])
        self.assertEqual(self.title_api.call_count, 2)
        files = owner.get(listing).json()
        self.assertEqual(len(files), 2)
        self.assertEqual({row["format"] for row in files}, {"pdf","docx"})
        self.assertEqual({row["report_id"] for row in files}, {new["report_id"]})
        archived = owner.get(listing,params={"report_id":old["report_id"]}).json()
        self.assertEqual(len(archived)+len(files),4)
        self.assertNotEqual(archived[0]["report_title"],files[0]["report_title"])
        search = f"/stores/{self.store}/crm/ai-conversations/artifacts"
        self.assertEqual(owner.get(search,params={"q":archived[0]["filename"]}).json(),[])
        for row in files:
            self.assertEqual(row["report_title"], "결제 실적과 매출 30% 성장 전략 보고서 (2차)")
            self.assertIn("매출 30% 성장 전략 보고서",row["filename"])
            self.assertIn(row["report_title"],row["filename"])
        from io import BytesIO
        from pypdf import PdfReader
        pdf = PdfReader(BytesIO(owner.get(listing+"/"+new["report_id"]+"/pdf").content))
        text = " ".join(p.extract_text() for p in pdf.pages)
        self.assertIn("585,000원",text)
        self.assertIn("메뉴 구성을",text)
        self.assertIn("01",text)
        self.assertIn("02",text)
        with psycopg.connect(self.dsn) as conn:
            def saved(card):
                return conn.execute("SELECT report_payload FROM crm_ai_saved_reports WHERE id=%s",
                                    (card["report_id"],)).fetchone()[0]
            first=saved(old)
            self.assertEqual(saved(new)["chapters"][0]["content"],first)
            ask("매출을 30% 증가시키려면?",answer="단체 주문 사전 접수를 시험하세요.")
            latest=ask("PDF 저장",report_command="pdf")
            parts=saved(latest)["chapters"]
            self.assertEqual(len(parts),2)
            self.assertEqual(parts[0]["content"],first)
            self.assertNotIn("메뉴 구성을",json.dumps(saved(latest),ensure_ascii=False))
            self.assertIn("단체 주문",json.dumps(parts[1],ensure_ascii=False))

    @openai_areas("decision","report")
    def test_chat_report_formats_share_snapshot_and_open_without_regeneration(self):
        from eatlog_api.domains.ai import conversation_reports as reports
        from test_ai_conversation_reports import sample
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]
        path = f"/ai/sessions/{sid}/messages"
        listing = f"/stores/{self.store}/crm/ai-conversations/records/{sid}/artifacts"

        def ask(message):
            response = owner.post(path,json={"message":message,"request_key":str(uuid4())})
            self.assertEqual(response.status_code,201,response.text)
            return response.json()

        with patch("eatlog_api.domains.ai.sessions.respond",return_value={"answer":"방문 비교 결과","tools_used":[]}):
            ask("방문 비교 분석")
        with patch("eatlog_api.domains.ai.sessions.respond",side_effect=AssertionError("format choice called model")):
            self.assertEqual(ask("분석 보고서를 파일로 만들어 줘.")["report_card"]["kind"], "choose")
        choice_id = owner.get(path).json()["messages"][-1]["id"]
        from eatlog_api.domains.ai import report_commands
        self.assertEqual(report_commands.search_options("지난번 저장한 겨울 행사 보고서를 찾아 줘.")["query"],"겨울 행사")
        self.assertFalse(report_commands.search_options("아까 저장한 보고서를 보여 줘.")["query"])
        self.assertEqual(report_commands.follow_up("워드로요", {"kind":"choose"}),"docx")
        self.assertIsNone(report_commands.follow_up("워드로요", {}))
        def provider(url, **kwargs):
            tool = kwargs["json"]["tool_choice"]["name"]
            self.assertEqual(tool, "save_conversation_report")
            fmt = report_commands.intent(kwargs["json"]["input"][-1]["content"].split("\n")[0])
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[
                {"type":"function_call","name":tool,"call_id":"save","arguments":json.dumps({"format":fmt})}]})
        original_post = httpx.Client.post
        def mock_post(client,url,**kwargs):
            return provider(url,**kwargs) if str(url).startswith("https://api.openai.com") else original_post(client,url,**kwargs)
        with patch.object(reports,"compose",return_value=sample()[1]) as compose, patch.object(httpx.Client,"post",autospec=True,side_effect=mock_post):
            selection = {"message":"PDF로 저장해 줘.","request_key":str(uuid4()),"report_choice_message_id":choice_id}
            with patch("eatlog_api.domains.ai.sessions.respond",side_effect=AssertionError("selection called chat model")):
                with psycopg.connect(self.dsn) as clock:
                    clock.execute("UPDATE ai_messages SET created_at=now()-interval '6 minutes' WHERE id=%s",(choice_id,))
                self.assertEqual(owner.post(path,json=selection).status_code,409)
                with psycopg.connect(self.dsn) as clock:
                    clock.execute("UPDATE ai_messages SET created_at=now() WHERE id=%s",(choice_id,))
                self.assertEqual(owner.post(path,json=selection).status_code,201)
                self.assertEqual(owner.post(path,json=selection).status_code,201)
                self.assertEqual(owner.post(path,json={**selection,"request_key":str(uuid4())}).status_code,409)
            from eatlog_api.domains.ai import report_files
            render = report_files.render
            def fail_last(report, fmt):
                if fmt == "json":
                    raise ValueError("second render failed")
                return render(report, fmt)
            with patch.object(report_files,"render",side_effect=fail_last):
                failed = owner.post(path,json={"message":"워드와 JSON으로 저장해 줘","request_key":str(uuid4())})
                self.assertGreaterEqual(failed.status_code,500)
                self.assertEqual([f["format"] for f in owner.get(listing).json()],["pdf"])
            # The language model supplies the relative plan. The database determines
            # the referenced version and remaining formats even after a partial save.
            intent_calls = []
            def semantic_post(client, url, **kwargs):
                if not str(url).startswith("https://api.openai.com"):
                    return original_post(client,url,**kwargs)
                payload = kwargs["json"]
                intent_calls.append(payload["input"][-1]["content"])
                self.assertIn("save_conversation_report",[t["name"] for t in payload["tools"]])
                self.assertIn('"pdf"',payload["instructions"])
                return httpx.Response(200, request=httpx.Request("POST",url), json={"status":"completed",
                    "output":[{"type":"function_call","name":"save_conversation_report","call_id":"followup",
                    "arguments":json.dumps({"selection":"missing","target":"previous_report","formats":[]})}]})
            with patch.object(httpx.Client,"post",new=semantic_post):
                first = ask("그거 종이로 뽑을 건 챙겼으니까 빠진 몫도 마저 묶어 둘래")
                self.assertEqual(first["report_card"]["formats"],["docx","json"])
                again = ask("그 묶음에 여태 안 담긴 종류가 있으면 마저 챙겨 놔")
                self.assertEqual(again["report_card"]["kind"],"list")
                self.assertIn("모두 저장",again["answer"])
                self.assertEqual(len(intent_calls),2)
            for message in ("지금까지 분석한 내용을 PDF로 저장해 줘.","이 내용을 Word 파일로 만들어 줘.","JSON으로 저장해 줘.","PDF로 저장해 줘."):
                self.assertEqual(ask(message)["report_card"]["kind"],"saved")
            with patch("eatlog_api.domains.ai.sessions.respond",side_effect=AssertionError("explicit formats called model")):
                direct = ask("pdf랑 워드로 저장해 줘")
                self.assertEqual(direct["report_card"]["formats"], ["pdf","docx"])
                self.assertIn("재사용", direct["answer"])
            self.assertEqual(compose.call_count,1)
        files = owner.get(listing).json()
        self.assertEqual({f["format"] for f in files},{"pdf","docx","json"})
        self.assertEqual(len({f["report_id"] for f in files}),1)
        with patch("eatlog_api.domains.ai.sessions.respond", side_effect=AssertionError("download called model")):
            self.assertEqual(ask("아까 저장한 보고서를 다시 다운로드하고 싶어.")["report_card"]["kind"],"list")
            search = f"/stores/{self.store}/crm/ai-conversations/artifacts"
            self.assertEqual(len(owner.get(search, params={"current":sid}).json()),3)
            self.assertEqual([row["format"] for row in owner.get(search,params={"fmt":"pdf","day":"오늘"}).json()],["pdf"])
            menu = owner.post(f"/ai/sessions/{sid}/report/pdf",params={"store_id":str(self.store),"metadata":True}).json()
            self.assertTrue(menu["reused"])
            self.assertEqual(menu["record_id"],sid)
            self.assertEqual(menu["report_id"],files[0]["report_id"])
            saved = files[0]
            url = f"{listing}/{saved['report_id']}/{saved['format']}"
            self.assertEqual(owner.get(url).content,owner.get(url).content)
            self.assertEqual(self.client(self.other).get(url).status_code,404)
        self.assertTrue(owner.get(path).json()["messages"][-1]["report_card"])
        with patch("eatlog_api.domains.ai.sessions.respond",return_value={"answer":"두 번째 분석","tools_used":[]}):
            ask("새로운 방문 비교 분석")
        with patch.object(reports,"compose",return_value=sample()[1]):
            response = owner.post(f"/ai/sessions/{sid}/report/json",params={"store_id":str(self.store)})
            self.assertEqual(response.status_code,200)
        latest = owner.get(listing).json()
        self.assertEqual(len(latest),3)
        self.assertEqual({f["format"] for f in latest},{"pdf","docx","json"})
        self.assertEqual(len({f["report_id"] for f in latest}),1)
        self.assertNotEqual(latest[0]["report_id"],files[0]["report_id"])
        self.assertEqual(len({f["report_title"] for f in latest}),1)
        self.assertIn("방문",latest[0]["report_title"])
        self.assertEqual(owner.get(listing,params={"report_id":files[0]["report_id"]}).json(),files)
        with patch("eatlog_api.domains.ai.sessions.respond",return_value={
                "answer":"저장 의도","tools_used":["save_conversation_report"],"report_request":{
                "selection":"all","target":"previous_report","formats":[]}}):
            old_version = ask("새로 본 내용은 빼고 전에 묶어 놓은 거, 세 종류 한 벌로 부탁할게")
            self.assertEqual(old_version["report_card"]["report_id"], files[0]["report_id"])
            self.assertEqual(owner.get(listing).json(),latest)
        with patch("eatlog_api.domains.ai.sessions.respond",return_value={"answer":"후속 분석입니다.","tools_used":[]}):
            ask("방문 추이도 분석해줘")
        history_before_failure = owner.get(path).json()["messages"]
        with patch("eatlog_api.domains.ai.sessions.respond",return_value={
                "answer":"저장 요청","tools_used":["save_conversation_report"],"report_command":"pdf"}), patch(
                "eatlog_api.domains.ai.report_files.render",side_effect=ValueError("failed render")):
            failed = owner.post(path,json={"message":"PDF로 저장해 줘.","request_key":str(uuid4())})
        self.assertGreaterEqual(failed.status_code,500)
        self.assertEqual(owner.get(listing).json(),latest)
        self.assertEqual(owner.get(path).json()["messages"],history_before_failure)
        from fastapi import HTTPException
        with patch("eatlog_api.domains.ai.sessions.respond",side_effect=HTTPException(503,detail={"code":"AI_UNAVAILABLE"})):
            ambiguous = owner.post(path,json={"message":"그러면 그쪽 것도 부탁할게","request_key":str(uuid4())})
            self.assertEqual(ambiguous.status_code,503)
        self.assertEqual(owner.get(path).json()["messages"],history_before_failure)
        self.assertEqual(owner.get(listing).json(),latest)

    def test_history_header_uses_persisted_manual_title(self):
        owner = self.client(self.owner)
        session = owner.post("/ai/sessions", json={"mode":"merchant", "store_id":str(self.store),
                                                  "request_key":str(uuid4())}).json()["id"]
        history = f"/ai/sessions/{session}/messages"
        with patch("eatlog_api.domains.ai.sessions.respond", return_value={"answer":"응답","tools_used":[]}):
            for message in ("첫 질문", "후속 질문"):
                self.assertEqual(owner.post(history, json={"message":message, "request_key":str(uuid4())}).status_code, 201)
                self.assertIsNone(owner.get(history).json()["session"]["custom_title"])
        title = "매장 운영 회의"
        renamed = owner.patch(f"/stores/{self.store}/crm/ai-conversations/records/{session}/title",json={"title":title})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(self.client(self.owner).get(history).json()["session"]["custom_title"], title)
        self.assertEqual(self.client(self.other).get(history).status_code, 404)

    def test_report_full_history_scope_cache_and_revocation(self):
        from eatlog_api.domains.ai import conversation_reports as reports
        from test_ai_conversation_reports import sample
        owner, other = self.client(self.owner), self.client(self.other)
        session = owner.post("/ai/sessions", json={"mode":"merchant", "store_id":str(self.store),
                                                  "request_key":str(uuid4())}).json()["id"]
        result = {"answer":"방문 분석", "tools_used":["store_today_operations"], "ui_actions":[],
                  "confirmations":[], "read_views":[], "reservation_execution_available":False}
        with patch("eatlog_api.domains.ai.sessions.respond",return_value=result):
            for i in range(6):
                response = owner.post(f"/ai/sessions/{session}/messages",
                                      json={"message":f"방문 분석 {i}", "request_key":str(uuid4())})
                self.assertEqual(response.status_code,201,response.text)
        url = f"/ai/sessions/{session}/report/"
        def export(client,fmt="json",store=None):
            return client.post(url+fmt,params={"store_id":str(store or self.store)})
        with patch.object(reports,"compose",return_value=sample()[1]) as model:
            self.assertEqual(export(other).status_code,404)
            self.assertEqual(export(owner,store=uuid4()).status_code,404)
            self.assertFalse(model.called)
            for fmt in ("json","pdf","docx"):
                res = export(owner,fmt)
                self.assertEqual(res.status_code,200,res.text[:120] if res.status_code!=200 else "")
                self.assertIn("attachment",res.headers["Content-Disposition"])
            self.assertEqual(model.call_count,1)
            self.assertEqual(len(model.call_args.args[0]["conversation"]),12)
            self.assertEqual(len(owner.get(f"/ai/sessions/{session}/messages").json()["messages"]),12)
            with psycopg.connect(self.dsn) as conn:
                conn.execute("UPDATE store_staff SET ended_at=now() WHERE account_id=%s AND store_id=%s",
                             (self.owner,self.store))
            self.assertEqual(export(owner).status_code,403)
            self.assertEqual(model.call_count,1)

    def test_resave_repairs_question_copy_across_formats_without_new_edition(self):
        from eatlog_api.domains.ai import sessions
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="fixture", EATLOG_OPENAI_MODEL="gpt-6-luna"))
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),
                         "request_key":str(uuid4())}).json()["id"]
        base = f"/ai/sessions/{sid}"
        listing = f"/stores/{self.store}/crm/ai-conversations/records/{sid}/artifacts"
        def ask(message, answer, **extra):
            with patch.object(sessions,"respond",return_value={"answer":answer,"tools_used":[],**extra}):
                result = owner.post(base+"/messages",json={"message":message,"request_key":str(uuid4())})
                self.assertEqual(result.status_code,201,result.text)
                return result.json()
        def save():
            return ask("PDF로 만들어", "저장 요청을 확인했습니다.", tools_used=["save_conversation_report"],
                       report_request={"target":"current_analysis","selection":"explicit",
                                       "formats":["pdf","docx","json"]})["report_card"]
        view = {"kind":"store_visit_comparison","previous":{"date":"2026-12-01","guest_count":3},
                "current":{"date":"2026-12-08","guest_count":7}}
        ask("매출 현황","주문당 결제액을 늘리려면 메뉴 구성을 비교하세요.")
        first = save()
        ask("최근 운영 보고서 요약","방문 기록을 비교했습니다. 운영 시간 조정을 검토하세요.",
            read_views=[view], tools_used=["store_visit_comparison"])
        ask("뭐라고", "방문 인원을 비교했습니다. 같은 요일의 방문 기록을 다시 비교하세요.")
        second = save()
        self.assertNotEqual(first["report_id"], second["report_id"])
        self.assertNotIn("뭐라고",second["filename"])
        rid = second["report_id"]
        with psycopg.connect(self.dsn) as conn:
            legacy = "뭐라고 — 분석 보고서 (2차)"
            conn.execute("""UPDATE crm_ai_saved_reports SET generation_revision='previous',report_title=%s,
                         report_payload=jsonb_set(report_payload,'{report_title}',to_jsonb(%s::text)) WHERE id=%s""",
                         (legacy,legacy,rid))
            conn.execute("UPDATE crm_ai_saved_report_files SET filename='legacy.'||format WHERE report_id=%s",(rid,))
        title = "매출 개선과 방문 추이 분석 보고서"
        self.title_api.side_effect = None
        self.enterContext(patch.dict(os.environ, MANUS_API_KEY="fixture"))
        self.title_api.return_value = json.dumps({"report_title":title})
        self.title_api.reset_mock()
        self.assertEqual(save()["report_id"],rid)
        self.assertEqual(save()["report_id"],rid)
        self.title_api.assert_called_once()
        self.assertNotIn("뭐라고", json.dumps(self.title_api.call_args.args[2],ensure_ascii=False))
        files = owner.get(listing).json()
        self.assertEqual({r["format"] for r in files},{"pdf","docx","json"})
        for row in files:
            self.assertEqual(row["report_title"],title+" (2차)")
            self.assertIn(row["report_title"],row["filename"])
        self.assertEqual(owner.get(f"{listing}/{rid}/json").json()["report_title"], title+" (2차)")

    def test_report_revision_refreshes_existing_formats_atomically_without_model(self):
        import hashlib
        from eatlog_api.domains.ai import conversation_reports as reports, report_files, sessions
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"mode":"merchant","store_id":str(self.store),"request_key":str(uuid4())}).json()["id"]
        base = f"/ai/sessions/{sid}"
        def save(fmt):
            return owner.post(base+"/report/"+fmt,params={"store_id":str(self.store),"metadata":True,"use_saved_evidence":True})
        view = {"kind":"store_visit_comparison","previous":{"date":"2026-12-01","guest_count":3},
                "current":{"date":"2026-12-08","guest_count":7}}
        def analysis():
            with patch.object(sessions,"respond",return_value={"answer":"방문을 비교했습니다.","read_views":[view],"tools_used":["store_visit_comparison"]}):
                self.assertEqual(owner.post(base+"/messages",json={"message":"방문 비교","request_key":str(uuid4())}).status_code,201)
        analysis()
        rid = save("pdf").json()["report_id"]
        self.assertEqual(save("json").json()["report_id"],rid)
        listing = f"/stores/{self.store}/crm/ai-conversations/records/{sid}/artifacts"
        def state():
            with auth.connection() as conn:
                row=conn.execute("SELECT * FROM crm_ai_saved_reports WHERE id=%s",(rid,)).fetchone()
                files=conn.execute("SELECT * FROM crm_ai_saved_report_files WHERE report_id=%s ORDER BY format",(rid,)).fetchall()
                return row,files
        row,files = state()
        with auth.connection() as conn:
            msgs=sessions.visible_history(conn, sid, {"id":self.owner},analysis_only=True)["messages"]
            previous=reports.evidence(msgs,legacy_v2=True)
            inner=hashlib.sha256(json.dumps(["previous",row["report_payload"]["store_name"],previous],ensure_ascii=False,sort_keys=True).encode()).digest()
            digest=hashlib.sha256(inner+json.dumps([row["required_permissions"],row["required_actions"]]).encode()).digest()
            conn.execute("UPDATE crm_ai_saved_reports SET snapshot_digest=%s,generation_revision='previous' WHERE id=%s",(digest,rid))
        before,originals=state()
        with patch.object(reports,"compose",side_effect=AssertionError("model called")), patch.object(reports,"get_report",side_effect=AssertionError("regenerated report")):
            for file in originals:
                self.assertEqual(owner.get(f"{listing}/{rid}/{file['format']}").content,bytes(file["content"]))
            self.assertEqual(state(),(before,originals))
            render=report_files.render
            def fail_second(payload,fmt):
                if fmt=="pdf":
                    raise ValueError("second format failed")
                return render(payload,fmt)
            with patch.object(report_files,"render",side_effect=fail_second):
                self.assertEqual(save("pdf").status_code,503)
            self.assertEqual(state(),(before,originals))
            with patch.object(sessions,"respond",side_effect=AssertionError("model called")):
                result=owner.post(base+"/messages",json={"message":"PDF로 저장해 줘.","request_key":str(uuid4())})
                self.assertEqual(result.status_code,201,result.text)
                self.assertTrue(result.json()["report_card"]["refreshed"])
            self.assertTrue(save("json").json()["reused"])
            self.assertEqual(len(owner.get(listing).json()),2)
        after,files=state()
        self.assertEqual(after["generation_revision"],reports.REPORT_REVISION)
        self.assertEqual(after["report_title"],before["report_title"])
        self.assertEqual(after["report_payload"]["metrics"],before["report_payload"]["metrics"])
        self.assertEqual(json.loads(bytes(files[0]["content"])),after["report_payload"])
        self.assertEqual([(f["format"],f["filename"],f["created_at"]) for f in files],
                         [(f["format"],f["filename"],f["created_at"]) for f in originals])
        from concurrent.futures import ThreadPoolExecutor
        with patch.object(reports,"REPORT_REVISION","next-template"), patch.object(reports,"get_report",side_effect=AssertionError("model called")):
            with ThreadPoolExecutor(2) as pool:
                replies=list(pool.map(lambda fmt: save(fmt).json(),("pdf","json")))
            self.assertEqual([r["report_id"] for r in replies],[rid,rid])
            self.assertEqual(sorted(r["refreshed"] for r in replies),[False,True])
            self.assertEqual(len(owner.get(listing).json()),2)
        after,files=state()
        obsolete = save("pdf")
        self.assertEqual(obsolete.status_code,409)
        self.assertEqual(state(),(after,files))
        analysis()
        self.assertNotEqual(save("pdf").json()["report_id"],rid)
        self.assertEqual(state(),(after,files))

    def test_saved_artifacts_are_atomic_versioned_and_survive_source_removal(self):
        from concurrent.futures import ThreadPoolExecutor
        from eatlog_api.domains.ai import conversation_reports as reports, report_files
        from test_ai_conversation_reports import sample

        owner = self.client(self.owner)
        for removal in ("manual", "expiry"):
            with self.subTest(removal=removal):
                sid = owner.post("/ai/sessions", json={"mode": "merchant", "store_id": str(self.store),
                                                       "request_key": str(uuid4())}).json()["id"]
                source = f"/ai/sessions/{sid}"
                listing = f"/stores/{self.store}/crm/ai-conversations/records/{sid}/artifacts"
                def add_turn(confirmations=()):
                    with patch("eatlog_api.domains.ai.sessions.respond", return_value={
                        "answer": "방문 분석", "tools_used": ["store_today_operations"], "confirmations": list(confirmations)}):
                        response = owner.post(source + "/messages", json={"message": "방문 분석", "request_key": str(uuid4())})
                        self.assertEqual(response.status_code, 201, response.text)
                def save(fmt):
                    return self.client(self.owner).post(source + "/report/" + fmt, params={"store_id": str(self.store)})

                self.assertEqual(owner.get(listing).json(), [])
                add_turn()
                with patch.object(reports, "compose", return_value=sample()[1]):
                    with patch.object(report_files, "render", side_effect=ValueError("test render failure")):
                        self.assertEqual(save("pdf").status_code, 503)
                    with psycopg.connect(self.dsn) as conn:
                        self.assertEqual(conn.execute("SELECT count(*) FROM crm_ai_saved_reports WHERE conversation_record_id=%s", (sid,)).fetchone()[0], 0)
                    with ThreadPoolExecutor(2) as pool:
                        first, retry = pool.map(save, ("pdf", "pdf"))
                    self.assertEqual(first.status_code, 200)
                    self.assertEqual(first.content, retry.content)
                    with patch.object(reports, "get_report", side_effect=AssertionError("regenerated saved report")):
                        originals = {"pdf": first.content}
                        for fmt in ("json", "docx"):
                            response = save(fmt)
                            self.assertEqual(response.status_code, 200)
                            originals[fmt] = response.content
                    files = owner.get(listing).json()
                    self.assertEqual(len(files), 3)
                    report_ids = {row["report_id"] for row in files}
                    self.assertEqual(len(report_ids), 1)
                    report_id = report_ids.pop()
                    self.assertTrue(all("content" not in row for row in files))
                    add_turn([{"action": "publish_policy", "execution_available": False}])
                    self.assertEqual(save("pdf").status_code, 200)
                    latest = owner.get(listing).json()
                    self.assertEqual(len(latest),3)
                    self.assertEqual({f["format"] for f in latest},{"pdf","docx","json"})
                    self.assertEqual(len({f["report_id"] for f in latest}),1)
                    self.assertNotEqual(latest[0]["report_id"],report_id)
                if removal == "manual":
                    self.assertEqual(owner.delete(source).status_code, 204)
                else:
                    with psycopg.connect(self.dsn) as conn:
                        conn.execute("""UPDATE ai_sessions SET created_at=now()-interval '31 days',
                            expires_at=now()-interval '1 day' WHERE id=%s""", (sid,))
                    owner.get("/ai/sessions")
                with psycopg.connect(self.dsn) as conn:
                    for table, column in (("ai_sessions", "id"), ("ai_messages", "session_id")):
                        self.assertEqual(conn.execute(f"SELECT count(*) FROM {table} WHERE {column}=%s", (sid,)).fetchone()[0], 0)
                with patch.object(reports, "get_report", side_effect=AssertionError("read generated report")):
                    self.assertEqual(owner.get(listing).json(),latest)
                    for fmt, content in originals.items():
                        path = f"{listing}/{report_id}/{fmt}"
                        self.assertEqual(owner.get(path).content, content)
                        preview = owner.get(path, params={"preview": True})
                        if fmt == "docx":
                            self.assertEqual(preview.json(), json.loads(originals["json"]))
                        else:
                            self.assertEqual(preview.content, content)
                        self.assertEqual(self.client(self.other).get(path).status_code, 404)
                        self.assertEqual(owner.get(path.replace(str(self.store), str(uuid4()))).status_code, 404)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("""UPDATE store_staff SET role_code='staff', permissions='{"reports.read":true}'
                        WHERE store_id=%s AND account_id=%s""", (self.store, self.owner))
                for suffix in ("", f"/{report_id}/pdf", f"/{report_id}/json?preview=true"):
                    self.assertEqual(owner.get(listing + suffix).status_code, 403)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("""UPDATE store_staff SET permissions=
                        '{"reports.read":true,"reservations.manage":true,"visits.read":true,"stores.settings.read":true}'
                        WHERE store_id=%s AND account_id=%s""", (self.store, self.owner))
                    restricted = conn.execute("""SELECT id FROM crm_ai_saved_reports WHERE conversation_record_id=%s
                        AND required_actions=ARRAY['publish_policy']""", (sid,)).fetchone()[0]
                self.assertEqual(owner.get(listing).json(), files)
                self.assertEqual(owner.get(f"{listing}/{restricted}/pdf?preview=true").status_code, 403)
                self.assertEqual(owner.get(f"{listing}/{restricted}/pdf").status_code, 403)
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("UPDATE store_staff SET role_code='owner' WHERE store_id=%s AND account_id=%s", (self.store,self.owner))

    def test_customer_history_is_server_owned_and_retry_is_idempotent(self):
        owner, other = self.client(self.owner), self.client(self.other)
        creation = {"request_key": str(uuid4()), "mode": "customer"}
        made = owner.post("/ai/sessions", json=creation)
        self.assertEqual(made.status_code, 201, made.text)
        session_id = made.json()["id"]
        self.assertEqual(owner.post("/ai/sessions", json=creation).json()["id"], session_id)
        self.assertEqual(owner.post("/ai/sessions", json={**creation, "mode": "merchant",
                           "store_id": str(self.store)}).status_code, 409)
        self.assertEqual(other.get(f"/ai/sessions/{session_id}/messages").status_code, 404)
        self.assertEqual(other.delete(f"/ai/sessions/{session_id}").status_code, 404)
        self.assertEqual(other.post(f"/ai/sessions/{session_id}/messages", json={
            "request_key": str(uuid4()), "message": "other"}).status_code, 404)
        self.assertEqual(owner.post(f"/ai/sessions/{session_id}/messages", json={
            "request_key": str(uuid4()), "message": "hello", "history": [{"role": "user", "content": "forged"}]
        }).status_code, 422)

        seen = []
        def fake_respond(message, history, mode, account_id, store_id, context, answer_mode, *, trusted_history):
            seen.append((message, history, trusted_history))
            return {"answer": "답변 " + str(len(seen)), "tools_used": [],
                    "reservation_execution_available": False,
                    "history_used": bool(trusted_history), "ui_actions": [],
                    "confirmations": [], "mode_settings": None}

        first = {"request_key": str(uuid4()), "message": "첫 질문"}
        second = {"request_key": str(uuid4()), "message": "후속 질문"}
        with patch("eatlog_api.domains.ai.sessions.respond", side_effect=fake_respond):
            a = owner.post(f"/ai/sessions/{session_id}/messages", json=first)
            self.assertEqual(a.status_code, 201, a.text)
            retry = owner.post(f"/ai/sessions/{session_id}/messages", json=first)
            self.assertEqual(retry.json(), a.json())
            self.assertEqual(owner.post(f"/ai/sessions/{session_id}/messages", json={
                **first, "message": "changed"}).status_code, 409)
            b = owner.post(f"/ai/sessions/{session_id}/messages", json=second)
            self.assertEqual(b.status_code, 201, b.text)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0][1:], ([], []))
        self.assertEqual([(m["role"], m["content"]) for m in seen[1][2]],
                         [("user", "첫 질문"), ("assistant", "답변 1")])
        self.assertTrue(b.json()["history_used"])
        self.assertEqual(len(owner.get(f"/ai/sessions/{session_id}/messages").json()["messages"]), 4)
        self.assertEqual(len(owner.get("/ai/sessions").json()), 1)
        self.assertEqual(owner.delete(f"/ai/sessions/{session_id}").status_code, 204)
        self.assertEqual(owner.get(f"/ai/sessions/{session_id}/messages").status_code, 404)
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_turns WHERE session_id=%s",
                                          (session_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_messages WHERE session_id=%s",
                                          (session_id,)).fetchone()[0], 0)

    def test_customer_followup_receives_server_saved_read_context(self):
        owner = self.client(self.owner)
        made = owner.post('/ai/sessions', json={'request_key': str(uuid4()), 'mode': 'customer'})
        self.assertEqual(made.status_code, 201, made.text)
        session_id = made.json()['id']
        seen = []
        def fake_respond(message, history, mode, account_id, store_id, context, answer_mode, *, trusted_history):
            seen.append(trusted_history)
            return {'answer': '확인했습니다.', 'tools_used': [], 'reservation_execution_available': False,
                    'read_views': [{'kind': 'reservation_available_times', 'status': 'no_results',
                                    'store_id': str(self.store), 'service_date': '2026-12-10',
                                    'party_size': 2, 'slots': []}] if len(seen) == 1 else []}
        with patch('eatlog_api.domains.ai.sessions.respond', side_effect=fake_respond):
            for message in ('내일 2명 예약 가능?', '그 시간 안 되면 다른 시간'):
                response = owner.post(f'/ai/sessions/{session_id}/messages', json={
                    'request_key': str(uuid4()), 'message': message, 'answer_mode': 'auto'})
                self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(seen[1][-1]['read_views'][0]['party_size'], 2)
        self.assertEqual(seen[1][-1]['read_views'][0]['status'], 'no_results')
        self.assertEqual(owner.delete(f'/ai/sessions/{session_id}').status_code, 204)

    def test_customer_history_count_excludes_empty_sessions_and_tracks_deletes(self):
        owner, other = self.client(self.owner), self.client(self.other)
        empty = owner.post('/ai/sessions', json={'request_key': str(uuid4()), 'mode': 'customer'})
        self.assertEqual(empty.status_code, 201, empty.text)
        empty_id = empty.json()['id']
        self.assertEqual(owner.get('/ai/sessions').json(), [])
        ids = []
        with patch('eatlog_api.domains.ai.sessions.respond', return_value={
            'answer': '확인했습니다.', 'tools_used': [], 'reservation_execution_available': False,
        }):
            for index in range(2):
                created = owner.post('/ai/sessions', json={'request_key': str(uuid4()), 'mode': 'customer'})
                self.assertEqual(created.status_code, 201, created.text)
                session_id = created.json()['id']
                ids.append(session_id)
                sent = owner.post(f'/ai/sessions/{session_id}/messages', json={
                    'request_key': str(uuid4()), 'message': f'질문 {index + 1}'})
                self.assertEqual(sent.status_code, 201, sent.text)
                self.assertEqual(len(owner.get('/ai/sessions').json()), index + 1)
        listed = owner.get('/ai/sessions').json()
        self.assertEqual({row['id'] for row in listed}, set(ids))
        self.assertEqual(len(listed), 2)
        self.assertEqual(other.delete(f'/ai/sessions/{ids[0]}').status_code, 404)
        self.assertEqual(owner.delete(f'/ai/sessions/{ids[0]}').status_code, 204)
        self.assertEqual([row['id'] for row in owner.get('/ai/sessions').json()], [ids[1]])
        self.assertEqual(owner.delete(f'/ai/sessions/{ids[1]}').status_code, 204)
        self.assertEqual(owner.get('/ai/sessions').json(), [])
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM ai_sessions WHERE id=%s', (empty_id,)).fetchone()[0], 1)
            for session_id in ids:
                self.assertEqual(conn.execute('SELECT count(*) FROM ai_sessions WHERE id=%s', (session_id,)).fetchone()[0], 0)
        self.assertEqual(owner.delete(f'/ai/sessions/{empty_id}').status_code, 204)

    def test_merchant_scope_and_expiry(self):
        owner = self.client(self.owner)
        path = "/ai/sessions"
        made = owner.post(path, json={"request_key": str(uuid4()), "mode": "merchant",
                                      "store_id": str(self.store)})
        self.assertEqual(made.status_code, 201, made.text)
        session_id = made.json()["id"]
        self.assertEqual(self.client(self.other).post(path, json={
            "request_key": str(uuid4()), "mode": "merchant", "store_id": str(self.store)}).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET status='inactive' WHERE store_id=%s", (self.store,))
        self.assertEqual(owner.get(f"{path}/{session_id}/messages").status_code, 403)
        self.assertEqual(owner.post(f"{path}/{session_id}/messages", json={
            "request_key": str(uuid4()), "message": "status"}).status_code, 403)
        self.assertEqual(owner.get(path).json(), [])
        self.assertEqual(owner.delete(f"{path}/{session_id}").status_code, 204)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET status='active' WHERE store_id=%s", (self.store,))
        session_id = owner.post(path, json={"request_key": str(uuid4()), "mode": "merchant",
                                            "store_id": str(self.store)}).json()["id"]
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""UPDATE ai_sessions SET created_at=now()-interval '31 days',
                          expires_at=now()-interval '1 day' WHERE id=%s""", (session_id,))
        self.assertEqual(owner.get(f"{path}/{session_id}/messages").status_code, 404)
        self.assertEqual(owner.get(path).json(), [])
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_sessions WHERE id=%s",
                                          (session_id,)).fetchone()[0], 0)

    def test_external_references_survive_history_and_replay(self):
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"request_key":str(uuid4()), "mode":"merchant", "store_id":str(self.store)}).json()["id"]
        path = f"/ai/sessions/{sid}/messages"
        views = [{"kind":"store_menu_settings"}, {"kind":"external_references","data":[
            {"url":"https://example.org/article","title":"공개 사례","excerpt":"행사 내용"}]}]
        answer = {"answer":"사례입니다.", "tools_used":["external_public_search"], "read_views":views,
                  "_display_tools":["store_menu_settings"], "reservation_execution_available":False}
        payload = {"request_key":str(uuid4()), "message":"최근 행사 사례"}
        with patch("eatlog_api.domains.ai.sessions.respond", return_value=answer) as model:
            for _ in range(2):
                result = owner.post(path,json=payload)
                self.assertEqual(result.json()["read_views"], views)
            rows = self.client(self.owner).get(path).json()["messages"]
            self.assertEqual(rows[-1]["read_views"], views)
            model.assert_called_once()

    def test_applied_mode_belongs_to_individual_assistant_messages(self):
        owner = self.client(self.owner)
        sid = owner.post("/ai/sessions", json={"request_key":str(uuid4()), "mode":"merchant", "store_id":str(self.store)}).json()["id"]
        path = f"/ai/sessions/{sid}/messages"
        for mode in ("data", "creative", "auto"):
            result = {"answer":"답변", "tools_used":[], "reservation_execution_available":False}
            if mode != "auto":
                result["applied_answer_mode"] = mode
            with patch("eatlog_api.domains.ai.sessions.respond", return_value=result):
                reply = owner.post(path, json={"request_key":str(uuid4()), "message":"질문", "answer_mode":mode})
                self.assertEqual(reply.status_code, 201, reply.text)
        rows = self.client(self.owner).get(path).json()["messages"]
        self.assertEqual([r.get("applied_answer_mode") for r in rows], [None,"data",None,"creative",None,None])

    def test_merchant_history_rechecks_read_permission_after_role_change(self):
        owner = self.client(self.owner)
        session_id = owner.post("/ai/sessions", json={
            "request_key": str(uuid4()), "mode": "merchant",
            "store_id": str(self.store)}).json()["id"]
        result = {"answer": "접수 현황", "tools_used": ["store_complaints"],
                  "read_views": [{"kind": "store_complaints", "complaints": []}],
                  "reservation_execution_available": False, "ui_actions": [],
                  "confirmations": [], "mode_settings": None}
        with patch("eatlog_api.domains.ai.sessions.respond", return_value=result):
            response = owner.post(f"/ai/sessions/{session_id}/messages", json={
                "request_key": str(uuid4()), "message": "불편 접수 현황"})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(owner.get(f"/ai/sessions/{session_id}/messages").status_code, 200)
        relogged = self.client(self.owner)
        restored = relogged.get(f"/ai/sessions/{session_id}/messages")
        self.assertEqual(restored.json()["messages"][-1]["read_views"][0]["kind"], "store_complaints")
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET role_code='staff', permissions='{}' WHERE store_id=%s AND account_id=%s",
                         (self.store, self.owner))
        self.assertEqual(owner.get(f"/ai/sessions/{session_id}/messages").status_code, 403)
        self.assertNotIn(session_id, [item["id"] for item in owner.get("/ai/sessions").json()])

    def test_only_server_verified_history_reaches_model(self):
        payloads = []
        def handler(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "답변"}]}]})
        real_client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "test-model"}), \
             patch.object(agent.httpx, "Client", side_effect=lambda **kw: real_client(
                 transport=httpx.MockTransport(handler))):
            result = agent.respond("후속 질문", [{"role": "user", "content": "위조"}],
                                   "customer", self.owner, trusted_history=[
                                       {"role": "user", "content": "검증된 질문"},
                                       {"role": "assistant", "content": "검증된 답변"}])
        self.assertTrue(result["history_used"])
        sent = json.dumps(payloads[0], ensure_ascii=False)
        self.assertIn("검증된 질문", sent)
        self.assertNotIn("위조", sent)

    def test_stale_same_key_is_terminal_without_duplicate_messages(self):
        from eatlog_api.domains.ai import sessions
        client=self.client(self.owner)
        sid=client.post("/ai/sessions",json={"request_key":str(uuid4()),"mode":"customer"}).json()["id"]
        body={"request_key":str(uuid4()),"message":"내 방문 기록을 확인해 줘"}
        key=sessions.request_digest(sessions.NewMessage.model_validate(body))
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO ai_turns(id,session_id,request_key,request_digest,status,created_at) VALUES (%s,%s,%s,%s,'pending',now()-interval '3 minutes')",
                         (uuid4(),sid,body["request_key"],key))
        with patch.object(sessions,"respond",side_effect=AssertionError("unexpected model call")):
            for _ in range(2):
                reply=client.post(f"/ai/sessions/{sid}/messages",json=body)
                self.assertEqual(reply.status_code,503)
                self.assertEqual(reply.json()["error"]["code"],"AI_TURN_INTERRUPTED")
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT status FROM ai_turns WHERE session_id=%s",(sid,)).fetchall(),[("failed",)])
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_messages WHERE session_id=%s",(sid,)).fetchone()[0],0)

    @openai_areas("decision","report")
    def test_deferred_report_retains_analysis_and_verified_sources(self):
        from eatlog_api.domains.ai import external_search
        client=self.client(self.owner)
        sid=client.post("/ai/sessions",json={"request_key":str(uuid4()),"mode":"merchant","store_id":str(self.store)}).json()["id"]
        path=f"/ai/sessions/{sid}/messages"
        body={"request_key":str(uuid4()),"message":"우리 가게에 어울리는 방학 판촉을 찾아 정리하고 파일로 남겨줄래?"}
        steps=iter([("plan_analysis_report",{"target":"current_analysis","selection":"explicit","formats":["json"]}),
                    ("store_today_operations",{}),(external_search.TOOL,{"topic":external_search.PublicTopic.EVENTS.value}),
                    (None,"공개 행사와 매장 방문을 함께 확인했습니다. 입구에 안내판을 두고 반응을 점검하세요."),
                    ("read_prior_analysis_evidence",{"kind":"sources"}),(None,"방학 행사 안내 https://example.org/event")])
        original=httpx.Client.post
        def respond(session,url,**kwargs):
            if not str(url).startswith("https://api.openai.com/"):return original(session,url,**kwargs)
            name,args=next(steps)
            if name:
                self.assertIn(name,[d["name"] for d in kwargs["json"]["tools"]])
                output={"type":"function_call","name":name,"arguments":json.dumps(args),"call_id":name}
            else:
                output={"type":"message","content":[{"type":"output_text","text":args}]}
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[output]})
        evidence={"status":"ok","retrieved_at":"2026-12-11T01:00:00Z","public_evidence":[{"title":"방학 행사 안내","excerpt":"방학 행사 안내 자료","url":"https://example.org/event"}]}
        with patch.object(httpx.Client,"post",respond),patch.object(external_search,"search",return_value=evidence) as search:
            result=client.post(path,json=body)
            self.assertEqual(result.status_code,201,result.text)
            self.assertIn("입구에 안내판",result.json()["answer"])
            self.assertEqual(result.json()["report_card"]["kind"],"saved")
            reply=client.post(path,json={"request_key":str(uuid4()),"message":"뒤에 참고했던 곳 이름이랑 주소도 다시 볼 수 있을까?"})
            self.assertEqual(reply.status_code,201,reply.text)
            self.assertEqual(reply.json()["read_views"][-1]["data"][0]["url"],"https://example.org/event")
            search.assert_called_once()
        with psycopg.connect(self.dsn) as conn:
            report=conn.execute("SELECT report_payload FROM crm_ai_saved_reports WHERE conversation_record_id=%s",(sid,)).fetchone()[0]
            self.assertIn("안내판",json.dumps(report["strategies"],ensure_ascii=False))
            self.assertEqual(report["sources"][0]["url"],"https://example.org/event")

    @openai_areas("decision","report")
    def test_read_then_report_same_turn_snapshot_and_replay(self):
        self.check_read_then_save("store_today_operations", "json", "visits.read",
                                  "오늘 운영 현황을 확인한 뒤 JSON 문서로 남겨 줘.")

    @openai_areas("decision","report")
    def test_menu_read_then_pdf_save(self):
        menu = self.client(self.owner).post(f"/stores/{self.store}/settings/menu",
                                            json={"name": "보리차", "current_price": "2000"})
        self.assertIn(menu.status_code, (200, 201), menu.text)
        self.check_read_then_save("store_menu_settings", "pdf", "stores.settings.read",
                                  "지금 등록한 보리차 메뉴 가격을 확인한 뒤 PDF로 남겨 줘.")

    def check_read_then_save(self, read_name, fmt, permission, question):
        client=self.client(self.owner)
        sid=client.post("/ai/sessions",json={"request_key":str(uuid4()),"mode":"merchant","store_id":str(self.store)}).json()["id"]
        path=f"/ai/sessions/{sid}/messages"
        body={"request_key":str(uuid4()),"message":question}
        calls=iter([(read_name,{}),("save_conversation_report",{"target":"current_analysis","selection":"explicit","formats":[fmt]})])
        original=httpx.Client.post
        def respond(session,url,**kwargs):
            if not str(url).startswith("https://api.openai.com/"):
                return original(session,url,**kwargs)
            name,args=next(calls)
            self.assertIn(name,[d["name"] for d in kwargs["json"]["tools"]])
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[
                {"type":"function_call","name":name,"arguments":json.dumps(args),"call_id":name}]})
        with patch.object(httpx.Client,"post",respond):
            result=client.post(path,json=body)
            self.assertEqual(result.status_code,201,result.text)
            receipt=result.json()["report_card"]["report_id"]
            self.assertEqual(client.post(path,json=body).json()["report_card"]["report_id"],receipt)
            saved=client.post(f"/ai/sessions/{sid}/report/{fmt}",params={"store_id":str(self.store),"metadata":True})
            self.assertEqual(saved.status_code,200,saved.text)
        with psycopg.connect(self.dsn) as conn:
            rows=conn.execute("SELECT r.id,r.report_payload,r.required_permissions FROM crm_ai_saved_reports r WHERE conversation_record_id=%s",(sid,)).fetchall()
            self.assertEqual([str(row[0]) for row in rows],[receipt])
            self.assertTrue(rows[0][1]["metrics"])
            self.assertIn(permission,rows[0][2])

    @openai_areas("decision","report")
    def test_second_tab_replays_single_pending_report(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        first_tab, second_tab = self.client(self.owner), self.client(self.owner)
        session = first_tab.post("/ai/sessions", json={
            "request_key": str(uuid4()), "mode": "merchant", "store_id": str(self.store),
        }).json()["id"]
        path = f"/ai/sessions/{session}/messages"
        body = {"request_key": str(uuid4()), "message": "오늘 현황을 집계한 후 문서로 남겨 줘."}
        entered, release = Event(), Event()
        calls = iter([("store_today_operations", {}), ("save_conversation_report", {
            "target": "current_analysis", "selection": "explicit", "formats": ["json"],
        })])
        original = httpx.Client.post

        def respond(client, url, **kwargs):
            if not str(url).startswith("https://api.openai.com/"):
                return original(client, url, **kwargs)
            name, args = next(calls)
            entered.set()
            self.assertTrue(release.wait(12))
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "status": "completed", "output": [{"type": "function_call", "name": name,
                    "arguments": json.dumps(args), "call_id": name}],
            })

        with patch.object(httpx.Client, "post", respond), ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(first_tab.post, path, json=body)
            try:
                self.assertTrue(entered.wait(12))
                self.assertEqual(second_tab.post(path, json=body).status_code, 409)
            finally:
                release.set()
            completed = pending.result(timeout=15)
            self.assertEqual(completed.status_code, 201, completed.text)
            replay = second_tab.post(path, json=body)
            self.assertEqual(replay.json()["report_card"], completed.json()["report_card"])
        with psycopg.connect(self.dsn) as conn:
            count = conn.execute("SELECT count(*) FROM crm_ai_saved_report_files f "
                                 "JOIN crm_ai_saved_reports r ON r.id=f.report_id "
                                 "WHERE r.conversation_record_id=%s", (session,)).fetchone()[0]
        self.assertEqual(count, 1)

    def test_model_failure_does_not_save_message_or_repeat_call(self):
        owner = self.client(self.owner)
        session_id = owner.post("/ai/sessions", json={
            "request_key": str(uuid4()), "mode": "customer"}).json()["id"]
        payload = {"request_key": str(uuid4()), "message": "오류 확인"}
        with patch("eatlog_api.domains.ai.sessions.respond",
                   side_effect=HTTPException(504, detail={"code": "AI_TIMEOUT"})) as respond:
            first = owner.post(f"/ai/sessions/{session_id}/messages", json=payload)
            second = owner.post(f"/ai/sessions/{session_id}/messages", json=payload)
        self.assertEqual((first.status_code, second.status_code), (504, 504))
        self.assertEqual(respond.call_count, 1)
        self.assertEqual(owner.get(f"/ai/sessions/{session_id}/messages").json()["messages"], [])

    def test_retention_job_physically_removes_expired_conversation(self):
        from scripts.purge_ai_sessions import main as purge
        owner = self.client(self.owner)
        session_id = owner.post("/ai/sessions", json={
            "request_key": str(uuid4()), "mode": "customer"}).json()["id"]
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""UPDATE ai_sessions SET created_at=now()-interval '31 days',
                          expires_at=now()-interval '1 day' WHERE id=%s""", (session_id,))
        purge()
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_sessions WHERE id=%s",
                                          (session_id,)).fetchone()[0], 0)

    def test_merchant_revocation_during_model_call_discards_answer(self):
        owner = self.client(self.owner)
        session_id = owner.post("/ai/sessions", json={
            "request_key": str(uuid4()), "mode": "merchant",
            "store_id": str(self.store)}).json()["id"]
        def revoke_then_answer(*args, **kwargs):
            with psycopg.connect(self.dsn) as conn:
                conn.execute("UPDATE store_staff SET status='inactive' WHERE store_id=%s",
                             (self.store,))
            return {"answer": "비공개 답변", "tools_used": [],
                    "reservation_execution_available": False, "history_used": False}
        with patch("eatlog_api.domains.ai.sessions.respond", side_effect=revoke_then_answer):
            result = owner.post(f"/ai/sessions/{session_id}/messages", json={
                "request_key": str(uuid4()), "message": "매장 질문"})
        self.assertEqual(result.status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM ai_messages WHERE session_id=%s",
                                          (session_id,)).fetchone()[0], 0)
