"""Stage-one external-model privacy checks using artificial data."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4
import httpx
from eatlog_api.domains.ai import agent
from eatlog_api.domains.ai.privacy import ModelBoundary
from eatlog_api.domains.ai.router import HistoryItem


class PrivacyTests(unittest.TestCase):
    def test_common_redaction_preserves_business_values(self):
        text=ModelBoundary().minimize_text('전화 010-1234-5678 메일 fake@example.com 2026-12-10 18:00 4명 12000원')
        self.assertNotIn('010-1234-5678',text); self.assertNotIn('fake@example.com',text)
        for value in ('2026-12-10','18:00','4명','12000원'): self.assertIn(value,text)

    def test_identifiers_and_sensitive_fields(self):
        b=ModelBoundary(); original=str(uuid4())
        result=b.minimize({'store_id':original,'phone':'010-1234-5678','body':'secret note','total':5})
        self.assertNotEqual(result['store_id'],original)
        self.assertEqual(b.restore_references(result['store_id']),original)
        self.assertNotIn('body',result);self.assertNotIn('phone',result)
        self.assertNotIn('sk-abcdefghijklmnop',b.minimize_text('error: sk-abcdefghijklmnop'))

    def test_uuid_containing_phone_like_digits_is_preserved_as_reference(self):
        b=ModelBoundary()
        original='0dd60506-da18-4810-8320-cec9ec03ea9c'
        masked=b.minimize_text(original)
        self.assertNotEqual(masked,original)
        self.assertEqual(b.restore_references(masked),original)

    def test_message_and_unverified_history_not_exposed(self):
        payloads=[]
        def handler(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'확인'}]}]})
        client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            response=agent.respond('전화 010-1234-5678',[HistoryItem(role='user',content='fake@example.com')],'customer',uuid4())
        sent=json.dumps(payloads,ensure_ascii=False)
        self.assertNotIn('010-1234-5678',sent);self.assertNotIn('fake@example.com',sent)
        self.assertFalse(response['history_used'])

    def test_private_tool_result_is_minimized_before_model(self):
        payloads=[]
        def handler(request):
            payloads.append(json.loads(request.content))
            output=([{'type':'function_call','name':'ui_action','call_id':'x','arguments':'{"action":"open_page","page":"home"}'}]
                    if len(payloads)==1 else [{'type':'message','content':[{'type':'output_text','text':'확인'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        client=httpx.Client
        result={'status':'suggested','command':{'action':'open_page','page':'home'},'phone':'010-1234-5678','note':'private note'}
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))), \
             patch.object(agent.harness,'dispatch',return_value=result):
            agent.respond('홈',[],'customer',uuid4())
        output=payloads[1]['input'][-1]['output']
        self.assertNotIn('010-1234-5678',output);self.assertNotIn('private note',output)
