"""AI-4 shared-service checks against a dedicated, migrated *_test database.

Set EATLOG_TEST_DATABASE_URL explicitly. Synthetic fixtures stay inside a
transaction that is rolled back; never use DATABASE_URL as the fixture target.
"""

import json
import os
import unittest
import hashlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, time
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.errors import LockNotAvailable

from merchant_planner import openai_areas
from eatlog_api import auth
from eatlog_api.main import app
from eatlog_api.domains.discovery import store_reads as discovery
from eatlog_api.domains.discovery.store_discovery import StoreDiscoveryQuery
from eatlog_api.domains import store_settings, store_hours
from eatlog_api.domains.ai import harness, agent
from pydantic import ValidationError


class IsolatedStoreReads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get('EATLOG_TEST_DATABASE_URL')
        if not dsn:
            raise unittest.SkipTest('EATLOG_TEST_DATABASE_URL is required')
        details = conninfo_to_dict(dsn)
        if details.get('host') not in {'localhost', '127.0.0.1', '::1'} or not details.get('dbname', '').endswith('_test'):
            raise RuntimeError('Refusing fixture writes outside a loopback *_test database')
        cls.dsn = dsn
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            if conn.execute('SELECT current_database()').fetchone()[0] != details['dbname']:
                raise RuntimeError('Test connection resolved to another database')
            migrations = {row[0] for row in conn.execute('SELECT version FROM schema_migrations')}
            if '0013_menu_hard_delete_history.sql' not in migrations or len(migrations) < 13:
                raise RuntimeError('Test database migrations 0001-0013 are required')

    def setUp(self):
        self.conn = psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.public, self.private, self.inactive, self.empty = (uuid4() for _ in range(4))
        self.owner, self.granted, self.denied, self.disabled, self.inactive_staff, self.revoked, self.other = (uuid4() for _ in range(7))
        self.menu, self.hidden, self.foreign, self.deleted = (uuid4() for _ in range(4))

        for sid, status, published in ((self.public, 'active', True), (self.private, 'active', False),
                                        (self.inactive, 'inactive', True), (self.empty, 'active', True)):
            self.conn.execute('INSERT INTO stores(id,name,address,timezone,status,is_published,introduction) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                              (sid, 'AI4 synthetic ' + sid.hex[:8], 'Test address', 'Asia/Seoul', status, published, 'Synthetic introduction'))
        for account, status in ((self.owner,'active'),(self.granted,'active'),(self.denied,'active'),
                                (self.disabled,'disabled'),(self.inactive_staff,'active'),
                                (self.revoked,'active'),(self.other,'active')):
            self.conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,%s,'store','AI4 synthetic')", (account,status))
        for account, store, role, permissions, status, ended in (
            (self.owner,self.public,'owner',{},'active',None),
            (self.granted,self.public,'staff',{'stores.settings.read':True},'active',None),
            (self.denied,self.public,'staff',{},'active',None),
            (self.disabled,self.public,'staff',{'stores.settings.read':True},'active',None),
            (self.inactive_staff,self.public,'staff',{'stores.settings.read':True},'inactive',None),
            (self.revoked,self.public,'staff',{'stores.settings.read':True},'active',datetime.now(ZoneInfo('Asia/Seoul'))),
            (self.other,self.private,'owner',{},'active',None),
        ):
            self.conn.execute('INSERT INTO store_staff(id,store_id,account_id,role_code,permissions,status,ended_at) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                              (uuid4(),store,account,role,json.dumps(permissions),status,ended))
        for mid, sid, active, name in ((self.menu,self.public,True,'Visible dish'),
                                       (self.hidden,self.public,False,'Inactive dish'),
                                       (self.foreign,self.private,True,'Private dish'),
                                       (self.deleted,self.public,True,'Deleted dish')):
            self.conn.execute('INSERT INTO menu_items(id,store_id,name,description,current_price,currency,is_active) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                              (mid,sid,name,'Synthetic menu',Decimal('12500.00'),'KRW',active))
        self.conn.execute('DELETE FROM menu_items WHERE id=%s', (self.deleted,))
        self.conn.execute("INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight) VALUES (%s,%s,0,'open','10:00','22:00',false)", (uuid4(),self.public))
        self.closed_day = datetime.now(ZoneInfo('Asia/Seoul')).date() + timedelta(days=1)
        self.conn.execute('INSERT INTO operating_exceptions(id,store_id,service_date,is_closed) VALUES (%s,%s,%s,true)', (uuid4(),self.public,self.closed_day))
        self.open_day = datetime.now(ZoneInfo('Asia/Seoul')).date() + timedelta(days=2)
        self.conn.execute("INSERT INTO operating_exceptions(id,store_id,service_date,is_closed,starts_at,ends_at) VALUES (%s,%s,%s,false,'11:00','19:00')", (uuid4(),self.public,self.open_day))

        @contextmanager
        def connection():
            yield self.conn

        self.patcher = patch.object(auth, 'connection', side_effect=connection)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_unsettled_order_count_requires_pos_access_in_target_store(self):
        result = harness.dispatch("store_unsettled_orders", {}, self.owner, "merchant", self.public)
        self.assertEqual(result["unsettled_count"], 0)
        for actor in (self.other, self.denied):
            with self.assertRaises(HTTPException):
                harness.dispatch("store_unsettled_orders", {}, actor, "merchant", self.public)

    def test_price_filter_preserves_region_and_selected_store(self):
        from eatlog_api.domains.ai.customer.store_reads import search_public_menus_by_price
        lookup = {"max_price": 12500, "inclusive": True, "store_id": self.public}
        self.assertEqual(search_public_menus_by_price(**lookup, region="다른 지역")["stores"], [])
        self.assertEqual([row["id"] for row in search_public_menus_by_price(**lookup, region="Test address")["stores"]],
                         [str(self.public)])

    def test_menu_search_prefers_matches_beyond_default_preview(self):
        from eatlog_api.domains.ai.customer.store_reads import get_public_store_detail
        for index in range(13):
            self.conn.execute("INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active) VALUES (%s,%s,%s,1000,'KRW',true)",
                              (uuid4(), self.public, f"Synthetic {index}"))
        result = get_public_store_detail(self.public, menu_query="Visible dish")
        self.assertEqual(result["menu"][0]["name"], "Visible dish")
        self.assertEqual(Decimal(result["cheapest_menu"][0]["price"]), Decimal("1000"))

    def test_station_and_dish_keep_both_terms(self):
        from eatlog_api.domains.ai.customer.store_reads import search_public_stores
        self.conn.execute("UPDATE stores SET address='시험역' WHERE id=%s", (self.public,))
        self.conn.execute("UPDATE menu_items SET name='시험국밥' WHERE id=%s", (self.menu,))
        for query in ('시험역 시험국밥집', '시험역에 있는 시험국밥 식당', '시험역 시험국밥집에 예약하고 싶어'):
            self.assertEqual([s['id'] for s in search_public_stores(query)['stores']], [str(self.public)])
        self.assertEqual(search_public_stores('다른역 시험국밥집')['stores'], [])

    def test_catalog_merchant_reference_uses_only_public_peers(self):
        from eatlog_api.domains.ai import business_decision as b
        from test_ai_decision_support import BASE
        name = "여울밤수프"
        self.conn.execute("UPDATE menu_items SET name=%s,current_price=28000 WHERE id=%s", (name,self.menu))
        for sid in (self.empty,self.private,self.inactive):
            self.conn.execute("INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active) VALUES (%s,%s,%s,7000,'KRW',true)",
                              (uuid4(),sid,name+"면"))
        self.conn.execute("UPDATE stores SET address='연습동 (테스트 주소)' WHERE id=%s",(self.empty,))
        plan = b.DecisionPlan(goal="실현 가능성",proposal="단가 검토",menu_name=name,price_question="assess",alternatives=[BASE])
        decision = b.Decision(plan,"가격 검토",[],store_id=self.public)
        self.assertIsNone(decision.catalog)
        menu = harness.dispatch(b.MENU,{"query":name},self.owner,"merchant",self.public)
        decision.observe(b.MENU,menu)
        outcome = decision.evaluate()
        ref = b.reasoning_input(outcome)["verified_facts"]["catalog_reference"]
        self.assertEqual((ref["stores"],ref["test_stores"],ref["own_to_median"]),(1,1,4))
        self.assertNotIn("match",ref)
        self.assertNotIn("declared_spec_match",ref)
        self.assertEqual(b.choice_view(outcome)["catalog_reference"],{**ref,"match":"similar_name"})
        self.assertNotIn(str(self.empty),str(ref))
        self.assertIsNone(outcome["market_sample"])
        self.conn.execute("UPDATE menu_items SET name=%s WHERE store_id=%s",(name,self.empty))
        decision.observe(b.MENU,menu)
        self.assertEqual(decision.catalog["match"],"same_name")
        self.conn.execute("UPDATE menu_items SET description='보통 1그릇' WHERE name=%s",(name,))
        menu = harness.dispatch(b.MENU,{"query":name},self.owner,"merchant",self.public)
        decision.observe(b.MENU,menu)
        self.assertEqual(decision.catalog["match"],"same_spec")
        self.assertTrue(b.reasoning_input(decision.evaluate())["verified_facts"]["catalog_reference"]["declared_spec_match"])
        self.conn.execute("UPDATE stores SET is_published=false WHERE id=%s",(self.empty,))
        decision.observe(b.MENU,menu)
        self.assertIsNone(decision.catalog)
        self.assertEqual(len(decision.evaluate()["economic_analysis"]),8)

    def test_catalog_new_area_after_booking_does_not_inherit_store(self):
        from eatlog_api.domains.ai import presentation
        station = '나루' + self.public.hex[:6] + '역'
        self.conn.execute("UPDATE stores SET address=%s WHERE id=%s", (station, self.public))
        self.conn.execute("UPDATE menu_items SET name='밤수프' WHERE id=%s", (self.menu,))
        history = [dict(role="assistant", content="날짜를 선택하세요.", read_views=[
            dict(kind="reservation_available_times", store_id=str(self.empty), confirmed_fields=[])])]
        self.assertEqual(agent.customer_read_context(history)["store_id"], str(self.empty))
        client = httpx.Client

        def respond(request):
            last = json.loads(request.content)["input"][-1]
            if last.get("type") == "function_call_output":
                output = dict(type="message", content=[dict(type="output_text", text="조회 결과입니다.")])
            else:
                args = dict(region=station, query="밤수프", max_price=20000, inclusive=True, store_id=str(self.empty))
                output = dict(type="function_call", name="search_public_menus_by_price",
                              arguments=json.dumps(args), call_id="price")
            return httpx.Response(200, json=dict(status="completed", output=[output]))

        with patch.dict(os.environ, {"OPENAI_API_KEY":"test-key","EATLOG_OPENAI_MODEL":"test-model"}), \
                patch.object(agent.httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(respond))):
            result = presentation.visible(agent.respond(
                f"{station}에서 2만원 이하 밤수프집 추천해줘.", [], "customer", self.owner, trusted_history=history))
        self.assertEqual([row["id"] for row in result["store_cards"]], [str(self.public)])

    def test_catalog_preserves_station_and_category_across_tool_choices(self):
        from eatlog_api.domains.ai.customer import store_reads as catalog
        station = '가람' + self.public.hex[:6] + '역'
        self.conn.execute("UPDATE stores SET address=%s WHERE id=%s", (station, self.public))
        self.conn.execute("UPDATE stores SET address=%s WHERE id=%s", ('새'+station, self.empty))
        category = '분류' + self.public.hex[:6]
        cid = uuid4()
        self.conn.execute("INSERT INTO food_categories(id,name,status) VALUES (%s,%s,'active')", (cid,category))
        self.conn.execute("UPDATE menu_items SET food_category_id=%s WHERE id=%s", (cid,self.menu))
        filters = catalog.explicit_filters(f'{station} 근처 {category} 매장')
        offered = {'search_public_stores', 'discover_public_stores', 'search_external_places'}
        for name,args in [('search_public_stores',{'query':station}),
                          ('discover_public_stores',{'region':station}),
                          ('search_external_places',{'query':category})]:
            tool, params = catalog.align_search(name,args,filters,offered)
            self.assertNotEqual(tool,'search_external_places')
            rows = harness.dispatch(tool,params,self.owner,'customer')['stores']
            self.assertEqual([s['id'] for s in rows],[str(self.public)])
        self.assertEqual([s['id'] for s in catalog.search_public_stores(station)['stores']], [str(self.public)])

    def test_catalog_region_name_collision_and_coordinates(self):
        from eatlog_api.domains.ai.customer import store_reads as catalog
        stem = '도시' + self.public.hex[:7]
        for sid, lon in [(self.public, 128.001), (self.empty, 128.002)]:
            self.conn.execute("UPDATE stores SET address=%s, latitude=36, longitude=%s WHERE id=%s",
                              (stem + '시 중앙로', lon, sid))
        self.conn.execute("UPDATE stores SET name=%s WHERE id=%s", (stem + ' 식당', self.public))
        expected = {str(self.public), str(self.empty)}
        first = catalog.search_public_stores(stem)['stores']
        self.assertEqual({s['id'] for s in first}, expected)
        self.assertEqual(catalog.search_public_stores(stem)['stores'], first)
        near = catalog.discover_public_stores(StoreDiscoveryQuery(latitude=36,longitude=128))
        self.assertTrue(near['distance_order'])
        self.assertEqual([s['id'] for s in near['stores'] if s['id'] in expected],
                         [str(self.public),str(self.empty)])
        far = catalog.discover_public_stores(StoreDiscoveryQuery(latitude=36,longitude=129))
        self.assertFalse(expected.intersection(s['id'] for s in far['stores']))

    def test_catalog_price_matches_only_the_requested_food(self):
        from eatlog_api.domains.ai.customer import store_reads as catalog
        dish = self.public.hex[:10]
        self.conn.execute("UPDATE stores SET name=%s WHERE id=%s", ('가람'+dish,self.public))
        self.conn.execute("UPDATE menu_items SET name=%s,current_price=16000,is_best=true WHERE id=%s",
                          (dish,self.menu))
        for kind,price in [('food',9000),('drink',1500),('alcohol',2000)]:
            self.conn.execute("""INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active,menu_kind)
                                 VALUES (%s,%s,%s,%s,'KRW',true,%s)""",(uuid4(),self.public,kind,price,kind))
        self.assertEqual(catalog.search_public_menus_by_price(10000,True,dish)['stores'],[])
        self.assertEqual(catalog.search_public_menus_by_price(3000,True,store_id=self.public)['stores'],[])
        match = catalog.search_public_menus_by_price(16000,True,dish)['stores'][0]['menu']
        self.assertEqual([(m['name'],m['is_best']) for m in match],[(dish,True)])

    def test_shared_public_search_and_detail_visibility(self):
        self.assertEqual({x.id for x in discovery.search_stores('AI4 synthetic')}, {self.public,self.empty})
        self.assertEqual({x.id for x in discovery.discover_stores(StoreDiscoveryQuery(region='Test address'))}, {self.public,self.empty})
        self.assertIsNone(discovery.load_store_detail(self.private))
        self.assertIsNone(discovery.load_store_detail(self.inactive))
        self.assertIsNone(discovery.load_store_detail(uuid4()))
        detail = discovery.load_store_detail(self.public)
        self.assertEqual([(m.id,m.price,m.currency) for m in detail.menu], [(self.menu,Decimal('12500.00'),'KRW')])
        self.assertEqual([h.kind for h in detail.weekly_hours], ['open'])
        self.assertEqual([(e.service_date,e.is_closed) for e in detail.hours_exceptions],
                         [(self.closed_day,True),(self.open_day,False)])
        self.assertEqual(discovery.load_store_detail(self.empty).menu, [])
        self.assertEqual(discovery.load_store_detail(self.empty).weekly_hours, [])

    def test_customer_price_search_respects_exact_boundary_and_public_visibility(self):
        from eatlog_api.domains.ai.customer.store_reads import search_public_menus_by_price
        self.conn.execute("UPDATE menu_items SET current_price=10000 WHERE id=%s", (self.menu,))
        query = 'AI4 synthetic ' + self.public.hex[:8]
        inclusive = search_public_menus_by_price(10000, True, query)
        self.assertEqual([row['id'] for row in inclusive['stores']], [str(self.public)])
        self.assertEqual(inclusive['stores'][0]['menu'][0]['price'], '10000.00')
        self.assertEqual(search_public_menus_by_price(10000, False, query)['stores'], [])
        self.assertEqual(search_public_menus_by_price(9999, True, query)['stores'], [])

    def test_stage05_membership_read_is_explicitly_linked_and_store_scoped(self):
        customer_id, member_id, coupon_id = uuid4(), uuid4(), uuid4()
        self.conn.execute(
            "INSERT INTO store_customers(id,store_id,display_name,status) VALUES (%s,%s,'AI5 synthetic','active')",
            (customer_id, self.public),
        )
        self.conn.execute(
            """INSERT INTO store_memberships(id,store_id,store_customer_id,phone_lookup_hash,
                 registered_by_account_id) VALUES (%s,%s,%s,%s,%s)""",
            (member_id, self.public, customer_id, 'a' * 64, self.owner),
        )
        self.conn.execute(
            """INSERT INTO issued_coupons(id,store_id,membership_id,kind,name,discount_amount,minimum_payment_amount,status,issued_at,expires_at)
               VALUES (%s,%s,%s,'welcome_1000','가입 축하 쿠폰',1000,10000,'available',now(),now()+interval '30 days')""",
            (coupon_id, self.public, member_id),
        )
        result = harness.dispatch('store_selected_customer_membership',
                                  {'record_id': str(customer_id)}, self.owner, 'merchant', self.public)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['points_balance'], 0)
        self.assertEqual(result['available_coupon_count'], 1)
        self.assertEqual(len(result['coupons']), 1)
        self.assertNotIn('name', result)
        self.assertNotIn('phone', result)
        self.assertEqual(harness.dispatch('store_selected_customer_membership',
                         {'record_id': str(uuid4())}, self.owner, 'merchant', self.public)['status'], 'not_found')
        with self.assertRaises(HTTPException) as denied:
            harness.dispatch('store_selected_customer_membership', {'record_id': str(customer_id)},
                             self.other, 'merchant', self.public)
        self.assertEqual(denied.exception.status_code, 403)

    def test_shared_http_public_details(self):
        with TestClient(app) as client:
            self.assertEqual(len(client.get('/customer/discovery/stores',params={'region':'Test address'}).json()),2)
            response = client.get(f'/customer/stores/{self.public}')
            self.assertEqual(response.status_code,200)
            self.assertEqual([x['name'] for x in response.json()['menu']],['Visible dish'])
            self.assertEqual(response.json()['hours_exceptions'][0]['is_closed'],True)
            self.assertEqual(client.get(f'/customer/stores/{self.private}').status_code,404)
            self.assertEqual(client.get(f'/customer/stores/{self.inactive}').status_code,404)

    def test_ai4_visibility_reflects_current_publication_flag(self):
        # Synthetic flag changes are rolled back; this checks the read boundary,
        # not the separate owner-only publication workflow.
        query = 'AI4 synthetic ' + self.public.hex[:8]
        self.assertEqual(harness.dispatch('search_public_stores', {'query': query}, self.owner, 'customer')['shown'], 1)
        self.conn.execute('UPDATE stores SET is_published=false WHERE id=%s', (self.public,))
        self.assertEqual(harness.dispatch('search_public_stores', {'query': query}, self.owner, 'customer')['shown'], 0)
        self.assertEqual(harness.dispatch('get_public_store_detail', {'store_id': str(self.public)}, self.owner, 'customer')['status'], 'not_found')
        self.conn.execute('UPDATE stores SET is_published=true WHERE id=%s', (self.public,))
        self.assertEqual(harness.dispatch('get_public_store_detail', {'store_id': str(self.public)}, self.owner, 'customer')['status'], 'ok')

    def test_shared_merchant_permission_boundary(self):
        for account in (self.owner,self.granted):
            with self.subTest(account=account):
                result=store_settings.get_settings(self.public,{'id':account})
                self.assertEqual(result['store_id'],self.public)
                self.assertEqual(store_hours.get_hours(self.public,{'id':account})['periods'][0]['period_kind'],'open')
        for account,store in ((self.denied,self.public),(self.disabled,self.public),
                              (self.inactive_staff,self.public),(self.revoked,self.public),(self.other,self.public),
                              (self.owner,self.private)):
            with self.subTest(account=account,store=store), self.assertRaises(HTTPException) as cm:
                store_settings.get_settings(store,{'id':account})
            self.assertEqual(cm.exception.status_code,403)

    def test_ai_tools_use_verified_public_and_staff_services(self):
        result=harness.dispatch('get_public_store_detail',{'store_id':str(self.public)},self.owner,'customer')
        self.assertEqual(result['menu'][0]['name'],'Visible dish')
        self.assertEqual(result['menu'][0]['price'],'12500.00')
        self.assertEqual(result['hours_exceptions'][0]['is_closed'],True)
        self.assertEqual(harness.dispatch('get_public_store_detail',{'store_id':str(self.private)},self.owner,'customer')['status'],'not_found')
        self.assertEqual(harness.dispatch('get_public_store_detail',{'store_id':str(self.empty)},self.owner,'customer')['menu'],[])
        for account in (self.owner,self.granted):
            with self.subTest(account=account):
                operation=harness.dispatch('get_own_store_operations',{},account,'merchant',self.public)
                self.assertEqual(operation['status'],'ok')
                self.assertEqual(operation['weekly_hours'][0]['kind'],'open')
                self.assertEqual(operation['hours_exceptions'][0]['is_closed'],True)
                self.assertNotIn('note',str(operation))
                json.dumps(operation)
        for account, store in ((self.denied,self.public),(self.disabled,self.public),
                               (self.inactive_staff,self.public),(self.revoked,self.public),(self.other,self.public),
                               (self.owner,self.private)):
            with self.subTest(account=account,store=store),self.assertRaises(HTTPException) as cm:
                harness.dispatch('get_own_store_operations',{},account,'merchant',store)
            self.assertEqual(cm.exception.status_code,403)
        with self.assertRaises(ValueError):
            harness.dispatch('get_own_store_operations',{},self.owner,'customer')
        with self.assertRaises(ValueError):
            harness.dispatch('get_public_store_detail',{'store_id':str(self.public)},self.owner,'merchant',self.public)

    @openai_areas("settings")
    def test_authenticated_ai_chat_merchant_tool_and_revocation(self):
        token='synthetic-ai4-session'
        self.conn.execute('INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval \'1 hour\')',
                          (hashlib.sha256(token.encode()).hexdigest(),self.owner))
        calls=[]

        def fake_model(request):
            payload=json.loads(request.content)
            calls.append(payload)
            output=([{'type':'function_call','name':'get_own_store_operations','call_id':'settings','arguments':'{}'}]
                    if len(calls)==1 else [{'type':'message','content':[{'type':'output_text','text':'Verified synthetic store settings.'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})

        real_client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'synthetic-key','EATLOG_OPENAI_MODEL':'synthetic-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:real_client(transport=httpx.MockTransport(fake_model))):
            with TestClient(app) as client:
                body={'mode':'merchant','store_id':str(self.public),'message':'Tell me my store hours'}
                self.assertEqual(client.post('/ai/chat',json=body).status_code,401)
                client.cookies.set('eatlog_session',token)
                response=client.post('/ai/chat',json=body)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json()['tools_used'],['get_own_store_operations'])
                result=json.loads(calls[1]['input'][-1]['output'])
                self.assertEqual(result['weekly_hours'][0]['kind'],'open')
                self.assertNotIn('note',result['hours_exceptions'][0])
                self.conn.execute("UPDATE store_staff SET status='inactive' WHERE store_id=%s AND account_id=%s",(self.public,self.owner))
                self.assertEqual(client.post('/ai/chat',json=body).status_code,403)

    def booking_fixtures(self):
        policy, mine, other_booking, entry, other_entry = (uuid4() for _ in range(5))
        self.conn.execute("""INSERT INTO operating_policies
            (id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,
             booking_unit,slot_minutes,occupancy_minutes,no_show_grace_minutes,
             waitlist_call_grace_minutes,effective_from)
            VALUES (%s,%s,1,true,true,'immediate','table',30,60,15,10,now()-interval '1 day')""",
            (policy,self.public))
        for rid,account,status in ((mine,self.owner,'confirmed'),(other_booking,self.other,'cancelled')):
            self.conn.execute("""INSERT INTO reservations
                (id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,scheduled_end,status)
                VALUES (%s,%s,%s,%s,2,now()+interval '2 hours',now()+interval '3 hours',%s)""",
                (rid,self.public,account,policy,status))
        today=self.conn.execute('SELECT current_date').fetchone()['current_date']
        for eid,account,status,number,active in ((entry,self.owner,'waiting',1,True),
                                                 (other_entry,self.other,'call_expired',2,False)):
            self.conn.execute("""INSERT INTO waitlist_entries
                (id,store_id,requested_by_account_id,policy_id,service_date,queue_number,
                 party_size,status,is_active,registered_at)
                VALUES (%s,%s,%s,%s,%s,%s,2,%s,%s,now())""",
                (eid,self.public,account,policy,today,number,status,active))
        return mine, other_booking, entry, other_entry

    def test_ai5_customer_ownership_and_queue_status(self):
        mine,other_booking,entry,other_entry=self.booking_fixtures()
        self.assertEqual(harness.dispatch('my_reservations',{},self.owner,'customer')['reservations'][0]['reservation_id'],str(mine))
        self.assertEqual(harness.dispatch('my_reservation',{'record_id':str(mine)},self.owner,'customer')['reservation']['status'],'confirmed')
        self.assertEqual(harness.dispatch('my_reservation',{'record_id':str(other_booking)},self.owner,'customer')['status'],'not_found')
        self.assertEqual(harness.dispatch('my_reservations',{},self.granted,'customer')['status'],'no_results')
        own=harness.dispatch('my_waitlist_entry',{'record_id':str(entry)},self.owner,'customer')['entry']
        self.assertEqual((own['status'],own['position'],own['is_called']),("waiting",1,False))
        self.assertEqual(own['teams_ahead'], 0)
        self.assertGreaterEqual(own['wait_minutes'], 0)
        self.assertNotIn('waiting_team_count', own)
        filtered = harness.dispatch('my_waitlist', {'day':own['service_date'], 'status':'waiting'}, self.owner, 'customer')
        self.assertEqual([row['entry_id'] for row in filtered['entries']], [str(entry)])
        self.assertEqual(harness.dispatch('my_waitlist_entry',{'record_id':str(other_entry)},self.owner,'customer')['status'],'not_found')
        self.assertEqual(harness.dispatch('my_waitlist',{},self.granted,'customer')['status'],'no_results')
        with self.assertRaises(ValueError):
            harness.dispatch('my_reservations',{},self.owner,'merchant',self.public)
        with self.assertRaises(ValueError):
            harness.dispatch('my_reservations',{'account_id':str(self.other)},self.owner,'customer')

    def test_ai5_merchant_permissions_and_private_fields(self):
        mine,other_booking,entry,other_entry=self.booking_fixtures()
        for name in ('store_reservations','store_waitlist'):
            with self.subTest(name=name), self.assertRaises(HTTPException) as cm:
                harness.dispatch(name,{},self.granted,'merchant',self.public)
            self.assertEqual(cm.exception.status_code,403)
        self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                          (json.dumps({'stores.settings.read':True,'reservations.manage':True}),self.granted,self.public))
        for account in (self.owner,self.granted):
            for name,key in (('store_reservations','reservations'),('store_waitlist','entries')):
                with self.subTest(name=name,account=account):
                    result=harness.dispatch(name,{},account,'merchant',self.public)
                    self.assertEqual(len(result[key]),2)
                    self.assertEqual(result['source_limit'],200)
                    self.assertNotIn('contact',json.dumps(result))
                    self.assertNotIn('account_id',json.dumps(result))
        for account,store in ((self.disabled,self.public),(self.inactive_staff,self.public),
                              (self.revoked,self.public),(self.other,self.public),
                              (self.owner,self.private)):
            with self.subTest(account=account), self.assertRaises(HTTPException) as cm:
                harness.dispatch('store_waitlist',{},account,'merchant',store)
            self.assertEqual(cm.exception.status_code,403)
        with self.assertRaises(ValueError):
            harness.dispatch('store_waitlist',{'store_id':str(self.private)},self.owner,'merchant',self.public)

    def test_ai5_merchant_single_records_and_scoped_permissions(self):
        mine, _, entry, _ = self.booking_fixtures()
        foreign_policy, foreign_booking, foreign_entry = (uuid4() for _ in range(3))
        self.conn.execute("""INSERT INTO operating_policies
            (id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,
             booking_unit,slot_minutes,occupancy_minutes,no_show_grace_minutes,
             waitlist_call_grace_minutes,effective_from)
            VALUES (%s,%s,1,true,true,'immediate','table',30,60,15,10,now()-interval '1 day')""",
            (foreign_policy, self.private))
        self.conn.execute("""INSERT INTO reservations
            (id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status)
            VALUES (%s,%s,%s,2,now()+interval '2 hours',now()+interval '3 hours','confirmed')""",
            (foreign_booking, self.private, foreign_policy))
        self.conn.execute("""INSERT INTO waitlist_entries
            (id,store_id,policy_id,service_date,queue_number,party_size,status,registered_at)
            VALUES (%s,%s,%s,current_date,1,2,'waiting',now())""",
            (foreign_entry, self.private, foreign_policy))
        for name, record_id, key in (('store_reservation', mine, 'reservation'),
                                     ('store_waitlist_entry', entry, 'entry')):
            with self.subTest(name=name):
                result = harness.dispatch(name, {'record_id': str(record_id)}, self.owner,
                                          'merchant', self.public)
                self.assertEqual(result['status'], 'ok')
                self.assertEqual(result[key]['status'], 'confirmed' if key == 'reservation' else 'waiting')
                self.assertNotIn('account_id', json.dumps(result))
                self.assertNotIn('contact', json.dumps(result))
                self.assertEqual(harness.dispatch(name, {'record_id': str(uuid4())}, self.owner,
                                                  'merchant', self.public)['status'], 'not_found')
                foreign = foreign_booking if key == 'reservation' else foreign_entry
                self.assertEqual(harness.dispatch(name, {'record_id': str(foreign)}, self.owner,
                                                  'merchant', self.public)['status'], 'not_found')
                for account, store in ((self.granted, self.public), (self.disabled, self.public),
                                       (self.inactive_staff, self.public), (self.revoked, self.public),
                                       (self.owner, self.private)):
                    with self.assertRaises(HTTPException) as cm:
                        harness.dispatch(name, {'record_id': str(record_id)}, account, 'merchant', store)
                    self.assertEqual(cm.exception.status_code, 403)
                with self.assertRaises(ValueError):
                    harness.dispatch(name, {'record_id': str(record_id)}, self.owner, 'customer')
                with self.assertRaises(ValidationError):
                    harness.dispatch(name, {'record_id': 'invalid'}, self.owner, 'merchant', self.public)
                with self.assertRaises(ValidationError):
                    harness.dispatch(name, {'record_id': str(record_id), 'store_id': str(self.private)},
                                     self.owner, 'merchant', self.public)

        self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                          (json.dumps({'reservations.manage': True}), self.granted, self.public))
        self.assertEqual(harness.dispatch('store_reservation', {'record_id': str(mine)}, self.granted,
                                          'merchant', self.public)['status'], 'ok')
        self.conn.execute("UPDATE store_staff SET status='inactive' WHERE account_id=%s AND store_id=%s",
                          (self.granted, self.public))
        with self.assertRaises(HTTPException) as cm:
            harness.dispatch('store_waitlist_entry', {'record_id': str(entry)}, self.granted,
                             'merchant', self.public)
        self.assertEqual(cm.exception.status_code, 403)

    @openai_areas("booking")
    def test_ai5_single_record_function_call_uses_scoped_read(self):
        mine, _, _, _ = self.booking_fixtures()
        token = 'synthetic-single-booking-session'
        self.conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                          (hashlib.sha256(token.encode()).hexdigest(), self.owner))
        calls = []

        def fake_model(request):
            payload = json.loads(request.content)
            calls.append(payload)
            output = ([{'type': 'function_call', 'name': 'store_reservation', 'call_id': 'booking',
                        'arguments': json.dumps({'record_id': str(mine)})}]
                      if len(calls) == 1 else
                      [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Verified booking.'}]}])
            return httpx.Response(200, json={'status': 'completed', 'output': output})

        real_client = httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic-key', 'EATLOG_OPENAI_MODEL': 'synthetic-model'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(fake_model))):
            with TestClient(app) as client:
                client.cookies.set('eatlog_session', token)
                response = client.post('/ai/chat', json={'mode': 'merchant', 'store_id': str(self.public),
                                                          'message': 'Review the selected booking'})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['tools_used'], ['store_reservation'])
                result = json.loads(calls[1]['input'][-1]['output'])
                # The external model sees a per-request alias, not the real DB UUID.
                self.assertNotEqual(result['reservation']['reservation_id'], str(mine))
                self.assertEqual(result['reservation']['status'], 'confirmed')
                self.assertNotIn('contact', json.dumps(result))
                self.assertNotIn('account_id', json.dumps(result))

    def test_ai5_registered_customer_http_endpoints(self):
        mine,other_booking,entry,other_entry=self.booking_fixtures()
        token='synthetic-booking-session'
        self.conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                          (hashlib.sha256(token.encode()).hexdigest(),self.owner))
        with TestClient(app) as client:
            self.assertEqual(client.get('/customer/me/reservations').status_code,401)
            client.cookies.set('eatlog_session',token)
            self.assertEqual(client.get('/customer/me/reservations').status_code,200)
            self.assertEqual(client.get(f'/customer/me/reservations/{mine}').json()['status'],'confirmed')
            self.assertEqual(client.get(f'/customer/me/reservations/{other_booking}').status_code,404)
            self.assertEqual(client.get('/customer/me/waitlist').status_code,200)
            self.assertEqual(client.get(f'/customer/me/waitlist/{entry}').json()['status'],'waiting')
            self.assertEqual(client.get(f'/customer/me/waitlist/{other_entry}').status_code,404)
            self.assertEqual(client.get(f'/stores/{self.public}/reservations').status_code,200)
            self.assertEqual(client.get(f'/stores/{self.public}/waitlist').status_code,200)
            self.assertEqual(client.get(f'/stores/{self.private}/waitlist').status_code,403)

    def test_ai5_public_reservation_floor_plan_is_a_snapshot(self):
        self.booking_fixtures()
        start=datetime.combine(datetime.now(ZoneInfo('Asia/Seoul')).date()+timedelta(days=3),time(12),ZoneInfo('Asia/Seoul'))
        if start.weekday()!=0:
            self.conn.execute("INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight) VALUES (%s,%s,%s,'open','10:00','22:00',false)",
                              (uuid4(),self.public,start.weekday()))
        plan,table=uuid4(),uuid4()
        self.conn.execute("""INSERT INTO floor_plan_versions
            (id,store_id,version,status,canvas_width,canvas_height,effective_from)
            VALUES (%s,%s,1,'published',800,600,now()-interval '1 day')""",(plan,self.public))
        self.conn.execute("""INSERT INTO seating_resources
            (id,store_id,resource_kind,label,min_capacity,max_capacity)
            VALUES (%s,%s,'table','Synthetic table',1,4)""",(table,self.public))
        self.conn.execute("""INSERT INTO floor_plan_placements
            (id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
            VALUES (%s,%s,%s,%s,0,0,100,100,0,'rectangle')""",(uuid4(),self.public,plan,table))
        args={'store_id':str(self.public),'scheduled_start':start.isoformat(),'party_size':2}
        available=harness.dispatch('reservation_floor_plan',args,self.owner,'customer')
        self.assertTrue(available['availability_is_snapshot'])
        self.assertEqual([(x['table_id'],x['is_available']) for x in available['tables']],[(str(table),True)])
        with TestClient(app) as client:
            response=client.get(f'/customer/stores/{self.public}/reservation-floor-plan',
                                params={'scheduled_start':start.isoformat(),'party_size':2})
            self.assertEqual(response.status_code,200,response.text)
            direct = response.json()
            self.assertTrue(direct['tables'][0]['is_available'])
            for dimension in ('canvas_width', 'canvas_height'):
                self.assertEqual(available[dimension], direct[dimension])
            for item, placement in zip(available['tables'], direct['tables'], strict=True):
                for field in ('table_id', 'label', 'x', 'y', 'width', 'height', 'rotation', 'shape_code', 'max_capacity', 'is_available'):
                    self.assertEqual(item[field], placement[field])
            self.assertEqual(client.get(f'/customer/stores/{self.private}/reservation-floor-plan',
                                        params={'scheduled_start':start.isoformat(),'party_size':2}).status_code,404)
        self.conn.execute("""INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
            VALUES (%s,%s,%s,%s,%s,'synthetic test')""",
            (uuid4(),self.public,table,start,start+timedelta(hours=1)))
        blocked=harness.dispatch('reservation_floor_plan',args,self.owner,'customer')
        self.assertFalse(blocked['tables'][0]['is_available'])
        with self.assertRaises(ValidationError):
            harness.dispatch('reservation_floor_plan',{**args,'party_size':0},self.owner,'customer')
        with self.assertRaises(ValidationError):
            harness.dispatch('reservation_floor_plan',{**args,'account_id':str(self.other)},self.owner,'customer')
        self.assertEqual(harness.dispatch('reservation_floor_plan',{**args,'store_id':str(self.private)},self.owner,'customer')['status'],'not_found')

    def test_ai5_substitute_model_chains_customer_reads(self):
        self.booking_fixtures()
        calls=[]

        def fake_model(request):
            calls.append(json.loads(request.content))
            if len(calls)==1:
                output=[{'type':'function_call','name':'my_reservations','call_id':'r','arguments':'{}'}]
            elif len(calls)==2:
                output=[{'type':'function_call','name':'my_waitlist','call_id':'w','arguments':'{}'}]
            else:
                output=[{'type':'message','content':[{'type':'output_text','text':'Verified booking and queue facts.'}]}]
            return httpx.Response(200,json={'status':'completed','output':output})

        real_client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'synthetic-key','EATLOG_OPENAI_MODEL':'synthetic-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:real_client(transport=httpx.MockTransport(fake_model))):
            response=agent.respond('My reservations and waitlist',[],'customer',self.owner)
        self.assertEqual(response['tools_used'],['my_reservations','my_waitlist'])
        self.assertEqual(json.loads(calls[1]['input'][-1]['output'])['reservations'][0]['status'],'confirmed')
        self.assertEqual(json.loads(calls[2]['input'][-1]['output'])['entries'][0]['status'],'waiting')
        self.assertFalse(response['history_used'])

    def test_ai5_reads_persisted_status_without_inventing_transitions(self):
        mine,_,entry,_=self.booking_fixtures()
        for status in ('confirmed','grace_expired','cancelled','admitted','no_show'):
            with self.subTest(reservation=status):
                self.conn.execute('UPDATE reservations SET status=%s WHERE id=%s',(status,mine))
                self.assertEqual(harness.dispatch('my_reservation',{'record_id':str(mine)},self.owner,'customer')['reservation']['status'],status)
        self.conn.execute("UPDATE waitlist_entries SET status='called',called_at=now() WHERE id=%s",(entry,))
        called=harness.dispatch('my_waitlist_entry',{'record_id':str(entry)},self.owner,'customer')['entry']
        self.assertEqual(called['status'],'called')
        self.assertTrue(called['is_called'])
        self.conn.execute("UPDATE waitlist_entries SET status='call_expired',is_active=false WHERE id=%s",(entry,))
        expired=harness.dispatch('my_waitlist_entry',{'record_id':str(entry)},self.owner,'customer')['entry']
        self.assertEqual(expired['status'],'call_expired')
        self.assertFalse(expired['is_called'])
        for status in ('cancelled','admitted','no_show'):
            with self.subTest(waitlist=status):
                self.conn.execute('UPDATE waitlist_entries SET status=%s WHERE id=%s',(status,entry))
                self.assertEqual(harness.dispatch('my_waitlist_entry',{'record_id':str(entry)},self.owner,'customer')['entry']['status'],status)

    def ai6_visit_fixtures(self):
        visit, anonymous, customer, companion, owner_member, companion_member = (uuid4() for _ in range(6))
        self.conn.execute("""INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
            VALUES (%s,%s,2,'walk_in',now(),'arrived'),(%s,%s,1,'walk_in',now(),'arrived')""",
            (visit, self.public, anonymous, self.public))
        for cid, account, name in ((customer, self.owner, 'Synthetic owner'),
                                    (companion, self.other, 'Synthetic companion')):
            self.conn.execute("""INSERT INTO store_customers(id,store_id,current_account_id,display_name,status)
                VALUES (%s,%s,%s,%s,'active')""", (cid, self.public, account, name))
        for member, cid, account, role in ((owner_member, customer, self.owner, 'primary'),
                                           (companion_member, companion, self.other, 'companion')):
            self.conn.execute("""INSERT INTO visit_customers
                (id,store_id,visit_id,store_customer_id,party_role,confirmed_by_account_id,
                 account_id_at_confirmation,confirmed_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,now())""",
                (member, self.public, visit, cid, role, self.owner, account))
        order = uuid4()
        self.conn.execute("""INSERT INTO sales_orders
            (id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
            VALUES (%s,%s,%s,'virtual_pos',now(),'paid','KRW',10000,0,10000)""",
            (order, self.public, visit))
        for amount, member in ((1000, owner_member), (3000, companion_member), (6000, None)):
            payment = uuid4()
            self.conn.execute("""INSERT INTO payments
                (id,store_id,order_id,amount,currency,method_code,status,paid_at)
                VALUES (%s,%s,%s,%s,'KRW','cash','paid',now())""",
                (payment, self.public, order, amount))
            if member:
                self.conn.execute("""INSERT INTO payment_customer_attributions
                    (payment_id,order_id,store_id,visit_id,visit_customer_id,confirmed_by_account_id,confirmed_at)
                    VALUES (%s,%s,%s,%s,%s,%s,now())""",
                    (payment, order, self.public, visit, member, self.owner))
        return visit, anonymous, customer, companion

    def test_ai6_customer_personal_visit_attribution(self):
        visit, anonymous, _, _ = self.ai6_visit_fixtures()
        own = harness.dispatch('my_visits', {}, self.owner, 'customer')
        self.assertEqual(len(own['visits']), 1)
        self.assertEqual(own['visits'][0]['visit_id'], str(visit))
        self.assertEqual(own['visits'][0]['personal_payments'], [{'currency': 'KRW', 'amount': '1000.00'}])
        visit_day = datetime.fromisoformat(own['visits'][0]['visited_at']).astimezone(ZoneInfo('Asia/Seoul')).date()
        self.assertEqual(harness.dispatch('my_visits', {'day':visit_day.isoformat()}, self.owner, 'customer')['visits'], own['visits'])
        self.assertEqual(harness.dispatch('my_visits', {'day':(visit_day + timedelta(days=1)).isoformat()}, self.owner, 'customer')['visits'], [])
        self.assertNotIn('status', own['visits'][0])  # Shared C08 history does not return visit status.
        self.assertEqual(harness.dispatch('my_visit', {'record_id': str(visit)}, self.owner,
                                          'customer')['visit']['visit_id'], str(visit))
        self.assertEqual(harness.dispatch('my_visit', {'record_id': str(anonymous)}, self.owner,
                                          'customer')['status'], 'not_found')
        self.assertEqual(harness.dispatch('my_visits', {}, self.granted, 'customer')['status'], 'no_results')
        self.assertEqual(harness.dispatch('my_visits', {}, self.other, 'customer')['visits'][0]
                         ['personal_payments'][0]['amount'], '3000.00')
        with self.assertRaises(ValidationError):
            harness.dispatch('my_visit', {'record_id': str(visit), 'account_id': str(self.other)},
                             self.owner, 'customer')
        with self.assertRaises(ValueError):
            harness.dispatch('store_customers', {}, self.owner, 'customer')

    def test_personal_inbox_filters_use_store_midnight_and_keep_account_total(self):
        matches = uuid4()
        # 15:00 UTC is midnight at the fixture's Seoul store.
        for nid, actor, clock in [(matches, self.owner, '2026-12-08 15:00+00'),
                                  (uuid4(), self.owner, '2026-12-08 14:59+00'),
                                  (uuid4(), self.other, '2026-12-08 15:00+00')]:
            self.conn.execute("""INSERT INTO notifications(id,account_id,store_id,source_type,source_id,event_type,created_at)
                VALUES (%s,%s,%s,'waitlist',%s,'waitlist_called',%s)""", (nid,actor,self.public,uuid4(),clock))
        reply = harness.dispatch('my_notifications', {'day':'2026-12-09','unread_only':True}, self.owner, 'customer')
        self.assertEqual([item['id'] for item in reply['notifications']], [str(matches)])
        self.assertEqual(reply['unread_count'], 2)

    def test_ai6_empty_reads_do_not_invent_visits_or_spend(self):
        self.assertEqual(harness.dispatch('my_visits', {}, self.owner, 'customer')['status'], 'no_results')
        self.assertEqual(harness.dispatch('store_visits', {}, self.owner, 'merchant', self.public)['status'], 'no_results')
        self.assertEqual(harness.dispatch('store_customers', {}, self.owner, 'merchant', self.public)['status'], 'no_results')
        self.assertEqual(harness.dispatch('store_visit', {'record_id': str(uuid4())}, self.owner,
                                          'merchant', self.public)['status'], 'not_found')
        visit, customer, member = (uuid4() for _ in range(3))
        self.conn.execute("""INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
            VALUES (%s,%s,1,'walk_in',now(),'arrived')""", (visit, self.public))
        self.conn.execute("""INSERT INTO store_customers(id,store_id,current_account_id,status)
            VALUES (%s,%s,%s,'active')""", (customer, self.public, self.owner))
        self.conn.execute("""INSERT INTO visit_customers
            (id,store_id,visit_id,store_customer_id,party_role,confirmed_by_account_id,
             account_id_at_confirmation,confirmed_at)
            VALUES (%s,%s,%s,%s,'primary',%s,%s,now())""",
            (member, self.public, visit, customer, self.owner, self.owner))
        self.assertEqual(harness.dispatch('my_visits', {}, self.owner, 'customer')['visits'][0]
                         ['personal_payments'], [])  # No attribution means unknown spend, not zero.

    def test_ai6_merchant_scoped_visits_and_crm_minimization(self):
        visit, anonymous, customer, companion = self.ai6_visit_fixtures()
        listing = harness.dispatch('store_visits', {}, self.owner, 'merchant', self.public)
        self.assertEqual({row['visit_id'] for row in listing['visits']}, {str(visit), str(anonymous)})
        detail = harness.dispatch('store_visit', {'record_id': str(visit)}, self.owner,
                                  'merchant', self.public)
        self.assertEqual(detail['confirmed_customer_count'], 2)
        customers = harness.dispatch('store_customers', {}, self.owner, 'merchant', self.public)
        self.assertEqual(len(customers['customers']), 2)
        customer_detail = harness.dispatch('store_customer', {'record_id': str(customer)},
                                           self.owner, 'merchant', self.public)
        self.assertEqual(customer_detail['customer']['visit_count'], 1)
        for result in (listing, detail, customers, customer_detail):
            payload = json.dumps(result)
            for forbidden in ('Synthetic owner', 'Synthetic companion', 'account_id',
                              'display_name', 'personal_payments', 'payment_totals', 'notes'):
                self.assertNotIn(forbidden, payload)
        self.assertEqual(harness.dispatch('store_customer', {'record_id': str(uuid4())},
                                          self.owner, 'merchant', self.public)['status'], 'not_found')
        for name, args in (('store_visits', {}), ('store_visit', {'record_id': str(visit)}),
                           ('store_customers', {}), ('store_customer', {'record_id': str(customer)})):
            for account, store in ((self.denied, self.public), (self.disabled, self.public),
                                   (self.inactive_staff, self.public), (self.revoked, self.public),
                                   (self.owner, self.private)):
                with self.assertRaises(HTTPException) as cm:
                    harness.dispatch(name, args, account, 'merchant', store)
                self.assertEqual(cm.exception.status_code, 403)
            with self.assertRaises(ValueError):
                harness.dispatch(name, args, self.owner, 'customer')
        self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                          (json.dumps({'visits.read': True, 'crm.customers.read': True}), self.granted, self.public))
        self.assertEqual(harness.dispatch('store_visit', {'record_id': str(visit)}, self.granted,
                                          'merchant', self.public)['status'], 'ok')
        self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                          (json.dumps({'visits.read': True}), self.granted, self.public))
        self.assertEqual(harness.dispatch('store_visits', {}, self.granted, 'merchant', self.public)['status'], 'ok')
        with self.assertRaises(HTTPException):
            harness.dispatch('store_visit', {'record_id': str(visit)}, self.granted, 'merchant', self.public)
        self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                          (json.dumps({'crm.customers.read': True}), self.granted, self.public))
        self.assertEqual(harness.dispatch('store_customers', {}, self.granted, 'merchant', self.public)['status'], 'ok')
        with self.assertRaises(HTTPException):
            harness.dispatch('store_visits', {}, self.granted, 'merchant', self.public)
        self.conn.execute("UPDATE store_staff SET status='inactive' WHERE account_id=%s AND store_id=%s",
                          (self.granted, self.public))
        with self.assertRaises(HTTPException):
            harness.dispatch('store_customers', {}, self.granted, 'merchant', self.public)

    def test_ai6_substitute_model_receives_only_personal_payment(self):
        self.ai6_visit_fixtures()
        calls = []

        def fake_model(request):
            calls.append(json.loads(request.content))
            output = ([{'type': 'function_call', 'name': 'my_visits', 'call_id': 'visits',
                        'arguments': '{}'}] if len(calls) == 1 else
                      [{'type': 'message', 'content': [{'type': 'output_text',
                                                         'text': 'Confirmed personal amount: 1,000 KRW.'}]}])
            return httpx.Response(200, json={'status': 'completed', 'output': output})

        real_client = httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic-key', 'EATLOG_OPENAI_MODEL': 'synthetic-model'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(fake_model))):
            result = agent.respond('Show my confirmed visits and personal payment', [], 'customer', self.owner)
        self.assertEqual(result['tools_used'], ['my_visits'])
        payload = json.dumps(calls[1]['input'][-1]['output'])
        self.assertIn('1000.00', payload)
        self.assertNotIn('3000.00', payload)
        self.assertNotIn('6000.00', payload)
        self.assertNotIn('10000.00', payload)
        self.assertNotIn('Synthetic owner', payload)

    def test_ai6_merchant_attributed_payments_require_both_permissions(self):
        _, _, customer, companion = self.ai6_visit_fixtures()
        name = 'store_customer_attributed_payments'
        args = {'record_id': str(customer)}
        self.assertEqual(harness.registry('merchant')[name]['permissions'],
                         ('crm.customers.read', 'pos.manage'))
        with self.assertRaises(ValueError):
            harness.dispatch(name, args, self.owner, 'customer')
        with self.assertRaises(ValidationError):
            harness.dispatch(name, {**args, 'store_id': str(self.private)},
                             self.owner, 'merchant', self.public)
        self.assertEqual(harness.dispatch(name, args, self.owner, 'merchant', self.public)
                         ['personal_payment_totals_by_currency'],
                         [{'currency': 'KRW', 'amount': '1000.00'}])
        other = harness.dispatch(name, {'record_id': str(companion)}, self.owner,
                                 'merchant', self.public)
        self.assertEqual(other['personal_payment_totals_by_currency'],
                         [{'currency': 'KRW', 'amount': '3000.00'}])
        self.assertEqual(harness.dispatch(name, {'record_id': str(uuid4())}, self.owner,
                                          'merchant', self.public)['status'], 'not_found')
        for permissions in ({'crm.customers.read': True}, {'pos.manage': True}, {}):
            self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                              (json.dumps(permissions), self.granted, self.public))
            with self.assertRaises(HTTPException) as cm:
                harness.dispatch(name, args, self.granted, 'merchant', self.public)
            self.assertEqual(cm.exception.status_code, 403)
        self.conn.execute('UPDATE store_staff SET permissions=%s WHERE account_id=%s AND store_id=%s',
                          (json.dumps({'crm.customers.read': True, 'pos.manage': True}), self.granted, self.public))
        result = harness.dispatch(name, args, self.granted, 'merchant', self.public)
        self.assertEqual(result['attribution_status'], 'recorded')
        self.assertEqual(result['personal_payment_totals_by_currency'][0]['amount'], '1000.00')
        for field in ('Synthetic owner', 'Synthetic companion', 'account_id', 'display_name',
                      'phone', 'notes', 'order_id', 'payment_id', '6000.00', '10000.00'):
            self.assertNotIn(field, json.dumps(result))
        for account, store in ((self.disabled, self.public), (self.inactive_staff, self.public),
                               (self.revoked, self.public), (self.owner, self.private)):
            with self.assertRaises(HTTPException) as cm:
                harness.dispatch(name, args, account, 'merchant', store)
            self.assertEqual(cm.exception.status_code, 403)

    def test_ai6_payment_permission_rechecked_at_lookup_and_empty_attribution(self):
        _, _, customer, _ = self.ai6_visit_fixtures()
        name = 'store_customer_attributed_payments'
        args = {'record_id': str(customer)}
        # The shared CRM lookup performs its own authorization. Simulate a
        # membership change just before that lookup, on the isolated test conn.
        from eatlog_api.domains import store_crm
        original = store_crm.get_customer

        def revoke_then_read(store_id, record_id, account):
            self.conn.execute('UPDATE store_staff SET status=%s WHERE store_id=%s AND account_id=%s',
                              ('inactive', store_id, account['id']))
            return original(store_id, record_id, account)

        with patch.object(store_crm, 'get_customer', side_effect=revoke_then_read):
            with self.assertRaises(HTTPException) as cm:
                harness.dispatch(name, args, self.owner, 'merchant', self.public)
        self.assertEqual(cm.exception.status_code, 403)
        self.conn.execute('UPDATE store_staff SET status=%s WHERE store_id=%s AND account_id=%s',
                          ('active', self.public, self.owner))
        self.conn.execute('DELETE FROM payment_customer_attributions WHERE store_id=%s', (self.public,))
        result = harness.dispatch(name, args, self.owner, 'merchant', self.public)
        self.assertEqual(result['attribution_status'], 'no_records')
        self.assertEqual(result['personal_payment_totals_by_currency'], [])

    def test_ai6_payment_split_and_currency_totals(self):
        visit, _, customer, _ = self.ai6_visit_fixtures()
        member = self.conn.execute('SELECT id FROM visit_customers WHERE visit_id=%s AND store_customer_id=%s',
                                   (visit, customer)).fetchone()['id']
        for currency, amount in (('KRW', '500.00'), ('USD', '2.00')):
            order, payment = uuid4(), uuid4()
            self.conn.execute("""INSERT INTO sales_orders
                (id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
                VALUES (%s,%s,%s,'virtual_pos',now(),'paid',%s,%s,0,%s)""",
                (order, self.public, visit, currency, amount, amount))
            self.conn.execute("""INSERT INTO payments
                (id,store_id,order_id,amount,currency,method_code,status,paid_at)
                VALUES (%s,%s,%s,%s,%s,'cash','paid',now())""",
                (payment, self.public, order, amount, currency))
            self.conn.execute("""INSERT INTO payment_customer_attributions
                (payment_id,order_id,store_id,visit_id,visit_customer_id,confirmed_by_account_id,confirmed_at)
                VALUES (%s,%s,%s,%s,%s,%s,now())""",
                (payment, order, self.public, visit, member, self.owner))
        rows = harness.dispatch('store_customer_attributed_payments',
                                {'record_id': str(customer)}, self.owner, 'merchant', self.public)
        self.assertEqual(rows['personal_payment_totals_by_currency'],
                         [{'currency': 'KRW', 'amount': '1500.00'},
                          {'currency': 'USD', 'amount': '2.00'}])

    @openai_areas("crm")
    def test_ai6_payment_tool_model_receives_only_attributed_totals(self):
        _, _, customer, _ = self.ai6_visit_fixtures()
        requests = []

        def fake_model(request):
            requests.append(json.loads(request.content))
            output = ([{'type': 'function_call', 'name': 'store_customer_attributed_payments',
                        'call_id': 'amount', 'arguments': json.dumps({'record_id': str(customer)})}]
                      if len(requests) == 1 else
                      [{'type': 'message', 'content': [{'type': 'output_text',
                                                      'text': '명시적으로 귀속된 결제액은 1,000원입니다.'}]}])
            return httpx.Response(200, json={'status': 'completed', 'output': output})

        real_client = httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic-key', 'EATLOG_OPENAI_MODEL': 'synthetic-model'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(fake_model))):
            response = agent.respond('고객의 개인 귀속 결제액', [], 'merchant', self.owner, self.public)
        self.assertEqual(response['tools_used'], ['store_customer_attributed_payments'])
        payload = json.dumps(requests[1]['input'][-1]['output'])
        self.assertIn('1000.00', payload)
        for forbidden in ('3000.00', '6000.00', '10000.00', 'Synthetic owner',
                          'Synthetic companion', 'account_id', 'payment_id'):
            self.assertNotIn(forbidden, payload)

    def test_ai8_cookie_account_store_switch_revocation_and_history_boundary(self):
        token_a, token_b = 'synthetic-session-a', 'synthetic-session-b'
        for token, account in ((token_a, self.owner), (token_b, self.other)):
            self.conn.execute('INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval \'1 hour\')',
                              (auth.digest(token), account))
        requests = []

        def fake_model(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={'status': 'completed', 'output': [
                {'type': 'message', 'content': [{'type': 'output_text', 'text': '확인 가능한 자료를 조회해 주세요.'}]}]})

        real_client = httpx.Client
        with TestClient(app) as client, patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic-key',
                'EATLOG_OPENAI_MODEL': 'synthetic-model'}), patch.object(agent.httpx, 'Client',
                side_effect=lambda **kw: real_client(transport=httpx.MockTransport(fake_model))):
            self.assertEqual(client.post('/ai/chat', json={'mode': 'customer', 'message': '안녕'}).status_code, 401)
            client.cookies.set(auth.COOKIE, token_a)
            self.assertEqual(client.post('/ai/chat', json={'mode': 'customer', 'message': '내 방문'}).status_code, 200)
            client.cookies.set(auth.COOKIE, token_b)
            answer = client.post('/ai/chat', json={'mode': 'customer', 'message': '그거 다시 알려줘',
                'history': [{'role': 'assistant', 'content': '다른 계정의 민감한 이전 답변'}]})
            self.assertEqual(answer.status_code, 200)
            self.assertFalse(answer.json()['history_used'])
            self.assertNotIn('다른 계정의 민감한 이전 답변', json.dumps(requests[-1], ensure_ascii=False))
            self.assertEqual(client.post('/ai/chat', json={'mode': 'merchant', 'store_id': str(self.public),
                'message': '매장 자료'}).status_code, 403)
            self.assertEqual(client.post('/ai/chat', json={'mode': 'merchant', 'store_id': str(self.private),
                'message': '내 매장'}).status_code, 200)
            client.cookies.set(auth.COOKIE, token_a)
            self.assertEqual(client.post('/ai/chat', json={'mode': 'merchant', 'store_id': str(self.public),
                'message': '내 매장'}).status_code, 200)
            self.conn.execute('UPDATE store_staff SET ended_at=now() WHERE account_id=%s AND store_id=%s',
                              (self.owner, self.public))
            count = len(requests)
            self.assertEqual(client.post('/ai/chat', json={'mode': 'merchant', 'store_id': str(self.public),
                'message': '방금 답변 다시'}).status_code, 403)
            self.assertEqual(len(requests), count)
            client.cookies.set(auth.COOKIE, token_b)
            self.conn.execute('UPDATE auth_sessions SET expires_at=now()-interval \'1 second\' WHERE token_hash=%s',
                              (auth.digest(token_b),))
            self.assertEqual(client.post('/ai/chat', json={'mode': 'customer', 'message': '안녕'}).status_code, 401)
            client.cookies.set(auth.COOKIE, token_a)
            self.assertEqual(client.post('/auth/logout').status_code, 204)
            client.cookies.set(auth.COOKIE, token_a)
            self.assertEqual(client.post('/ai/chat', json={'mode': 'customer', 'message': '안녕'}).status_code, 401)

    @openai_areas("visits", "crm")
    def test_ai8_multi_tool_sequence_and_fresh_reads(self):
        visit, _, customer, _ = self.ai6_visit_fixtures()
        requests = []

        def fake_model(request):
            requests.append(json.loads(request.content))
            if len(requests) == 1:
                output = [{'type': 'function_call', 'name': 'store_visits', 'call_id': 'v', 'arguments': '{}'},
                          {'type': 'function_call', 'name': 'store_customers', 'call_id': 'c', 'arguments': '{}'}]
            elif len(requests) == 2:
                output = [{'type': 'function_call', 'name': 'store_customer_attributed_payments',
                           'call_id': 'p', 'arguments': json.dumps({'record_id': str(customer)})}]
            else:
                output = [{'type': 'message', 'content': [{'type': 'output_text',
                                                          'text': '방문과 고객별 귀속 결제를 구분했습니다.'}]}]
            return httpx.Response(200, json={'status': 'completed', 'output': output})

        real_client = httpx.Client
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic-key', 'EATLOG_OPENAI_MODEL': 'synthetic-model'}), \
             patch.object(agent.httpx, 'Client', side_effect=lambda **kw: real_client(transport=httpx.MockTransport(fake_model))):
            result = agent.respond('방문과 고객별 결제 자료를 같이 확인해 줘', [], 'merchant', self.owner, self.public)
        self.assertEqual(result['tools_used'], ['store_visits', 'store_customers',
                                               'store_customer_attributed_payments'])
        self.assertIn('1000.00', requests[2]['input'][-1]['output'])
        for payload in requests:
            self.assertNotIn('Synthetic companion', json.dumps(payload))
        first = harness.dispatch('store_visits', {}, self.owner, 'merchant', self.public)['shown']
        fresh = uuid4()
        self.conn.execute("""INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
            VALUES (%s,%s,1,'walk_in',now()+interval '1 second','arrived')""", (fresh, self.public))
        updated = harness.dispatch('store_visits', {}, self.owner, 'merchant', self.public)
        self.assertEqual(updated['shown'], first + 1)
        self.assertIn(str(fresh), [row['visit_id'] for row in updated['visits']])


