from decimal import Decimal as D
import unittest
from merchant_planner import openai_areas
from eatlog_api.domains.ai import business_decision as b


class DecisionMathTests(unittest.TestCase):
    def test_price_increase_and_lost_units(self):
        for price,threshold,pct,revenue in [
            (200000,9,25,{12:2400000,10:2000000,9:1800000,8:1600000,6:1200000}),
            (300000,6,50,{6:1800000,5:1500000,3:900000})]:
            r=b.price_scenario(150000,12,price,volumes=revenue)
            self.assertEqual(r["required_units"],threshold)
            self.assertEqual(r["theoretical_volume_loss_pct"],pct)
            self.assertEqual(r["baseline_revenue"],1800000)
            self.assertEqual(r["price_change_pct"], D("33.33") if price==200000 else 100)
            for item in r["scenarios"]:
                if item["units"] in revenue:
                    self.assertEqual(item["revenue"],revenue[item["units"]])

    def test_discount_and_integer_threshold(self):
        r=b.price_scenario(150000,12,200000,D(".1"))
        self.assertEqual([r[k] for k in ("effective_price","price_delta","price_change_pct","required_units")],
                         [180000,30000,20,10])
        self.assertNotEqual(b.price_scenario(150000,11,200000)["integer_volume_loss_pct"],25)

    def test_contribution_and_revenue(self):
        r=b.price_scenario(15000,40,20000,old_cost=6000,new_cost=6000,volumes=[25,30])
        self.assertEqual(r["baseline_contribution"],360000)
        self.assertEqual(r["contribution_required_units"],26)
        self.assertEqual(r["required_units"],30)
        rows={v["units"]:v for v in r["scenarios"]}
        self.assertEqual((rows[30]["contribution"],rows[30]["revenue"]),(420000,600000))
        self.assertEqual((rows[25]["contribution"],rows[25]["revenue"]),(350000,500000))
        self.assertEqual(b.price_scenario(15000,40,20000,old_cost=6000,new_cost=6000,fixed=60000)["contribution_required_units"],30)

    def test_undefined_and_incomparable(self):
        for r in [b.price_scenario(0,0,0), b.price_scenario(1,1,1,1,new_cost=1), b.price_scenario(10,1,2)]:
            self.assertIsNone(r["contribution_required_units"])
        self.assertIsNone(b.price_scenario(1,1,1,1)["required_units"])
        self.assertIsNone(b.arc_elasticity(100,120,20,16,comparable=False))
        self.assertEqual(b.arc_elasticity(100,200,20,10,comparable=True),-1)
        with self.assertRaises(ValueError):
            b.price_scenario(1,D("1.5"),2)
        self.assertIsNone(b.quoted_amount("30만원","예산 300만원"))
        self.assertEqual(b.quoted_amount("20만 원","20만원으로"),200000)

    def test_decision_requires_grounded_price_and_matching_units(self):
        plan=b.DecisionPlan(goal="수익 개선",proposal="상품 재구성",menu_name="메뉴",proposed_price="20만원",
            alternatives=[dict(action="구성을 분리",benefit_hypothesis="선택 폭",cost_or_risk="처리 시간",measure="판매량",stop_condition="추가비용 초과")])
        d=b.Decision(plan,"20만원으로",[])
        d.observe(b.MENU,{"status":"ok","menus":[dict(name="메뉴",price=150000,is_active=True,currency="KRW")]})
        d.observe(b.POS,{"status":"ok","popular_menu":[dict(name="다른 메뉴",currency="KRW",quantity=12)]})
        self.assertIsNone(d.evaluate()["price_scenario"])
        d.observe(b.POS,{"status":"ok","popular_menu":[dict(name="메뉴",currency="KRW",quantity=12)]})
        self.assertEqual(d.evaluate()["price_scenario"]["required_units"],9)
        self.assertEqual(len(d.evaluate()["economic_analysis"]),8)
        self.assertEqual(d.reads({b.POS,b.MENU}),[])
        absent = plan.model_copy(update={"proposed_price":None})
        missing = ["registered_price","pos_units_before_refunds"]
        self.assertEqual(b.Decision(absent,"처음 듣는 말",[]).evaluate()["missing_data"],missing)
        unverified = b.Decision(plan,"처음 듣는 말",[]).evaluate()
        self.assertEqual(unverified["missing_data"],[*missing,"unverified_proposed_price"])
        self.assertIsNone(unverified["inputs"]["proposed_price"])
        self.assertIsNone(unverified["price_scenario"])

    @openai_areas("decision")
    def test_scoped_plan_reads_and_report_evidence_without_extra_model_round(self):
        from test_ai_merchant_stage04 import MerchantStage04Reads
        from eatlog_api.domains.ai import agent, harness
        from uuid import uuid4
        from unittest.mock import patch
        import httpx
        import json
        case = MerchantStage04Reads()
        case.setUpClass()
        case.setUp()
        self.addCleanup(case.doCleanups)
        for i in range(11):
         visit,order=uuid4(),uuid4()
         case.conn.execute("insert into visits(id,store_id,party_size,entry_channel,arrived_at,status) values(%s,%s,2,'walk_in',now()-interval '1 day','completed')",(visit,case.store))
         case.conn.execute("insert into sales_orders(id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount) values(%s,%s,%s,'virtual_pos',now()-interval '1 day','paid','KRW',%s,0,%s)",(order,case.store,visit,150000*(1+(i==0)),150000*(1+(i==0))))
         case.conn.execute("insert into sales_order_items(id,store_id,visit_id,order_id,name_snapshot,quantity,unit_price,discount_amount,line_amount,status) values(%s,%s,%s,%s,'순대국',%s,150000,0,%s,'ordered')",(uuid4(),case.store,visit,order,1+(i==0),150000*(1+(i==0))))
        case.conn.execute("insert into menu_items(id,store_id,name,current_price,currency,is_active) values(%s,%s,'순대국',150000,'KRW',true)",(uuid4(),case.store))

        plan = dict(goal="가격 조정", proposal="가격 변경 후 할인", menu_name="순대국",
                    proposed_price="20만원",discount="10%",alternatives=[dict(action="한정 시험",
                    benefit_hypothesis="구매 반응 관측",cost_or_risk="고객 이탈 가능",measure="판매 수량",stop_condition="매출 문턱 미달")])
        calls = []
        def model(client, url, json, **kw):
            calls.append(json)
            if len(calls)==1:
                self.assertIn(b.TOOL,{tool["name"] for tool in json["tools"]})
                output = {"type":"function_call","name":b.TOOL,"call_id":"decision","arguments":dumps(plan)}
            else:
                data = loads(json["input"][-1]["output"])
                self.assertEqual(data["price_scenario"]["required_units"],"10")
                self.assertEqual(data["verified_facts"]["pos_units_before_refunds"],"12.000")
                self.assertNotIn("prepare_write_preview",{tool["name"] for tool in json["tools"]})
                answer = "실효가는 18만 원입니다."
                output = {"type":"message","content":[{"type":"output_text","text":dumps({"answer":answer,"display_tools":[]}) if "text" in json else answer}]}
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[output]})
        dumps, loads = json.dumps, json.loads
        with patch.object(httpx.Client,"post",model):
            out = agent.respond("순대국 20만원으로 올리고 평일 10% 할인하면 어때?",[],"merchant",case.owner,case.store,trusted_history=[])
        self.assertEqual(len(calls),2)
        self.assertEqual(out["tools_used"],[b.MENU,b.POS])
        self.assertEqual(D(next(v for v in out["read_views"] if v["kind"]==b.POS)["price_scenario"]["effective_price"]),180000)
        self.assertNotIn(b.TOOL,harness.registry("customer",decision=True))

        from eatlog_api.domains.ai import conversation_reports
        material=conversation_reports.evidence([{"role":"assistant","content":out["answer"],
            "created_at":"2026-12-14T10:00:00+09:00","read_views":out["read_views"]}])
        found={r["field"]:r for r in material["metrics"] if r["field"].startswith("price_scenario:")}
        self.assertEqual(D(str(found["price_scenario:required_units"]["value"])),10)
        self.assertEqual(found["price_scenario:baseline_revenue"]["classification"],"scenario")

    def test_followup_uses_only_same_menu_offer_and_recalculates(self):
        base=dict(goal="가격 검토",proposal="프리미엄 시험",continuation=True,
            alternatives=[dict(action="한정 시험",benefit_hypothesis="수용성 검토",cost_or_risk="수요 감소",
                               measure="메뉴 수량",stop_condition="매출 문턱 미달")])
        history=[dict(role="assistant",read_views=[dict(kind=b.POS,scenario_menu="A",
                 price_scenario={"proposed_price":"200000"})])]
        def check(menu,text,quote=None):
            d=b.Decision(b.DecisionPlan(**base,menu_name=menu,reuse_inputs=["proposed_price"],proposed_price=quote),text,[],history)
            d.observe(b.MENU,{"status":"ok","menus":[dict(name=menu,currency="KRW",is_active=True,price=150000)]})
            d.observe(b.POS,{"status":"ok","popular_menu":[dict(name=menu,currency="KRW",quantity=12)]})
            return d.evaluate()["price_scenario"]
        self.assertEqual(check("A","그래도 좋은 재료인데?")["required_units"],9)
        self.assertEqual(check("A","그럼 30만원이면?","30만원")["required_units"],6)
        self.assertIsNone(check("B","다른 상품이면?"))
        self.assertIsNone(check("A","그럼 30만원이면?"))

    def test_price_is_computable_without_a_sales_history(self):
        self.assertEqual(b.unit_price_effects(150000,200000,D(".1"))["price_change_pct"],20)
        self.assertIsNone(b.arc_elasticity(1,1,10,12,comparable=True))
        more_units=b.price_scenario(100,10,95,old_cost=40,new_cost=85,volumes=[12])
        row=next(r for r in more_units["scenarios"] if r["units"]==12)
        self.assertGreater(row["revenue"],more_units["baseline_revenue"])
        self.assertLess(row["contribution"],more_units["baseline_contribution"])

    def test_premium_search_requires_comparable_content_and_preserves_query_privacy(self):
        from eatlog_api.domains.ai import external_search as search
        import json, httpx
        from datetime import date,timedelta
        rows=[{"url":"https://example.org/plain","title":"동네 식당 메뉴","content":"오늘의 가격"},
              {"url":"https://example.org/premium","title":"한식 코스 메뉴","content":"예약 코스 가격 및 구성"},
              {"url":"https://example.org/old","title":"한식 코스 메뉴","content":"이전 가격",
               "published_date":str(date.today()-timedelta(days=730))}]
        def reply(request):
            self.assertNotIn("150000",json.loads(request.content)["query"])
            return httpx.Response(200,json={"results":rows})
        from unittest.mock import patch
        import os
        with patch.dict(os.environ,TAVILY_API_KEY="fixture"):
            found=search.fetch_public_sources(search.PublicTopic.PREMIUM,terms=search.public_terms("고급화에 150000원을 투자"),
                                          transport=httpx.MockTransport(reply))
        self.assertEqual([r["url"] for r in found],["https://example.org/premium"])

    def test_cached_card_is_hidden_without_mutating_evidence(self):
        from eatlog_api.domains.ai import presentation
        view = {"kind":"external_references","repeated_evidence":True,"data":[{"url":"https://example.org/menu"}]}
        stored = {"read_views":[view]}
        self.assertEqual(presentation.visible(stored)["read_views"],[])
        self.assertEqual(stored["read_views"][0]["data"][0]["url"],"https://example.org/menu")
