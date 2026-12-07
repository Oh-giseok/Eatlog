"""AI API boundary and tool-loop tests using mocked OpenAI and data sources."""

import json
import os
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from eatlog_api import auth
from eatlog_api.main import app
from eatlog_api.domains.ai import agent, tools


class AIChatTests(unittest.TestCase):
    def setUp(self):
        self.audit_patch = patch('eatlog_api.domains.ai.audit.run',
                                 side_effect=lambda fn, *args, **kwargs: fn(*args, **kwargs))
        self.audit_patch.start()
        self.account_id = uuid4()
        app.dependency_overrides[auth.current_account] = lambda: {"id": self.account_id}
        self.client = TestClient(app)

    def tearDown(self):
        self.audit_patch.stop()
        app.dependency_overrides.clear()
        self.client.close()

    def test_missing_configuration(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "", "EATLOG_OPENAI_MODEL": ""}):
            response = self.client.post("/ai/chat", json={"mode": "customer", "message": "안녕"})
            health = self.client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "AI_NOT_CONFIGURED")
        self.assertEqual(health.status_code, 200)

    def test_unauthenticated(self):
        app.dependency_overrides.clear()
        self.assertEqual(self.client.post("/ai/chat", json={"mode": "customer", "message": "안녕"}).status_code, 401)

    def test_merchant_denied_before_model_call(self):
        from fastapi import HTTPException
        with patch.object(auth, "store_access", side_effect=HTTPException(403)), patch.object(agent, "respond") as respond:
            response = self.client.post("/ai/chat", json={"mode": "merchant", "store_id": str(uuid4()), "message": "현황"})
        self.assertEqual(response.status_code, 403)
        respond.assert_not_called()

    def test_user_cannot_supply_identity(self):
        response = self.client.post("/ai/chat", json={"mode": "customer", "message": "예약", "account_id": str(uuid4())})
        self.assertEqual(response.status_code, 422)




    def test_openai_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout("timeout", request=request)
        transport = httpx.MockTransport(handler)
        real_client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "test-model"}), \
             patch.object(agent.httpx, "Client", side_effect=lambda **kw: real_client(transport=transport)):
            response = self.client.post("/ai/chat", json={"mode": "customer", "message": "안녕"})
        self.assertEqual(response.status_code, 504)

    def test_malformed_provider_responses_are_safe_errors(self):
        cases = [None, [], {'status':'completed','output':{}},
                 {'status':'completed','output':[None]},
                 {'status':'completed','output':[{'type':'message','content':None}]},
                 {'status':'completed','output':[{'type':'function_call','name':'search_stores','arguments':'{}'}]},
                 {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':None}]}]}]
        real_client = httpx.Client
        for body in cases:
            with self.subTest(body=body), \
                 patch.dict(os.environ, {'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
                 patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(
                     transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)))):
                response = self.client.post('/ai/chat', json={'mode':'customer','message':'안녕'})
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.json()['error']['code'], 'AI_UNAVAILABLE')

    def test_store_access_is_rechecked_on_each_request(self):
        from fastapi import HTTPException
        store_id = uuid4()
        answer = {'answer':'확인했습니다.', 'tools_used':[], 'reservation_execution_available':False}
        with patch.object(auth, 'store_access', side_effect=[{'store_id':store_id}, HTTPException(403)] ) as check, \
             patch('eatlog_api.domains.ai.router.respond', return_value=answer) as respond:
            body = {'mode':'merchant','store_id':str(store_id),'message':'매장 현황'}
            self.assertEqual(self.client.post('/ai/chat',json=body).status_code, 200)
            self.assertEqual(self.client.post('/ai/chat',json=body).status_code, 403)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(respond.call_count, 1)

    def test_expired_or_revoked_session_and_inactive_account(self):
        from fastapi import HTTPException
        conn = MagicMock()
        ctx = MagicMock()
        ctx.__enter__.return_value = conn
        with patch.object(auth, 'connection', return_value=ctx):
            conn.execute.return_value.fetchone.return_value = None
            with self.assertRaises(HTTPException) as expired:
                auth.current_account('fake-expired-session')
            self.assertEqual(expired.exception.status_code, 401)
            conn.execute.return_value.fetchone.return_value = {'status':'inactive'}
            with self.assertRaises(HTTPException) as inactive:
                auth.current_account('fake-inactive-session')
            self.assertEqual(inactive.exception.status_code, 403)

    def test_store_membership_absent_is_denied(self):
        from fastapi import HTTPException
        conn = MagicMock()
        ctx = MagicMock()
        ctx.__enter__.return_value = conn
        conn.execute.return_value.fetchone.return_value = None
        with patch.object(auth, 'connection', return_value=ctx):
            with self.assertRaises(HTTPException) as denied:
                auth.store_access(uuid4(), {'id':self.account_id})
        self.assertEqual(denied.exception.status_code, 403)

    def test_temperature_by_question_and_model_capability(self):
        examples = [("내 예약을 취소해 줘", "customer", "reservation_write"),
                    ("파스타 매장 찾아줘", "customer", "discovery"),
                    ("내 방문 이력 알려줘", "customer", "history"),
                    ("오늘 예약 현황 알려줘", "merchant", "merchant_data"),
                    ("운영 개선 조언해줘", "merchant", "advice"),
                    ("새로운 아이디어 추천해줘", "merchant", "creative")]
        for question, mode, expected in examples:
            with self.subTest(question=question):
                self.assertEqual(agent.classify_question(question, mode), expected)
        payloads = []
        def handler(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "안녕하세요."}]}]})
        real_client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "gpt-6.1-terra"}), \
             patch.object(agent.httpx, "Client", side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))):
            self.client.post("/ai/chat", json={"mode": "customer", "message": "내 예약을 취소해 줘"})
        self.assertEqual(payloads[0]["temperature"], 0.0)
        self.assertEqual(payloads[0]["reasoning"], {"effort": "none"})
        payloads.clear()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "other-model"}), \
             patch.object(agent.httpx, "Client", side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))):
            self.client.post("/ai/chat", json={"mode": "customer", "message": "안녕"})
        self.assertNotIn("temperature", payloads[0])
        self.assertNotIn("reasoning", payloads[0])




    def test_invalid_period_and_followup_temperature(self):
        payloads = []
        def handler(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "확인해 드릴게요."}]}]})
        real_client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "gpt-6.1-terra"}), \
             patch.object(agent.httpx, "Client", side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))):
            result = self.client.post("/ai/chat", json={"mode": "customer", "message": "그건 언제야?",
                "history": [{"role": "user", "content": "내 예약 내역 알려줘"},
                            {"role": "assistant", "content": "예약을 확인해 드릴게요."}]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(payloads[0]["temperature"], 0.5)
        self.assertNotIn("내 예약 내역", payloads[0]["input"][0]["content"])
        self.assertFalse(result.json()['history_used'])


if __name__ == "__main__":
    unittest.main()
