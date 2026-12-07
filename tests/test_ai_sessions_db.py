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