class IsolatedMembershipRace(unittest.TestCase):
    def test_payment_read_blocks_concurrent_revoke_until_lookup_finishes(self):
        dsn = os.environ.get('EATLOG_TEST_DATABASE_URL')
        if not dsn:
            raise unittest.SkipTest('EATLOG_TEST_DATABASE_URL is required')
        details = conninfo_to_dict(dsn)
        if details.get('host') not in {'localhost', '127.0.0.1', '::1'} or not details.get('dbname', '').endswith('_test'):
            raise RuntimeError('Refusing fixture writes outside a loopback *_test database')
        store_id, account_id, customer_id, staff_id = (uuid4() for _ in range(4))
        with psycopg.connect(dsn, row_factory=dict_row) as conn:
            self.assertEqual(conn.execute('SELECT current_database() AS name').fetchone()['name'], details['dbname'])
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Synthetic race store','Test address','Asia/Seoul','active')", (store_id,))
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Synthetic race account')", (account_id,))
            conn.execute("""INSERT INTO store_staff(id,store_id,account_id,role_code,permissions,status)
                VALUES (%s,%s,%s,'staff',%s,'active')""",
                (staff_id, store_id, account_id, json.dumps({'crm.customers.read': True, 'pos.manage': True})))
            conn.execute("INSERT INTO store_customers(id,store_id,status) VALUES (%s,%s,'active')",
                         (customer_id, store_id))
        # This fixture must be committed so a second PostgreSQL connection can
        # genuinely attempt a concurrent revoke. Always delete it in finally.
        from eatlog_api.domains import store_crm
        from eatlog_api.domains.ai.merchant import crm_reads
        original = store_crm.get_customer
        blocked = []

        def revoke():
            try:
                with psycopg.connect(dsn, connect_timeout=5) as conn:
                    conn.execute("SET LOCAL lock_timeout = '250ms'")
                    conn.execute("UPDATE store_staff SET status='inactive' WHERE id=%s", (staff_id,))
            except LockNotAvailable:
                return True
            return False

        def read_during_revoke(store, customer, account):
            with ThreadPoolExecutor(max_workers=1) as executor:
                blocked.append(executor.submit(revoke).result(timeout=5))
            return original(store, customer, account)

        try:
            with patch.object(auth, 'connection', side_effect=lambda: psycopg.connect(dsn, row_factory=dict_row)), \
                 patch.object(store_crm, 'get_customer', side_effect=read_during_revoke):
                result = crm_reads.store_customer_attributed_payments(account_id, store_id, customer_id)
                self.assertEqual(result['attribution_status'], 'no_records')
                self.assertEqual(blocked, [True])
                with psycopg.connect(dsn) as conn:
                    conn.execute("UPDATE store_staff SET status='inactive' WHERE id=%s", (staff_id,))
                with self.assertRaises(HTTPException) as denied:
                    crm_reads.store_customer_attributed_payments(account_id, store_id, customer_id)
                self.assertEqual(denied.exception.status_code, 403)
        finally:
            with psycopg.connect(dsn) as conn:
                conn.execute('DELETE FROM store_customers WHERE id=%s', (customer_id,))
                conn.execute('DELETE FROM store_staff WHERE id=%s', (staff_id,))
                conn.execute('DELETE FROM accounts WHERE id=%s', (account_id,))
                conn.execute('DELETE FROM stores WHERE id=%s', (store_id,))


if __name__ == '__main__':
    unittest.main()
