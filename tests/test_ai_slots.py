import unittest
from itertools import product
from uuid import uuid4
from eatlog_api.domains.ai import slots, harness, write_preview, presentation, staff_customer_forms


class SlotTests(unittest.TestCase):
    def test_registry_coverage(self):
        for mode, n, actions in [('customer',23,9),('merchant',45,50)]:
            tools=harness.definitions(mode,include_navigation=False)
            if mode == 'merchant':
                roster = next(t for t in tools if t['name'] == 'store_staff_summary')
                self.assertIs(roster['parameters']['properties']['show_roster']['default'], False)
            self.assertEqual(sum(bool(slots.contract(t['parameters'],{})) for t in tools),n)
            for t in tools:
                turn=slots.Turn([])
                turn.bind(t['name'],{},t['parameters'])
                self.assertEqual(set(turn.current['missing']),set(t['parameters'].get('required',[])))
            schema=write_preview.definition(mode,include_records=True)['parameters']
            mapping=schema['properties']['request']['discriminator']['mapping']
            self.assertEqual(len(mapping),actions)
            self.assertEqual("call_reservation" in mapping, mode == "merchant")
            if mode == "merchant":
                self.assertNotIn("call_waitlist", mapping)
                self.assertNotIn("recall_waitlist", mapping)
            for action in mapping:
                turn=slots.Turn([])
                turn.bind(slots.PREVIEW,{'request':{'action':action}},schema)
                self.assertEqual(turn.current['action'],action)
                if action == "call_reservation":
                    self.assertEqual(turn.current["missing"],["request.reservation_id"])
                elif action in ("publish_policy","update_settings"):
                    self.assertEqual(turn.current["missing"],["request.changes"])
                else:
                    self.assertTrue(turn.current['missing'],action)
        for form in (staff_customer_forms.ReviewForm,staff_customer_forms.PhoneForm):
            self.assertTrue(slots.contract(form.model_json_schema(),{}))

    def test_all_combinations(self):
        for flags in product([False, True],repeat=3):
            message=' '.join(x for x,flag in zip(['2027-02-08','두 명','오후 7시'],flags) if flag)
            state=slots.booking(message,[],'A','Asia/Seoul')
            view=dict(service_date='2027-02-08',party_size=2,requested_time='19:00')
            slots.annotate(view,state)
            self.assertEqual(view['confirmed_fields'],[k for k,f in zip(slots.FIELDS,flags) if f],message)
            self.assertNotIn('조정',slots.prompt(view))

    def test_booking_recovery(self):
        v=dict(kind=slots.SCHEDULE,store_id='A',service_date='2027-02-08',party_size=2,
               requested_time='19:00',confirmed_fields=list(slots.FIELDS))
        h=[dict(role='assistant',read_views=[v])]
        updated=slots.booking('세 명으로 바꿀게',h,'A','Asia/Seoul')
        self.assertEqual(updated,dict(service_date='2027-02-08',party_size=3,requested_time='19:00'))
        self.assertEqual(slots.booking('다른 날짜 볼래',h,'A','Asia/Seoul'),dict(party_size=2,requested_time='19:00'))
        self.assertEqual(slots.booking('그럼?',h,'B','Asia/Seoul'),{})
        self.assertEqual(slots.booking('새 예약',h,'A','Asia/Seoul'),{})
        v['requested_available_table_count']=0
        slots.annotate(v,v)
        self.assertNotIn('requested_time',v['confirmed_fields'])

    def test_scope_defaults_and_privacy(self):
        schema={'properties':{k:{} for k in ['store_id','party_size','email','service_date']},'required':['service_date']}
        t=slots.Turn([])
        t.bind('lookup',dict(store_id='A',party_size=3,email='fixture@example.invalid'),schema)
        self.assertEqual(t.current['missing'],['service_date'])
        self.assertNotIn('fixture',str(t.current))
        self.assertNotIn('_slots',presentation.visible({'_slots':t.current}))
        for tool,target,follow,expected in [('lookup','A',True,3),('lookup','B',True,None),('lookup','A',False,None),('other','A',True,None)]:
            turn=slots.Turn([dict(role='assistant',_slots=t.current)])
            self.assertEqual(turn.bind(tool,dict(store_id=target,continue_slots=follow),schema).get('party_size'),expected)
        t.finish('lookup',{'status':'preview_ready'})
        self.assertFalse(t.current['values'])
        self.assertEqual(slots.Turn([dict(role='user',_slots=t.current)]).previous,{})

    def test_verified_store_only_partial_arguments_through_agent(self):
        import os
        import json
        import httpx
        from unittest.mock import MagicMock, patch
        from eatlog_api.domains.ai import agent
        uid, sid = uuid4(), str(uuid4())
        history=[dict(role='assistant',content='매장 확인',read_views=[
            dict(kind='get_public_store_detail',store={'id':sid})])]
        conn=MagicMock()
        conn.__enter__.return_value.execute.return_value.fetchone.return_value=dict(
            timezone='Asia/Seoul',name='검수 식당',status='active',is_published=True)
        client=httpx.Client
        for text, expected in [('두 명 예약하고 싶어요',['party_size']),
                               ('내일이면 어때요?',['service_date','party_size']),
                               ('그럼 네 명은요?',['service_date','party_size'])]:
            payloads=[]
            def reply(request):
                payloads.append(json.loads(request.content))
                if len(payloads)==1:
                    item=dict(type='function_call',name=slots.SCHEDULE,call_id='slot',
                              arguments=json.dumps({'store_id':sid}))
                else:
                    item=dict(type='message',content=[dict(type='output_text',text='일정 확인')])
                return httpx.Response(200,json=dict(status='completed',output=[item]))
            def dispatch(name, args, *rest, **kw):
                return dict(kind=slots.SCHEDULE, status='ok', timezone='Asia/Seoul',slots=[],
                            store_name='검수 식당',**args)
            with patch.dict(os.environ,OPENAI_API_KEY='offline',EATLOG_OPENAI_MODEL='gpt-6-luna'), \
                 patch.object(agent.auth,'connection',return_value=conn), \
                 patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(reply))), \
                 patch.object(agent.harness,'dispatch',side_effect=dispatch) as called:
                result=agent.respond(text,[],'customer',uid,trusted_history=history)
            called.assert_called_once()
            self.assertEqual(result['read_views'][0]['confirmed_fields'],expected)
            self.assertEqual(result['read_views'][0]['party_size'],4 if '네 명' in text else 2)
            self.assertNotIn('조정',result['answer'])
            self.assertFalse(result['confirmations'])
            history.extend([dict(role='user',content=text),dict(role='assistant',content=result['answer'],
                read_views=result['read_views'],_slots=result['_slots'])])
