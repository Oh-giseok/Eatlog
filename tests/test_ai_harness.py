"""Harness invariants using mock data and without database writes."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from eatlog_api.domains.ai import agent, harness, tools


class HarnessTests(unittest.TestCase):
    def test_role_registry_and_disabled_writes(self):
        self.assertEqual(set(harness.registry('customer')), {'ui_action', *tools.SPECS})
        self.assertEqual(set(harness.registry('merchant')), {'ui_action', *tools.MERCHANT_SPECS})
        self.assertTrue({'search_public_stores','get_public_store_detail','my_reservations','my_reservation','my_waitlist','my_waitlist_entry','reservation_floor_plan','my_visits','my_visit'} <= set(tools.SPECS))
        self.assertTrue({'get_own_store_operations','store_reservations','store_waitlist','store_reservation','store_waitlist_entry','store_visits','store_visit','store_customers','store_customer','store_customer_attributed_payments'} <= set(tools.MERCHANT_SPECS))
        for name in ('execute_reservation','delete_store','store_customer_overview'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                harness.dispatch(name,{},uuid4(),'customer')

    def test_invalid_parameters_and_cross_role_screen_rejected(self):
        with self.assertRaises(HTTPException): harness.dispatch('ui_action',{'action':'open_page','page':'crm_customers'},uuid4(),'customer')
        with self.assertRaises(ValidationError): harness.dispatch('ui_action',{'action':'run_javascript','page':'home'},uuid4(),'customer')
        with self.assertRaises(ValidationError): harness.dispatch('ui_action',{'action':'set_filter','page':'home','filter_name':'period','filter_value':'delete'},uuid4(),'customer')

    def test_repeated_ui_action_is_not_reexecuted(self):
        calls=[]
        def handler(request):
            calls.append(json.loads(request.content))
            output=([{'type':'function_call','name':'ui_action','call_id':str(len(calls)),
                      'arguments':'{"action":"open_page","page":"home"}'}] if len(calls)<3 else
                    [{'type':'message','content':[{'type':'output_text','text':'확인'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        client=httpx.Client
        real_dispatch=harness.dispatch
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))), \
             patch.object(harness,'dispatch',wraps=real_dispatch) as dispatch:
            response=agent.respond('홈 화면',[],'customer',uuid4())
        self.assertEqual(dispatch.call_count,1)
        self.assertEqual(response['tools_used'],['ui_action'])

    def test_valid_ui_is_only_suggestion(self):
        result=harness.dispatch('ui_action',{'action':'open_page','page':'reservation'},uuid4(),'customer')
        self.assertEqual(result['status'],'suggested')
        self.assertEqual(result['command']['page'],'reservation')

    def test_confirmation_contract_cannot_claim_execution(self):
        fields={'action':'cancel','target':'reservation','title':'confirm','description':'details','impact':'cancel'}
        self.assertFalse(harness.ConfirmationProposal(**fields).execution_available)
        with self.assertRaises(ValidationError): harness.ConfirmationProposal(**fields,execution_available=True)

    def test_budget_repeated_and_max(self):
        budget=harness.Budget(max_calls=2)
        self.assertTrue(budget.take('tool',{'a':1}))
        self.assertFalse(budget.take('tool',{'a':1}))
        with self.assertRaises(HTTPException): budget.take('tool',{'a':2})



    def test_screen_context_dates_and_role_validation(self):
        from eatlog_api.domains.ai.router import ChatRequest
        with self.assertRaises(ValidationError): ChatRequest(mode='customer',message='hi',screen_context={'page':'dashboard'})
        with self.assertRaises(ValidationError): harness.ScreenContext(page='home',period_start='2026-13-99',period_end='2026-12-01')

if __name__=='__main__': unittest.main()
