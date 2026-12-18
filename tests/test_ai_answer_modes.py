import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4
import httpx
from pydantic import ValidationError
from eatlog_api.domains.ai import agent, tools
from eatlog_api.domains.ai.router import ChatRequest


class AnswerModeTests(unittest.TestCase):
    def test_four_distinct_directions_with_legacy_clients(self):
        focus = {key: value[1] for key, value in agent.MODE_SETTINGS.items()}
        self.assertEqual(focus['data'], focus['analysis'])
        self.assertEqual(focus['realistic'], focus['strategy'])
        self.assertEqual(focus['balanced'], agent.AUTO_FOCUS)
        self.assertEqual(len(set(focus.values())), 4)

    def test_new_merchant_modes_in_both_request_contracts(self):
        from eatlog_api.domains.ai.sessions import NewMessage
        from eatlog_api.domains.ai.router import ChatResponse
        for mode in ('data', 'analysis', 'strategy', 'creative', 'realistic', 'balanced'):
            with self.subTest(mode=mode):
                self.assertEqual(ChatResponse(answer='응답', tools_used=[], reservation_execution_available=False,
                                              applied_answer_mode=mode).applied_answer_mode, mode)
                self.assertEqual(ChatRequest(mode='merchant', store_id=uuid4(), message='질문', answer_mode=mode).answer_mode, mode)
                self.assertEqual(NewMessage(request_key=uuid4(), message='질문', answer_mode=mode).answer_mode, mode)
                with self.assertRaises(ValidationError):
                    ChatRequest(mode='customer', message='질문', answer_mode=mode)
        with self.assertRaises(ValidationError):
            NewMessage(request_key=uuid4(), message='질문', answer_mode='unknown')

    def test_request_validation(self):
        self.assertEqual(ChatRequest(mode='customer',message='hi').answer_mode,'auto')
        with self.assertRaises(ValidationError): ChatRequest(mode='customer',message='hi',answer_mode='creative')
        with self.assertRaises(ValidationError): ChatRequest(mode='merchant',message='hi',store_id=uuid4(),answer_mode='wrong')

    def test_auto_preserves_temperature(self):
        calls=[]
        def handler(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'확인'}]}]})
        client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'gpt-6-luna'}),patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            r=agent.respond('오늘 매출 현황',[],'merchant',uuid4(),uuid4())
        self.assertEqual(calls[0]['temperature'],0.2)
        self.assertEqual(r['mode_settings']['temperatures'],[0.2])
        self.assertEqual(r['mode_settings']['requested'],'auto')
        self.assertNotIn('applied_answer_mode',r)

    def test_explicit_modes_prompt_and_temperature(self):
        client=httpx.Client
        for mode,temp in [('realistic',0.3),('balanced',0.6),('creative',0.9)]:
            calls=[]
            def handler(request):
                calls.append(json.loads(request.content))
                return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'방안'}]}]})
            with self.subTest(mode=mode),patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'gpt-6-luna'}),patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
                r=agent.respond('운영 방법 알려줘',[],'merchant',uuid4(),uuid4(),answer_mode=mode)
                self.assertEqual([x['temperature'] for x in calls],[temp])
                self.assertEqual(calls[0]["tools"], [])
                self.assertEqual(calls[0]["text"]["format"]["name"], "merchant_turn")
                self.assertEqual(calls[0]['instructions'].count(agent.MODE_SETTINGS[mode][1]), 1)
                if mode in ('analysis','strategy','creative','data'):
                    self.assertEqual(r['applied_answer_mode'],mode)
                self.assertIn(agent.MODE_SETTINGS[mode][1],calls[0]['instructions'])
                self.assertEqual(r['mode_settings']['temperatures'],[temp])



    def test_unknown_model_no_temperature(self):
        payloads=[]
        def handler(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'확인'}]}]})
        client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'other-model'}),patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            r=agent.respond('아이디어',[],'merchant',uuid4(),uuid4(),answer_mode='creative')
        self.assertNotIn('temperature',payloads[0]);self.assertNotIn('reasoning',payloads[0])
        self.assertFalse(r['mode_settings']['temperature_parameter_sent'])

if __name__=='__main__': unittest.main()
