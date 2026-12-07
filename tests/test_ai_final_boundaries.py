"""AI-only boundary tests with fake identities, model responses and DB results."""
import json
import os
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from fastapi import HTTPException

from eatlog_api import auth
from eatlog_api.main import app
from eatlog_api.domains.ai import agent, harness, tools


class FinalBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.audit_patch = patch('eatlog_api.domains.ai.audit.run',
                                 side_effect=lambda fn, *args, **kwargs: fn(*args, **kwargs))
        self.audit_patch.start()
        self.account = uuid4()
        self.client = TestClient(app)

    def tearDown(self):
        self.audit_patch.stop()
        app.dependency_overrides.clear()
        self.client.close()

    def test_logout_then_chat_rejects_revoked_cookie_mock_db(self):
        connection = MagicMock()
        context = MagicMock()
        context.__enter__.return_value = connection
        connection.execute.return_value.fetchone.return_value = None
        self.client.cookies.set(auth.COOKIE, 'fake-session')
        with patch.object(auth, 'connection', return_value=context):
            self.assertEqual(self.client.post('/auth/logout').status_code, 204)
            self.client.cookies.set(auth.COOKIE, 'fake-session')
            self.assertEqual(self.client.post('/ai/chat', json={'mode':'customer','message':'안녕'}).status_code, 401)


    def test_customer_registry_blocks_merchant_crm_and_write(self):
        for name in ('store_customer_overview','store_customer_payment_overview','execute_reservation'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                harness.dispatch(name, {}, self.account, 'customer')

    def test_individual_customer_endpoints_are_not_exposed(self):
        app.dependency_overrides[auth.current_account]=lambda:{'id':self.account}
        for path in ('search','select','summary','ranking'):
            with self.subTest(path=path):
                self.assertEqual(self.client.post('/ai/store-customer/'+path,json={}).status_code,404)

    def test_inactive_staff_or_different_store_denied_with_mocked_db(self):
        connection=MagicMock()
        context=MagicMock()
        context.__enter__.return_value=connection
        connection.execute.return_value.fetchone.return_value=None
        with patch.object(auth,'connection',return_value=context):
            for store in (uuid4(),uuid4()):
                with self.subTest(store=store), self.assertRaises(HTTPException) as denied:
                    auth.store_access(store, {'id':self.account})
                self.assertEqual(denied.exception.status_code,403)
                self.assertEqual(connection.execute.call_args.args[1], (self.account,store))

    def test_revoked_membership_checked_on_next_request_mocked_db(self):
        store=uuid4()
        connection=MagicMock()
        context=MagicMock()
        context.__enter__.return_value=connection
        connection.execute.return_value.fetchone.side_effect=[{'role_code':'owner'},None]
        with patch.object(auth,'connection',return_value=context):
            self.assertEqual(auth.store_access(store, {'id':self.account})['role_code'],'owner')
            with self.assertRaises(HTTPException) as revoked:
                auth.store_access(store, {'id':self.account})
        self.assertEqual(revoked.exception.status_code,403)


    def test_invalid_tool_call_returns_generic_error_to_model(self):
        payloads=[]
        def handler(request):
            payloads.append(json.loads(request.content))
            output = ([{'type':'function_call','name':'search_stores','call_id':'c1','arguments':'{"account_id":"other"}'}]
                      if len(payloads)==1 else [{'type':'message','content':[{'type':'output_text','text':'조회 조건을 확인해 주세요.'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        real_client=httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))):
            agent.respond('검색', [], 'customer', self.account)
        self.assertEqual(json.loads(payloads[1]['input'][-1]['output'])['status'],'error')

    def test_model_http_failure_does_not_automatically_retry(self):
        calls=[]
        def handler(request):
            calls.append(1)
            return httpx.Response(500, request=request)
        real_client=httpx.Client
        app.dependency_overrides[auth.current_account]=lambda:{'id':self.account}
        with patch.dict(os.environ, {'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))):
            response=self.client.post('/ai/chat',json={'mode':'customer','message':'안녕'})
        self.assertEqual(response.status_code,502)
        self.assertEqual(response.json()['error']['code'],'AI_UNAVAILABLE')
        self.assertEqual(len(calls),1)


if __name__ == '__main__': unittest.main()
