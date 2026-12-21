"""AI API boundary and tool-loop tests using mocked OpenAI and data sources."""

import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient

from merchant_planner import openai_areas
from eatlog_api import auth
from eatlog_api.main import app
from eatlog_api.domains.ai import agent, harness, tools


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

    def test_model_sees_canonical_customer_tools_while_legacy_dispatch_stays_available(self):
        names = {item['name'] for item in harness.definitions('customer')}
        self.assertIn('search_public_stores', names)
        self.assertIn('get_public_store_detail', names)
        self.assertIn('my_complaint_list', names)
        self.assertNotIn('search_stores', names)
        self.assertNotIn('store_detail', names)
        self.assertNotIn('my_complaints', names)
        self.assertIn('search_stores', harness.registry('customer'))
        self.assertNotIn('ui_action', {item['name'] for item in harness.definitions('merchant', include_navigation=False)})
        self.assertFalse(agent.navigation_requested('현재 웨이팅 목록 조회'))
        self.assertTrue(agent.navigation_requested('웨이팅 관리 화면 열어줘'))

    def test_model_answer_facts_use_actual_nearest_slot_and_keep_card_source(self):
        result = {'status': 'ok', 'service_date': '2026-12-09', 'party_size': 2,
                  'timezone': 'Asia/Seoul', 'requested_time': '15:00',
                  'requested_available_table_count': 0,
                  'slots': [{'scheduled_start': '2026-12-09T15:06:00+09:00', 'available_table_count': 1},
                            {'scheduled_start': '2026-12-09T16:00:00+09:00', 'available_table_count': 2}]}
        facts = agent.model_read_facts('reservation_available_times', result)
        self.assertEqual(facts['closest_available_slots'][0]['scheduled_start'], '2026-12-09T15:06:00+09:00')
        self.assertEqual(facts['requested_available_table_count'], 0)
        self.assertEqual(len(result['slots']), 2)

    @openai_areas("booking")
    def test_merchant_reservation_time_reaches_model_without_private_label(self):
        store = uuid4()
        payloads = []
        def handler(request):
            payload = json.loads(request.content)
            payloads.append(payload)
            if len(payloads) == 1:
                return httpx.Response(200, json={'status': 'completed', 'output': [{
                    'type': 'function_call', 'call_id': 'reservation-times',
                    'name': 'store_today_reservation_people', 'arguments': '{"scope":"not_admitted"}'}]})
            return httpx.Response(200, json={'status': 'completed', 'output': [{
                'type': 'message', 'content': [{'type': 'output_text', 'text': '예약 시각은 오후 7시 6분입니다.'}]}]})
        source = {'status': 'ok', 'scope': 'not_admitted', 'date': '2026-12-09', 'timezone': 'Asia/Seoul',
                  'total': 1, 'reservations': [{'reservation_id': str(uuid4()), 'customer_label': '비공개 고객',
                                               'party_size': 2, 'status': 'confirmed',
                                               'scheduled_start': '2026-12-09T19:06:00+09:00'}]}
        conn = MagicMock(); conn.execute.return_value.fetchone.return_value = {'timezone': 'Asia/Seoul'}
        manager = MagicMock(); manager.__enter__.return_value = conn
        real_client = httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-key', 'EATLOG_OPENAI_MODEL': 'gpt-6-luna'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))), \
             patch.object(agent.auth, 'connection', return_value=manager), \
             patch.object(agent.harness, 'dispatch', return_value=source):
            response = agent.respond('아직 입장하지 않은 예약 고객의 예약 시각 알려줘', [], 'merchant', self.account_id, store)
        model_output = json.loads(payloads[1]['input'][-1]['output'])
        self.assertEqual(model_output['answer_facts']['visible_reservation_times'][0]['scheduled_start'],
                         '2026-12-09T19:06:00+09:00')
        self.assertNotIn('customer_label', model_output['reservations'][0])
        self.assertNotIn('비공개 고객', json.dumps(payloads[1], ensure_ascii=False))
        self.assertTrue(model_output['answer_facts']['visible_reservation_times'][0]['name_on_card'])
        self.assertEqual(model_output['answer_facts']['visible_reservation_times'][0]['local_time'], '오후 7시 06분')
        self.assertEqual(response['read_views'][0]['reservations'][0]['scheduled_start'],
                         '2026-12-09T19:06:00+09:00')

    def test_prior_booking_reference_reaches_request_without_card_identity(self):
        from eatlog_api.domains.ai import sessions, contacts
        store = uuid4()
        card = {"kind":"store_today_reservation_people","timezone":"Asia/Seoul","total":1,"date":"2026-12-18",
                "reservations":[{"customer_label":"한가상","party_size":1,"status":"confirmed",
                                 "scheduled_start":"2026-12-18T05:50:00+00:00"}]}
        with patch("eatlog_api.domains.store_reservation_writes.authorize_manager") as authz:
            message, ref = sessions._reservation_reference(None,self.account_id,store,"한가상 고객 예약",[card])
            authz.assert_called_once_with(None,self.account_id,store)
        previous = {"role":"assistant","content":"오늘 예약 목록입니다.","read_views":[card],"reservation_reference":ref}
        sent = []
        def handler(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200,json={"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":"직전 목록 기준 오후 2시 50분 예약입니다."}]}]})
        manager = MagicMock()
        manager.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
        client = httpx.Client
        with patch.dict(os.environ, OPENAI_API_KEY="fixture", EATLOG_OPENAI_MODEL="gpt-6-luna"), \
             patch.object(agent.httpx,"Client",side_effect=lambda **kw: client(transport=httpx.MockTransport(handler))), \
             patch.object(agent.auth,"connection",return_value=manager), contacts.scope(contacts.Contacts()):
            agent.respond(message, [], "merchant", self.account_id, store, trusted_history=[previous])
        self.assertNotIn("한가상",json.dumps(sent,ensure_ascii=False))
        self.assertIn("오후 2시 50분",json.dumps(sent[0]["input"],ensure_ascii=False))

    @openai_areas("queue")
    def test_missing_live_eta_does_not_distract_from_waiting_count(self):
        payloads = []
        def handler(request):
            payloads.append(json.loads(request.content))
            output = ([{'type': 'function_call', 'call_id': 'waiting-count',
                        'name': 'store_current_waiting', 'arguments': '{}'}] if len(payloads) == 1 else
                      [{'type': 'message', 'content': [{'type': 'output_text', 'text': '현재 대기 1팀입니다.'}]}])
            return httpx.Response(200, json={'status': 'completed', 'output': output})
        conn = MagicMock(); conn.execute.return_value.fetchone.return_value = {'timezone': 'Asia/Seoul'}
        manager = MagicMock(); manager.__enter__.return_value = conn
        real_client = httpx.Client
        source = {'status': 'ok', 'date': '2026-12-09', 'waiting_teams': 1,
                  'called_teams': 0, 'estimated_minutes': None, 'basis': 'no_reliable_live_eta'}
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-key', 'EATLOG_OPENAI_MODEL': 'gpt-6-luna'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))), \
             patch.object(agent.auth, 'connection', return_value=manager), \
             patch.object(agent.harness, 'dispatch', return_value=source):
            response = agent.respond('웨이팅 조회', [], 'merchant', self.account_id, uuid4())
        model_output = json.loads(payloads[1]['input'][-1]['output'])
        self.assertEqual(model_output['waiting_teams'], 1)
        self.assertNotIn('estimated_minutes', model_output)
        self.assertEqual(response['read_views'][0]['estimated_minutes'], None)
        self.assertNotIn('ui_action', {item['name'] for item in payloads[0]['tools']})

    def test_customer_wrong_relative_tool_date_is_rejected_before_db_read(self):
        store = uuid4()
        payloads = []
        def handler(request):
            payload = json.loads(request.content)
            payloads.append(payload)
            if len(payloads) == 1:
                return httpx.Response(200, json={'status': 'completed', 'output': [{
                    'type': 'function_call', 'call_id': 'wrong-date', 'name': 'reservation_available_times',
                    'arguments': json.dumps({'store_id': str(store), 'service_date': '2025-01-02', 'party_size': 2})}]})
            return httpx.Response(200, json={'status': 'completed', 'output': [{
                'type': 'message', 'content': [{'type': 'output_text', 'text': '날짜를 다시 확인하겠습니다.'}]}]})
        conn = MagicMock(); conn.execute.return_value.fetchone.return_value = {'timezone': 'Asia/Seoul'}
        manager = MagicMock(); manager.__enter__.return_value = conn
        real_client = httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-key', 'EATLOG_OPENAI_MODEL': 'gpt-6-luna'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))), \
             patch.object(agent.auth, 'connection', return_value=manager), \
             patch.object(agent.harness, 'dispatch') as dispatched:
            result = agent.respond('내일 오후 7시 2명 예약 가능?', [], 'customer', self.account_id,
                trusted_history=[{'role': 'assistant', 'content': '매장을 확인했습니다.', 'read_views': [
                    {'kind': 'get_public_store_detail', 'store': {'id': str(store)}}]}])
        dispatched.assert_not_called()
        expected = (datetime.now(ZoneInfo('Asia/Seoul')).date() + timedelta(days=1)).isoformat()
        self.assertIn(datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat(), payloads[0]['instructions'])
        self.assertIn(expected, payloads[1]['input'][-1]['output'])
        self.assertEqual(result['store_cards'], [])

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
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "gpt-6-luna"}), \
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
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "EATLOG_OPENAI_MODEL": "gpt-6-luna"}), \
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
