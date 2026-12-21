import json
import os
import unittest
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import httpx
from docx import Document
from pypdf import PdfReader

from merchant_planner import openai_areas
from eatlog_api.domains.ai import economic_analysis as economy


class PromotionTests(unittest.TestCase):
    def test_contribution_thresholds(self):
        for rate, gift, price, margin, count, increase in (
                (".3", 0, 10500, 4500, 80, 100), (".1", 0, 13500, 7500, 48, 20),
                (0, 1000, 15000, 8000, 45, Decimal("12.5"))):
            with self.subTest(rate=rate, gift=gift):
                result = economy.contribution(15000, 6000, 40, rate, gift)
                self.assertEqual([result[k] for k in ("baseline_margin","baseline_total","price_after",
                    "eligible_margin","required","additional","increase_pct")],
                    [9000,360000,price,margin,count,count-40,increase])

    def test_marginal_boundaries(self):
        for cost, discount in ((6000,1),(7500,".5"),(8000,".5")):
            self.assertIsNone(economy.contribution(15000,cost,40,discount)["required"])
        self.assertEqual(economy.contribution(15000,6000,40)["additional"],0)
        result = economy.contribution(15000,6000,40,".3",fixed=9000,existing_share=".5",
                                      new_share=0,capacity=50)
        self.assertEqual(result["required"],51)
        self.assertFalse(result["within_capacity"])
        for value in (-1,"NaN","Infinity",2):
            with self.assertRaises(ValueError):
                economy.contribution(15000,6000,40,value)

    def test_elasticity_needs_comparable_observations(self):
        self.assertEqual(economy.observed_elasticity(100,110,20,18,comparable=True),-1)
        for old,new,qty,comparable in ((None,100,5,True),(10,10,5,True),(10,12,0,True),(10,12,5,False)):
            self.assertIsNone(economy.observed_elasticity(old,new,qty,8,comparable=comparable))

    def test_pilot_and_followup_scope(self):
        for text in ("평일 손님이 없는데 30% 할인하면 어떨까?", "주중 점심 판촉을 설계해 주세요",
                     "평일 매출 증대 전략을 분석해 줘"):
            self.assertEqual(economy.pilot("current",text,[]),text)
            self.assertIsNone(economy.pilot(None,text,[]))
        for text in ("오늘 예약 몇 건이야?", "쿠폰 발급해 줘", "평일 프로모션을 등록해 줘",
                     "직원 두 명을 더 뽑으면 어떨까?", "순대국 가격을 올려도 될까?",
                     "평일 프로모션 보고서를 파일로 저장해 줘", "주변 경쟁사 가격을 따라야 할까?"):
            self.assertFalse(economy.pilot(None,text,[]))
        prior = [{"role":"user","content":"평일 고객 유치 전략을 추천해 줘"}]
        self.assertTrue(economy.pilot("followup","그럼 두 안 중 어느 쪽이 유리해?",prior))
        self.assertFalse(economy.pilot("followup","그럼 두 안 중 어느 쪽이 유리해?",[]))

    def test_evidence_and_limited_reanalysis(self):
        analysis = economy.PromotionAnalysis("평일 전체 30% 할인. 예산 30만원",dict(discounts=["30%"],budget="30만원"))
        self.assertFalse(analysis.observations)
        analysis.observe(economy.DAILY, {"status":"ok","daily":[
            {"date":"2026-12-11","visitor_count":3,"visit_count":2},
            {"date":"2026-12-12","visitor_count":7,"visit_count":5}]})
        self.assertNotIn("menu",analysis.observations)
        self.assertEqual(analysis.evaluate(),analysis.evaluate())
        result=analysis.evaluate()
        self.assertEqual(result["demand"]["weekday"]["guests"],3)
        self.assertEqual(result["budget_ceiling"],300000)
        self.assertEqual(result["choice_and_behavior"][1]["same_revenue_volume_increase_pct"],Decimal("42.86"))
        self.assertNotIn("contribution_scenario",result["choice_and_behavior"][1])
        self.assertFalse(economy.PromotionAnalysis("평일 판촉").observations)

    def test_promotion_compares_every_threshold_without_ranking_strategies(self):
        text = ("평일 전체 고객 10% 할인 또는 20% 할인 또는 증정. 객단가 15000원, 고객당 변동비 6000원, "
                "기존 고객 40명, 추가 고정비 0원, 증정 원가 1000원")
        result = economy.PromotionAnalysis(text,dict(discounts=["10%","20%"],gift_cost="1000원",
            spend_per_guest="15000원",cost_per_guest="6000원",existing_guests="40명",fixed_cost="0원",all_guests_quote="전체 고객")).evaluate()
        rows = result["choice_and_behavior"]
        self.assertEqual([row["contribution_scenario"]["required"] for row in rows[1:]], [48,60,45])
        self.assertEqual([row["extra_customers_above_lowest_floor"] for row in rows[1:]], [3,15,0])
        self.assertNotIn("threshold_comparison",result)
        self.assertFalse(any("response_hypothesis" in row or "decision" in row for row in rows))
        open_goal = economy.PromotionAnalysis("평일 고객 유치 전략").evaluate()
        self.assertEqual(open_goal["choice_and_behavior"],[{"option":"현행 유지","role":"비교 기준"}])
        self.assertNotIn("대안 수정 필요",str(open_goal))

    def test_no_feasible_discount_is_flagged(self):
        analysis=economy.PromotionAnalysis("평일 전체 고객 30% 할인. 객단가 15000원, 고객당 변동비 6000원, "
            "기존 고객 40명, 추가 고정비 0원, 행사 기간 수용 인원 60명",dict(discounts=["30%"],capacity="60명",
            spend_per_guest="15000원",cost_per_guest="6000원",existing_guests="40명",fixed_cost="0원",all_guests_quote="전체 고객"))
        option=analysis.evaluate()["choice_and_behavior"][1]
        self.assertEqual(option["contribution_scenario"]["required"],80)
        self.assertEqual(option["constraint"],"capacity_exceeded")
        self.assertIs(option["contribution_scenario"]["within_capacity"], False)
        self.assertNotIn("decision",option)

    def test_model_roles_and_exact_numeric_grounding(self):
        text = "이전 20% 할인 대신 7%로 하고 매출은 30% 늘릴까? 한도 15만원"
        analysis = economy.PromotionAnalysis(text, dict(discounts=["7%", "0%", "12%"], budget="5만원"))
        self.assertEqual(analysis.rates, [Decimal("0.07")])
        self.assertIsNone(analysis.budget)
        self.assertEqual(economy.PromotionAnalysis(text).rates, [])
        self.assertEqual(economy.PromotionAnalysis(text, dict(budget="15만원")).budget, 150000)

    def test_selective_exposure_and_budget_use_only_stated_assumptions(self):
        analysis=economy.PromotionAnalysis("평일 30% 할인 또는 증정. 객단가 15,000원, 고객당 변동비 6,000원,"
            " 기존 고객 40명, 기존 고객 적용률 50%, 추가 고객 적용률 0%, 추가 고정비 9000원,"
            " 증정 원가 1,000원, 예산 3만원",dict(discounts=["30%"],spend_per_guest="15,000원",
            cost_per_guest="6,000원",existing_guests="40명",existing_share="50%",new_share="0%",
            fixed_cost="9000원",gift_cost="1,000원",budget="3만원"))
        result=analysis.evaluate()
        self.assertEqual(result["choice_and_behavior"][1]["contribution_scenario"]["required"],51)
        self.assertEqual(result["choice_and_behavior"][2]["max_gifts_under_budget"],21)
        self.assertEqual(result["user_assumptions"]["기준 고객"],40)

    @openai_areas("decision")
    def test_authorized_chat_to_three_saved_files(self):
        from test_ai_sessions_db import AISessionDBTests
        fixture=AISessionDBTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        client=fixture.client(fixture.owner)
        self.addCleanup(client.close)
        sid=client.post("/ai/sessions",json={"mode":"merchant","store_id":str(fixture.store),
            "request_key":str(uuid4())}).json()["id"]
        # A dated, synthetic weekday visit in the existing isolated test database.
        import psycopg
        with psycopg.connect(fixture.dsn) as db:
            db.execute("""INSERT INTO menu_items(id,store_id,name,current_price,currency,is_active)
                VALUES (%s,%s,'테스트 메뉴',12000,'KRW',true)""", (uuid4(),fixture.store))
            db.execute("""INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                VALUES (%s,%s,7,'walk_in',date_trunc('week', now())-interval '3 days'+interval '12 hours','completed')""",
                (uuid4(),fixture.store))
        steps=[]
        original=httpx.Client.post
        def reply(session,url,**kwargs):
            if not str(url).startswith("https://api.openai.com/"):
                return original(session,url,**kwargs)
            body=kwargs["json"]
            offered={tool["name"] for tool in body["tools"]}
            self.assertNotIn("prepare_write_preview",offered)
            self.assertIn(body.get("tool_choice"), (None,"auto"))
            if len(steps)<2:
                name=[economy.DAILY,"store_menu_settings"][len(steps)]
                self.assertIn(name,offered)
                steps.append(name)
                out={"type":"function_call","name":name,"call_id":name,
                     "arguments":json.dumps({"period_days":30,"promotion_scope":"current","promotion_inputs":{"discounts":["30%"]}} if name==economy.DAILY else {})}
            else:
                assessment=json.loads(body["input"][-1]["output"])["promotion_analysis"]
                self.assertEqual(assessment["demand"]["weekday"]["guests"],7)
                out={"type":"message","content":[{"type":"output_text","text":
                    "평일 방문 인원은 7명입니다. 전량 30% 할인 시 같은 매출을 유지하려면 판매량이 42.86% 증가해야 합니다."}]}
            return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[out]})
        with patch.dict(os.environ,OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"),patch.object(httpx.Client,"post",reply):
            response=client.post(f"/ai/sessions/{sid}/messages",json={"message":"주중 손님 유치에 전체 30% 할인은 어떨까?",
                                  "request_key":str(uuid4())})
        self.assertEqual(response.status_code,201,response.text)
        self.assertIn("42.86%",response.json()["answer"])
        self.assertEqual(steps,[economy.DAILY,"store_menu_settings"])
        for fmt in ("json","pdf","docx"):
            with patch("eatlog_api.domains.ai.conversation_reports.compose",side_effect=ValueError("offline")), \
                 patch.object(httpx, "post", side_effect=httpx.ConnectError("offline")):
                saved=client.post(f"/ai/sessions/{sid}/report/{fmt}",params={"store_id":str(fixture.store)})
            self.assertEqual(saved.status_code,200)
            if fmt=="json":
                metrics={m["name"]:m for m in saved.json()["metrics"]}
                self.assertEqual(metrics["관측 평일 방문 인원"]["value"],7)
                scenario=next(m for m in metrics.values() if "매출 유지 필요" in m["name"])
                self.assertEqual(Decimal(str(scenario["value"])),Decimal("42.86"))
                self.assertEqual(scenario["classification"],"scenario")
                self.assertEqual(Decimal(str(metrics["조회 메뉴 예시 1 등록가"]["value"])),12000)
                price=next(m for m in metrics.values() if "할인 가정가" in m["name"])
                self.assertEqual(Decimal(str(price["value"])),8400)
                self.assertEqual(price["classification"],"scenario")
            elif fmt=="pdf":
                self.assertIn("42.86", "".join(p.extract_text() for p in PdfReader(BytesIO(saved.content)).pages))
            else:
                doc=Document(BytesIO(saved.content))
                self.assertIn("42.86", " ".join(c.text for t in doc.tables for r in t.rows for c in r.cells))
