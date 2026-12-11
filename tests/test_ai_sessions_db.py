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

from eatlog_api import auth
from eatlog_api.domains.ai import agent
from eatlog_api.main import app


class AISessionDBTests(unittest.TestCase):
    def setUp(self):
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
                    self.assertEqual(len(owner.get(listing).json()), 4)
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
                    self.assertEqual(len(owner.get(listing).json()), 4)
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
