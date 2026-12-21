"""Offline tool and decision contracts. DB approvals are in test_ai_customer_decisions_db."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from merchant_planner import shadow_shortlist
from eatlog_api.domains.ai import business_decision as business, economic_analysis, harness, read_views, report_fields
from eatlog_api.domains.ai.customer import extra_reads
from eatlog_api.domains.ai.merchant import operations_reads


class SyncTools(TestCase):
    def test_owner_and_store_tools_not_exposed_to_customer(self):
        merchant = {tool["name"] for tool in harness.definitions("merchant")}
        customer = {tool["name"] for tool in harness.definitions("customer")}
        for name in ("store_staff_summary", "store_phone_groups", "store_anonymous_visits",
                     "store_pos_segments", "store_pos_arrivals"):
            self.assertIn(name, merchant)
            self.assertNotIn(name, customer)
            with self.assertRaises(ValueError):
                harness.dispatch(name, {"store_id":str(uuid4())}, uuid4(), "merchant", uuid4())

    def test_private_contact_not_projected(self):
        rows = [dict(phone="private",display_name="private",reservation_count=5,visit_count=2)]
        with patch.object(operations_reads.store_crm, "list_phone_reservation_customers", return_value=rows):
            view = harness.dispatch("store_phone_groups", {}, uuid4(), "merchant", uuid4())
        self.assertEqual(view["repeated_groups"],1)
        self.assertNotIn("private", str(view))

    def test_reminders_are_account_scoped_and_do_not_mark_read(self):
        account = uuid4()
        data = {"notifications":[{"event_type":event,"read_at":None}
                                 for event in ("reservation_created","reservation_start_called")],"unread_count":2}
        with patch.object(extra_reads.notifications,"list_notifications",return_value=data) as service:
            result=harness.dispatch("my_notifications",{"reservation_calls_only":True},account,"customer")
            service.assert_called_once_with({"id":account},limit=50)
        self.assertEqual(result["notifications"],[data["notifications"][1]])
        self.assertEqual(result["unread_count"],2)

    def test_time_segments_in_decision_and_report(self):
        for dimension in ("hour","weekday"):
            plan=business.DecisionPlan(goal="수요 분산", proposal="혼잡 구간 분리",pos_dimension=dimension,
                alternatives=[dict(action="일부 구간만 시험",benefit_hypothesis="대기 완화",cost_or_risk="인력",
                                   measure="주문 수",stop_condition="처리 시간 증가")])
            decision=business.Decision(plan,"그럼 어느 구간에 나눌까요?",[])
            name,args=next(decision.menu_reads({"store_pos_segments"}))
            self.assertEqual(args["dimension"],dimension)
            data={"status":"ok","dimension":dimension,"segments":[{"currency":"KRW","bucket":1,
                "orders":2,"units":"3","item_amount":"40200.25","item_discount":"0"}]}
            decision.observe(name,data)
            self.assertFalse(list(decision.menu_reads({name})))
            self.assertEqual(decision.evaluate()["verified_facts"]["aggregates"][name]["segments"],data["segments"])
            promotion=economic_analysis.PromotionAnalysis("평일 혜택")
            promotion.observe(name,data)
            self.assertEqual(promotion.observations["operating_evidence"][name],data)
            metrics=list(report_fields.supplemental(name,read_views.project(name,data),"",str,{},{}))
            self.assertEqual([m[1] for m in metrics],[2,"3","40200.25","0"])

    @shadow_shortlist
    def test_mocked_followup_uses_anonymous_aggregate(self):
        import json
        import os
        import httpx
        from unittest.mock import MagicMock
        from eatlog_api.domains.ai import agent
        account,store=uuid4(),uuid4()
        calls=[]
        def reply(request):
            data=json.loads(request.content)
            calls.append(data)
            if len(calls)==1:
                self.assertIn("store_phone_groups",{t["name"] for t in data["tools"]})
                item={"type":"function_call","name":"store_phone_groups","call_id":"phone","arguments":"{}"}
            else:
                observation=json.loads(data["input"][-1]["output"])
                self.assertEqual(observation["group_count"],1)
                self.assertNotIn("private",str(observation))
                text="전화예약 그룹은 1개입니다."
                if "text" in data:
                    text=json.dumps({"answer":text,"display_tools":["store_phone_groups"]})
                item={"type":"message","content":[{"type":"output_text","text":text}]}
            return httpx.Response(200,json={"status":"completed","output":[item]})
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value={"timezone":"Asia/Seoul"}
        rows=[dict(display_name="private", phone="private",reservation_count=2,visit_count=1)]
        real=httpx.Client
        with patch.dict(os.environ,OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), patch.object(
                agent.httpx,"Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(reply))), patch.object(
                agent.auth,"connection",return_value=db), patch.object(
                operations_reads.store_crm,"list_phone_reservation_customers",return_value=rows) as service:
            answer=agent.respond("그중 전화로 잡은 쪽은 몇 그룹이죠?",[],"merchant",account,store,
                trusted_history=[{"role":"user","content":"예약 유형을 나눠 봐요."},
                                 {"role":"assistant","content":"앱과 전화 예약을 나눠 볼 수 있어요."}])
        service.assert_called_once_with(store,{"id":account},limit=100)
        self.assertEqual(answer["tools_used"],["store_phone_groups"])
        self.assertIn("1",answer["answer"])
