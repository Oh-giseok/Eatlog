"""AI-4 public catalog boundaries, with a substitute model and no database writes."""

import json
import os
import unittest
from datetime import datetime, timedelta, time
from decimal import Decimal
from zoneinfo import ZoneInfo
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from eatlog_api import auth
from eatlog_api.main import app
from eatlog_api.domains.ai import agent, harness
from eatlog_api.domains.ai.customer import store_reads as ai_stores
from eatlog_api.domains.discovery.store_search import StoreSearchResult
from eatlog_api.domains.discovery.store_detail import StoreDetail, MenuItem, WeeklyHours, HoursException, HoursPeriod


class DiscoveryToolTests(unittest.TestCase):
    def setUp(self):
        self.account = uuid4()
        self.store = uuid4()

    def test_search_is_bounded_and_empty_is_distinct(self):
        rows = [StoreSearchResult(id=uuid4(), name=f"가상매장{i}", address="가상주소") for i in range(9)]
        with patch.object(ai_stores.discovery, 'search_stores', return_value=rows) as lookup:
            result = harness.dispatch('search_public_stores', {'query': '  가상  '}, self.account, 'customer')
        lookup.assert_called_once_with('가상')
        self.assertEqual(result['shown'], 5)
        self.assertTrue(result['more_results'])
        self.assertEqual(len(result['stores']), 5)
        with patch.object(ai_stores.discovery, 'search_stores', return_value=[]):
            self.assertEqual(harness.dispatch('search_public_stores', {'query': '없는매장'}, self.account, 'customer')['status'], 'no_results')

    def test_detail_uses_public_lookup_and_exposes_basic_fields_only(self):
        public = StoreDetail(id=self.store, name='가상매장', introduction='소개', address='가상주소',
                             latitude=None, longitude=None, timezone='Asia/Seoul', image_urls=[],
                             menu=[], weekly_hours=[], hours_exceptions=[])
        with patch.object(ai_stores.discovery, 'load_store_detail', return_value=public) as lookup:
            result = harness.dispatch('get_public_store_detail', {'store_id': str(self.store)}, self.account, 'customer')
        lookup.assert_called_once_with(self.store)
        self.assertEqual(result['store']['name'], '가상매장')
        self.assertEqual(set(result['store']), {'id','name','address','introduction'})
        with patch.object(ai_stores.discovery, 'load_store_detail', return_value=None):
            self.assertEqual(harness.dispatch('get_public_store_detail', {'store_id': str(uuid4())}, self.account, 'customer')['status'], 'not_found')

    def test_detail_menu_prices_hours_and_exceptions_are_bounded(self):
        today = datetime.now(ZoneInfo('Asia/Seoul')).date()
        menus=[MenuItem(id=uuid4(),name=f'Dish {i}',description='Synthetic',price=Decimal('12500.00'),currency='KRW') for i in range(12)]
        hours=[WeeklyHours(weekday=0,kind='open',starts_at=time(10),ends_at=time(22),crosses_midnight=False)]
        exceptions=[HoursException(service_date=today+timedelta(days=i),is_closed=True,periods=[]) for i in range(1,18)]
        row=StoreDetail(id=self.store,name='Synthetic',introduction=None,address='Test address',
                        latitude=None,longitude=None,timezone='Asia/Seoul',image_urls=[],
                        menu=menus,weekly_hours=hours,hours_exceptions=exceptions)
        with patch.object(ai_stores.discovery,'load_store_detail',return_value=row):
            result=harness.dispatch('get_public_store_detail',{'store_id':str(self.store)},self.account,'customer')
        self.assertEqual(len(result['menu']),10)
        self.assertTrue(result['menu_more_results'])
        self.assertEqual(result['menu'][0]['price'],'12500.00')
        self.assertNotIn('id',result['menu'][0])
        self.assertEqual(result['weekly_hours'][0]['kind'],'open')
        self.assertEqual(len(result['hours_exceptions']),14)
        self.assertTrue(result['exceptions_more_results'])
        self.assertNotIn('note',result['hours_exceptions'][0])

    def test_untrusted_parameters_and_roles_fail_closed(self):
        for args in ({'query': ''}, {'query': 'a' * 81}, {'query': '가상', 'account_id': str(uuid4())}):
            with self.subTest(args=args), self.assertRaises(ValidationError):
                harness.dispatch('search_public_stores', args, self.account, 'customer')
        with self.assertRaises(ValidationError):
            harness.dispatch('get_public_store_detail', {'store_id': 'not-a-uuid'}, self.account, 'customer')
        with self.assertRaises(ValueError):
            harness.dispatch('search_public_stores', {'query': '가상'}, self.account, 'merchant', self.store)
        with self.assertRaises(ValueError):
            harness.dispatch('search_public_stores', {'query': '가상'}, None, 'customer')
        for name in ('get_public_menu','get_public_hours','store_sales_summary','execute_reservation'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                harness.dispatch(name, {}, self.account, 'customer')

    def test_catalog_failure_is_generic_model_tool_error(self):
        calls=[]
        def model(request):
            payload=json.loads(request.content)
            calls.append(payload)
            output=([{'type':'function_call','name':'search_public_stores','call_id':'c1','arguments':'{"query":"가상"}'}]
                    if len(calls)==1 else [{'type':'message','content':[{'type':'output_text','text':'조회할 수 없습니다.'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        real_client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:real_client(transport=httpx.MockTransport(model))), \
             patch.object(ai_stores.discovery,'search_stores',side_effect=psycopg.OperationalError('private database context')):
            result=agent.respond('가상 매장',[], 'customer',self.account)
        self.assertEqual(result['tools_used'],[])
        self.assertEqual(json.loads(calls[1]['input'][-1]['output'])['status'],'error')
        self.assertNotIn('private database context',json.dumps(calls,ensure_ascii=False))

    def test_model_function_call_uses_shared_lookup_and_minimizes_reference(self):
        calls=[]
        def model(request):
            payload=json.loads(request.content)
            calls.append(payload)
            output=([{'type':'function_call','name':'search_public_stores','call_id':'c1','arguments':'{"query":"가상"}'}]
                    if len(calls)==1 else [{'type':'message','content':[{'type':'output_text','text':'검색 결과를 확인했습니다.'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        rows=[StoreSearchResult(id=self.store,name='가상매장',address='가상주소')]
        real_client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:real_client(transport=httpx.MockTransport(model))), \
             patch.object(ai_stores.discovery,'search_stores',return_value=rows):
            result=agent.respond('가상 매장 찾아줘',[], 'customer',self.account)
        self.assertEqual(result['tools_used'],['search_public_stores'])
        self.assertEqual(json.loads(calls[1]['input'][-1]['output'])['stores'][0]['name'],'가상매장')
        self.assertNotIn(str(self.store),json.dumps(calls[1],ensure_ascii=False))

    def test_sequential_search_then_detail_uses_verified_public_reference(self):
        calls=[]
        def model(request):
            payload=json.loads(request.content)
            calls.append(payload)
            if len(calls)==1:
                output=[{'type':'function_call','name':'search_public_stores','call_id':'search','arguments':'{"query":"가상"}'}]
            elif len(calls)==2:
                alias=json.loads(payload['input'][-1]['output'])['stores'][0]['id']
                output=[{'type':'function_call','name':'get_public_store_detail','call_id':'detail',
                         'arguments':json.dumps({'store_id':alias})}]
            else:
                output=[{'type':'message','content':[{'type':'output_text','text':'공개 매장 상세를 확인했습니다.'}]}]
            return httpx.Response(200,json={'status':'completed','output':output})
        row=StoreDetail(id=self.store,name='가상매장',address='가상주소',introduction=None,
                        latitude=None,longitude=None,timezone='Asia/Seoul',image_urls=[],menu=[],
                        weekly_hours=[],hours_exceptions=[])
        real_client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:real_client(transport=httpx.MockTransport(model))), \
             patch.object(ai_stores.discovery,'search_stores',return_value=[StoreSearchResult(id=self.store,name='가상매장',address='가상주소')]), \
             patch.object(ai_stores.discovery,'load_store_detail',return_value=row) as detail:
            result=agent.respond('가상 매장 자세히 알려줘',[],'customer',self.account)
        detail.assert_called_once_with(self.store)
        self.assertEqual(result['tools_used'],['search_public_stores','get_public_store_detail'])
        self.assertNotIn(str(self.store),json.dumps(calls[2],ensure_ascii=False))

    def test_public_result_text_is_minimized_before_external_model(self):
        calls=[]
        def model(request):
            payload=json.loads(request.content)
            calls.append(payload)
            output=([{'type':'function_call','name':'search_public_stores','call_id':'c1','arguments':'{"query":"가상"}'}]
                    if len(calls)==1 else [{'type':'message','content':[{'type':'output_text','text':'확인했습니다.'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        rows=[StoreSearchResult(id=self.store,name='가상매장',address='testperson@example.invalid 010-1234-5678')]
        real_client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:real_client(transport=httpx.MockTransport(model))), \
             patch.object(ai_stores.discovery,'search_stores',return_value=rows):
            agent.respond('가상 매장 찾아줘',[],'customer',self.account)
        sent=json.dumps(calls[1],ensure_ascii=False)
        self.assertNotIn('testperson@example.invalid',sent)
        self.assertNotIn('010-1234-5678',sent)

    def test_http_requires_login_and_merchant_store_membership(self):
        with TestClient(app) as client:
            self.assertEqual(client.post('/ai/chat',json={'mode':'customer','message':'가게 찾아줘'}).status_code,401)
            app.dependency_overrides[auth.current_account]=lambda:{'id':self.account}
            try:
                with patch.object(auth,'store_access',side_effect=HTTPException(403)):
                    self.assertEqual(client.post('/ai/chat',json={'mode':'merchant','store_id':str(self.store),'message':'가게 찾아줘'}).status_code,403)
            finally:
                app.dependency_overrides.clear()


if __name__=='__main__': unittest.main()
