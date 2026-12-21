"""Replay tool envelopes without real external connections."""
import json
import os
import unittest
from unittest.mock import MagicMock,patch
from uuid import uuid4

import httpx
from merchant_planner import shadow_shortlist
from eatlog_api.domains.ai import agent, harness, external_search, research_evidence, business_decision
from eatlog_api.domains.ai.merchant import operations_reads


class AgentFlow(unittest.TestCase):
    def test_compound_publisher_and_inferred_metric(self):
        plan=research_evidence.build("최근 한국은행 소비자심리지수와 국내 외식물가 상승률을 최신 공식 통계로 조사하고, 지금 우리 매장이 가격을 인상하는 것이 적절한지 분석해줘.",
            ["한국은행 소비자심리지수","외식물가 상승률","소비자물가지수 외식"],
            ["한국은행 소비자심리지수","국내 외식물가 상승률","통계청 소비자물가지수 외식"],
            "statistics",True,(),external_search.CONCEPTS)
        self.assertFalse(plan.blocked)
        self.assertEqual(set(plan.metrics),{"소비자심리지수","외식물가상승률"})
        self.assertNotIn("통계청",plan.publishers)

    def test_hours_preserved(self):
        decision=business_decision.Decision(business_decision.DecisionPlan(goal="처리량",proposal="교대 운영",
            alternatives=[dict(action="교대",benefit_hypothesis="혼잡 완화",cost_or_risk="인건비",measure="방문",stop_condition="비용 초과")]),"운영",[],[])
        rows=[dict(hour=h,guest_count=h,visit_count=1) for h in range(5)]
        decision.observe("store_operations_report",dict(status="ok",hourly_arrivals=rows,admitted_sample=0))
        self.assertEqual(decision.evaluate()["verified_facts"]["aggregates"]["store_operations_report"]["observed"]["hourly_arrivals"],rows)

    def run_chat(self,message,last="normal"):
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value={"timezone":"Asia/Seoul"}
        model=httpx.Client
        calls=[]
        def reply(request):
            self.assertEqual(request.url.host,"api.openai.com")
            payload=json.loads(request.content)
            calls.append(payload)
            if len(calls)==1:
                self.assertIn("store_pos_tables",[t["name"] for t in payload["tools"]])
                items=[dict(type="function_call",name=n,call_id=str(i),arguments=args)
                       for i,(n,args) in enumerate([("parallel","{}"),("store_pos_tables","[]"),("store_pos_tables","{}")])]
            else:
                self.assertEqual(len(calls),2)
                outputs={x["call_id"]:json.loads(x["output"]) for x in payload["input"] if x.get("type")=="function_call_output"}
                self.assertEqual([outputs[str(i)]["status"] for i in range(3)],["error","error","ok"])
                if last=="timeout":
                    raise httpx.ReadTimeout("test")
                items=[dict(type="message",content=[dict(type="output_text",text="확인한 테이블은 한 개입니다.")])]
            return httpx.Response(200,json={"status":"completed","output":items})
        with patch.dict(os.environ,OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), patch.object(
            agent.auth,"connection",return_value=db), patch.object(httpx,"Client",side_effect=lambda **kw:model(transport=httpx.MockTransport(reply))), patch.object(
            operations_reads.store_visit_writes,"list_pos_tables",return_value=[dict(label="A",min_capacity=1,max_capacity=4,pos_state="empty")]) as service:
            answer=agent.respond(message,[],"merchant",uuid4(),uuid4())
        service.assert_called_once()
        self.assertEqual(answer["tools_used"],["store_pos_tables"])
        self.assertEqual(answer["read_views"][0]["tables"][0]["label"],"A")
        self.assertFalse(answer["confirmations"])
        return answer["answer"]

    @shadow_shortlist
    def test_partial_timeout(self):
        self.assertIn("완료하지 못",self.run_chat("지금 홀의 테이블 배치를 확인해 줘","timeout"))

    @shadow_shortlist
    def test_tool_envelopes(self):
        for message in ("포스에 잡힌 탁자 좀 볼래","홀 자리별 정원은","여럿이 앉을 만한 테이블은 있나",
                        "지금 접수 기준 빈 곳만 볼 수 있어","한 팀 받을 만한 자리가 남았나","홀에서 쓰는 테이블 번호가 궁금해",
                        "아직 아무도 안 앉은 탁자가 있어","다음 예약 잡힌 테이블 알려 줄래","착석 중인 자리부터 보여줘",
                        "홀 운영 화면 기준 좌석들 나열해줘","일행이 다섯인데 수용 가능한 탁자가 있을까","테이블 상태만 요약 부탁해",
                        "포스에 사용 중으로 뜨는 자리가 어딘데","예약 준비 중인 곳을 빼고 알려줘","그럼 테이블별 한도도 볼까",
                        "좌석 배정 전에 홀 현황 체크해 줘","빈자리 중 작은 테이블부터 알려줘","착석 가능한 규모를 테이블별로 보고 싶어",
                        "포스에 등록된 탁자는 전부 몇 개지","좌석이 비었는지 접수 화면으로 봐 줄래"):
            with self.subTest(message=message):
                self.assertIn("한 개",self.run_chat(message))
