"""Merchant synthesis and public evidence boundaries. No provider calls."""
import json
import os
import unittest
from decimal import Decimal
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from eatlog_api.domains.ai import agent, business_decision as b, external_search as search, privacy
from test_ai_decision_support import evaluate


class Advice(unittest.TestCase):
    def test_pos_counts_and_dates_are_checked_before_preserving_the_observation(self):
        facts = dict(period=dict(start_date="2026-01-29", end_date="2026-02-04"),
                     item_scope=dict(own_menu="구움과자", orders=3),
                     item_record=dict(orders=3), pos_units_before_refunds=7, registered_price=4000)
        def checked(text):
            return search.unavailable_answer({"cause":"missing_public_subject"}, text, True,
                                             facts=facts, optional=True)
        text = "최근 7일(2026년 1월 29일~2월 4일) POS에는 구움과자 7개가 3건의 주문에 기록됐습니다."
        self.assertEqual(checked(text), text)
        for old, new in (("29일","28일"),("7개","8개"),("3건","7건"),("구움과자","커피")):
            bad = text.replace(old, new)
            self.assertNotIn(bad, checked(bad))
        caveat = "최근 7일 POS에는 3건의 주문에서 7개가 기록됐지만, 다른 매장보다 비싼지는 알 수 없습니다."
        self.assertEqual(checked(caveat), caveat)
        self.assertNotIn("비쌉니다", checked(caveat.replace("비싼지는 알 수 없습니다", "비쌉니다")))
        self.assertEqual(checked("등록가는 2개입 4,000원입니다."), "등록가 4,000원입니다.")
        self.assertNotIn("5,000원", checked("등록가는 2개입 5,000원입니다."))

    def test_verified_price_topic_does_not_swallow_the_model_opinion(self):
        for topic in ("현재 24,000원은", "현재 등록가 24,000원은", "지금 2.4만원은"):
            text = topic + " 기본 배송료로는 부담이 크므로 추가 인상에 반대합니다."
            facts = dict(registered_price=Decimal("24000.00"))
            for cause in ("empty", "insufficient", "missing_public_subject", "timeout"):
                result = search.unavailable_answer({"cause":cause}, text, True, facts=facts, optional=True)
                self.assertIn(text, result)
            for bad in (text.replace(topic, "현재 29,000원은"),
                        "현재 24,000원은 인근 업체의 평균 가격입니다.",
                        "현재 24,000원은 다른 매장보다 3배 높습니다."):
                result = search.unavailable_answer({"cause":"empty"}, bad, True, facts=facts)
                self.assertNotIn(bad, result)

    def test_partial_pos_record_keeps_independent_assessment(self):
        facts = dict(item_record=dict(item_amount=32000))
        opinion = "기본 이용료로 보기에는 부담이 큽니다."
        text = "항목 금액은 32,000원이고 건당·개당 가격은 8,000원으로 나와, " + opinion
        result = search.unavailable_answer({"cause":"empty"}, text, True, facts=facts)
        self.assertIn(opinion, result)
        self.assertIn("32,000원", result)
        self.assertNotIn("8,000원", result)

    def test_owner_order_matches_followup_without_mutating_plan(self):
        from eatlog_api.domains.ai import workflow
        card = dict(selected_index=3, options=[dict(action=name) for name in ("유지","분리","재설계")])
        for number, name in enumerate(("재설계","유지","분리"),1):
            self.assertEqual(workflow.selected_offer(f"{number}안으로 해줘",card)["action"], name)
        self.assertEqual(card["options"][2]["action"],"재설계")
        self.assertEqual(workflow.selected_offer("1안과 2안",card),{})
        self.assertEqual(workflow.selected_offer("1번으로",dict(card,selected_index=0))["action"],"유지")

    def test_lost_sample_numbers_restore_only_trusted_measurements(self):
        facts=dict(registered_price=150000, catalog_reference=dict(stores=4,test_stores=4,
            match="similar_name",median=10500,own_to_median=14.29,source="eatlog_public_listings"),
            reference_stress=dict(minimum_units=172,baseline_units=12))
        lead="**인상에 반대합니다.**"
        original=lead+"\n\n가상 표본 중앙값 10,500원과 비교하면 14.29배 높습니다.\n172개가 필요합니다. https://untrusted.invalid"
        filtered=search.unavailable_answer({"cause":"missing_public_subject"},original,True,facts=facts,optional=True)
        self.assertNotIn("14.29배",filtered)
        fixed=b.restore_catalog_metrics(filtered,original,facts)
        self.assertTrue(fixed.startswith(lead))
        self.assertIn("가상 표본",fixed)
        self.assertEqual(b.metric_mentions(fixed,facts),["median","multiple","reference_units"])
        self.assertNotIn("https",fixed)
        self.assertEqual(b.restore_catalog_metrics(fixed,original,facts),fixed)
        line="우리 등록가 150,000원은 가상 표본 중앙값 10,500원의 14.29배입니다."
        for text in (line,line.replace("150,000","160,000")):
            result=search.unavailable_answer({"cause":"empty"},text,True,facts=facts,optional=True)
            self.assertEqual(text in result,text==line)

    def test_owner_offer_and_prose_boundaries(self):
        from eatlog_api.domains.ai import harness, market_comparison as market
        for title in ("라떼 가격 인상","라떼 시세","라떼 가격대","라떼 판매 가격"):
            req=harness.PublicResearchRequest(purpose="offer",required_entities=[title],concepts=["미확인"])
            plan=market.scoped_offer("라떼 가격 올릴까?",req,(),search.CONCEPTS,{},"라떼")
            self.assertFalse(plan.blocked)
            self.assertEqual(plan.must,("라떼",))
        for other in ("미확인역","다른상품","김가상","010-1234-5678"):
            req=harness.PublicResearchRequest(purpose="offer",required_entities=["라떼 가격 인상",other])
            self.assertTrue(market.scoped_offer("라떼 가격 올릴까?",req,(),search.CONCEPTS,{},"라떼").blocked)
        for line in ("기본 가격 민감 고객을 유지하면서", "기본 가격에 고객을 유지하면서"):
            self.assertEqual(privacy.ModelBoundary().display(line),line)
        boundary=privacy.ModelBoundary()
        boundary.minimize_text("고객 이름은 김가상")
        self.assertNotIn("김가상",boundary.display("기본 김가상 고객을 유지하면서"))

    @patch.dict(os.environ, DEEPSEEK_ENABLED="false", TAVILY_API_KEY="fixture", OPENAI_API_KEY="fixture")
    def test_optional_search_failure_keeps_the_owner_decision(self):
        from eatlog_api.domains.ai import harness, market_comparison as market
        from test_ai_decision_support import BASE
        original = "**추가 인상에 반대합니다.**\n\n가상 표본 중앙값 4,000원의 2배입니다.\n\n기본 상품을 재설계하세요."
        sample=dict(product="라떼",match="same_name",test_stores=3,stores=3,median=4000,own_to_median=2.0)
        steps=[]
        def transport(req):
            self.assertEqual(req.url.host,"api.openai.com")
            data=json.loads(req.content)
            steps.append(data)
            if len(steps)==1:
                params=dict(goal="수익",proposal="가격 검토",price_question="raise",menu_name="라떼",
                            market_basis="local_offer",alternatives=[BASE,dict(BASE,scope="review",action="기본 상품 재설계")])
                call=dict(type="function_call",name=b.TOOL,arguments=json.dumps(params),call_id="plan")
            elif data["tool_choice"]!="none":
                params=dict(purpose="offer",required_entities=["라떼","미확인역"])
                call=dict(type="function_call",name=search.TOOL,arguments=json.dumps(params),call_id="lookup")
            else:
                props=data["text"]["format"]["schema"]["properties"]
                self.assertIn("own_to_median",props["answer"]["description"])
                self.assertIn("counterargument",data["instructions"])
                self.assertIn("Do not recommend rechecking",data["instructions"])
                states = [json.loads(item["output"]) for item in data["input"]
                          if item.get("type") == "function_call_output"]
                analyses = [s.get("economic_decision",s) for s in states
                            if "economic_decision" in s or "economic_analysis" in s]
                self.assertEqual(len(analyses),1)
                self.assertEqual(len(analyses[0]["economic_analysis"]),8)
                self.assertEqual(analyses[0]["verified_facts"]["catalog_reference"]["own_to_median"],2)
                self.assertIn("status_quo",analyses[0]["economic_analysis"][-1]["result"])
                answer=dict(answer=original,option=2,next_step="review",redesign=None,price_assessment=True,display_tools=[])
                call=dict(type="message",content=[dict(type="output_text",text=json.dumps(answer))])
            return httpx.Response(200,json=dict(status="completed",output=[call]))

        dispatch,client=harness.dispatch,httpx.Client
        def read(name,*args,**kw):
            if name==b.MENU:
                return dict(status="ok",menus=[dict(name="라떼",price=8000,currency="KRW",is_active=True)])
            if name==b.POS:
                return dict(status="ok",popular_menu=[dict(name="라떼",quantity=6,orders=4,
                            min_price=8000,max_price=8000,item_amount=48000,currency="KRW")])
            if name==market.PROFILE:
                return dict(status="ok",store=dict(is_published=True,address="경기도 수원시"))
            return dispatch(name,*args,**kw)
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value=None
        with patch.object(agent.auth,"connection",return_value=db),patch.object(search,"authorize"), \
             patch.object(market,"catalog_reference",return_value=sample),patch.object(harness,"dispatch",side_effect=read), \
             patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(transport))):
            result=agent.respond("라떼 가격 올릴까?",[],"merchant",uuid4(),uuid4())
            self.assertLessEqual(len(steps),4)
            steps.clear()
            saved = original
            original = ("**추가 인상에 반대합니다.**\n\n가상 표본 중앙값 4,000원보다 2배 높습니다.\n"
                        "같은 구성으로 매출을 유지하려면 최소 12개가 필요합니다.\n\n기본 상품을 재설계하세요.")
            replay = agent.respond("라떼 가격 올릴까?",[],"merchant",uuid4(),uuid4())
            original = saved
            self.assertTrue(replay["answer"].startswith("**추가 인상에 반대합니다.**"))
            self.assertIn("기본 상품을 재설계하세요.",replay["answer"])
            self.assertEqual(replay["_slots"]["analysis_trace"]["display_metrics"],["median","multiple","reference_units"])
            self.assertEqual(replay["read_views"][0]["reference_stress"]["minimum_units"],"12")
        self.assertEqual(result["answer"],original)
        trace=result["_slots"]["analysis_trace"]
        self.assertEqual(trace["searches"],0)
        self.assertEqual(trace["search_status"],"missing_public_subject")
        self.assertEqual(trace["model_metrics"],["median","multiple"])
        self.assertEqual(trace["display_metrics"],trace["model_metrics"])
        self.assertFalse(trace["text_changed"])
        self.assertEqual(result["read_views"][0]["item_scope"]["orders"],4)
        self.assertLessEqual(len(steps),4)

    def test_catalog_ratio_is_conditional_on_its_source(self):
        facts = {"catalog_reference":dict(own_to_median=3.25,test_stores=2)}
        sentence = "가상 표본 중앙값의 약 3.25배라 일반 구성이라면 가격 저항이 클 수 있습니다."
        def checked(line):
            return search.unavailable_answer({"cause":"empty"},line,True,facts=facts)
        self.assertIn(sentence,checked(sentence))
        self.assertNotIn("배",checked(sentence.replace("가상","지역")))
        self.assertNotIn("배",checked(sentence.replace("3.25","4.00")))
    def test_missing_quotes_keep_judgment_and_paragraphs(self):
        text = ("가격을 올리기보다 주변 유사 상품 가격을 확인하는 편이 낫습니다.\n\n"
                "비교 가능한 가격 사례를 먼저 검토하는 편이 낫습니다. 외부 가격을 확인하지 못했습니다.")
        self.assertEqual(search.unavailable_answer({"cause":"empty"}, text, True, facts={"registered_price":7000}), text)
        for claim in ("주변 가격은 8만원이니 가격을 확인하세요.", "외부 가격이 낮으니 가격을 확인하세요."):
            self.assertNotIn(claim, search.unavailable_answer({"cause":"empty"},claim,True))

    def test_preserve_distinct_measures_and_modifier(self):
        facts = dict(registered_price=7000,item_comparison={"per_unit":7000},
                     item_record={"orders":3,"item_amount":35000},pos_units_before_refunds=5)
        text = "등록 가격은 7,000원이고 POS에는 3건 주문·5개 판매, 항목 금액 35,000원이 기록됐습니다."
        self.assertIn(text,search.unavailable_answer({},text,True,facts=facts))
        self.assertNotIn("9건",search.unavailable_answer({},text.replace("3건","9건"),True,facts=facts))
        boundary = privacy.ModelBoundary()
        for line in ("가격 민감 고객 이탈 위험", "필요하면 고객 반응을 살피세요.", "먼저 고객 가치를 검토하세요."):
            self.assertEqual(boundary.display(line),line)
        boundary.minimize_text("고객 이름은 김민서")
        self.assertNotIn("김민서",boundary.display("김민서 고객 반응"))

    @patch.dict(os.environ, DEEPSEEK_ENABLED="false", TAVILY_API_KEY="fixture", OPENAI_API_KEY="fixture")
    def test_merchant_transport_uses_one_narrative(self):
        from eatlog_api.domains.ai import harness, market_comparison
        from test_ai_decision_support import BASE

        for product, question, proposal in [
            ("수선권", "수선권 이용료를 높여도 괜찮을까요?", "repair"),
            ("필름 현상", "필름 현상 요금을 인상할까요?", "film"),
            ("화분 분갈이", "화분 분갈이 단가 올리는 건 어때?", "garden"),
        ]:
            with self.subTest(industry=proposal):
                message = f"{product} 가격을 더 올리는 데 반대합니다. 제공 범위를 재설계하세요. 외부 시세는 확인되지 않았습니다."
                steps = []
                def transport(req):
                    data = json.loads(req.content)
                    if req.url.host=="api.tavily.com":
                        return httpx.Response(200,json={"results":[]})
                    self.assertEqual(req.url.host,"api.openai.com")
                    steps.append(data)
                    if len(steps)==1:
                        params=dict(goal="수익 개선",proposal="가격 인상",price_question="raise",
                            menu_name=product,market_basis="local_offer",
                            alternatives=[BASE,dict(BASE,scope="review",action="구성 재설계")])
                        call=dict(type="function_call",name=b.TOOL,arguments=json.dumps(params),call_id="plan")
                    elif data.get("tool_choice")!="none":
                        params=dict(purpose="offer",required_entities=[product])
                        call=dict(type="function_call",name=search.TOOL,arguments=json.dumps(params),call_id="search")
                    else:
                        schema=data["text"]["format"]["schema"]
                        self.assertNotIn("judgment",schema["properties"])
                        self.assertEqual(data["tools"],[])
                        self.assertIn("status_quo",str(data["input"]))
                        self.assertIn("forgone_benefits",str(data["input"]))
                        self.assertIn("registered_matches_all_pos_units",str(data["input"]))
                        answer=dict(answer=message,option=2,price_assessment=True,next_step="review",display_tools=[])
                        self.assertEqual(set(answer),set(schema["required"]))
                        call=dict(type="message",content=[dict(type="output_text",text=json.dumps(answer))])
                    return httpx.Response(200,json=dict(status="completed",output=[call]))

                def read(name,*args,**kw):
                    if name==b.MENU:
                        return dict(status="ok",menus=[dict(name=product,price=8000,currency="KRW",is_active=True)])
                    if name==market_comparison.PROFILE:
                        return dict(status="ok",store=dict(is_published=True,address="경기도 수원시"))
                    if name==b.POS:
                        return dict(status="ok",popular_menu=[dict(name=product,quantity=6,orders=4,
                            min_price=8000,max_price=8000,item_amount=48000,currency="KRW")])
                    return dispatch(name,*args,**kw)

                dispatch,client=harness.dispatch,httpx.Client
                db=MagicMock()
                db.__enter__.return_value.execute.return_value.fetchone.return_value=None
                with patch.object(agent.auth,"connection",return_value=db),patch.object(search,"authorize"), \
                     patch.object(harness,"dispatch",side_effect=read), \
                     patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(transport))):
                    result=agent.respond(question,[],"merchant",uuid4(),uuid4())
                self.assertIn(message.split(".")[0],result["answer"])
                self.assertEqual(result["read_views"][0]["selected_index"],2)
                self.assertNotIn("권장 가격이나",result["answer"])
                self.assertLessEqual(len(steps),4)

    def test_public_measure_is_not_an_identity(self):
        from eatlog_api.domains.ai import harness, research_evidence as evidence
        for subject in ("서빙로봇", "냉각기", "포장기"):
            message = f"비용을 줄이기 위해 {subject}을 도입할까?"
            for extra, expected in (("도입 비용","cost"), ("월 렌탈료","monthly")):
                req = harness.PublicResearchRequest(purpose="case", required_entities=[subject, extra])
                plan = evidence.plan_request(message, req, (), search.CONCEPTS)
                self.assertFalse(plan.blocked)
                self.assertIn(subject, plan.must)
                self.assertIn(expected, plan.requirements)
            req = harness.PublicResearchRequest(purpose="case", required_entities=[subject, "김가상"])
            self.assertTrue(evidence.plan_request(message, req, (), search.CONCEPTS).blocked)

    def test_verified_calculation_and_disagreement_survive_failure(self):
        outcome = evaluate("20만원", proposed_price="20만원")
        facts = dict(outcome["verified_facts"],price_scenario=outcome["price_scenario"])
        sentence = "20만원이면 매출 유지를 위해 최소 11개가 필요합니다."
        opinion = "판매량이 줄어들 위험이 있어 확대에 반대합니다."
        result = search.unavailable_answer({"cause":"empty"}, sentence+" "+opinion,True,facts=facts)
        self.assertIn("최소 9개", result)
        self.assertIn(opinion, result)
        self.assertNotIn("11개",result)
        self.assertNotIn("9개",search.unavailable_answer({"cause":"empty"},
            sentence.replace("20만원","40만원"),True,facts=facts))

    def test_no_duplicate_control_and_foregone_opportunity(self):
        from test_ai_decision_support import PILOT
        for goal in ("주말 수업 증설", "야간 배송 확대", "가공 공정 자동화"):
            outcome = evaluate(goal, goal=goal, menu_name=None, alternatives=[
                dict(PILOT,action=goal), dict(PILOT,action=goal.replace(" ","")),
                dict(PILOT,action="운영 방식 재설계",scope="review")])
            state = b.reasoning_input(outcome)
            self.assertEqual(len(state["alternatives_as_hypotheses"]),2)
            control = state["economic_analysis"][-1]["result"]["status_quo"]
            self.assertEqual([v["option_index"] for v in control["forgone_benefits"]],[1,2])
            self.assertNotIn("recommended_trial",state["validation"])

    def test_one_incorrect_observation_preserves_reasoning(self):
        from eatlog_api.domains.ai import research_evidence as evidence
        facts = {"registered_price": 8200}
        text = "등록가는 9,500원이고 현재 구성이라면 재설계가 더 낫습니다."
        self.assertEqual(evidence.correct_observations(text, facts), text.replace("9,500","8,200"))
        for line in ("다른 매장의 등록가는 9,500원입니다.", "등록가는 9,500원이라고 가정합니다.",
                     "별도 구성의 등록가는 9,500원입니다."):
            self.assertEqual(evidence.correct_observations(line,facts),line)

    def test_request_for_quotes_survives_missing_market(self):
        from eatlog_api.domains.ai import research_evidence as evidence
        advice = "인근의 유사 서비스 가격을 확인한 뒤 투자 여부를 판단하세요."
        self.assertTrue(evidence.local_claim(advice, []).admissible)
        self.assertFalse(evidence.local_claim("인근 서비스 가격이 2만원으로 확인됐습니다.", []).admissible)

    def test_search_audit_is_specific(self):
        def source(i, text):
            return {"title":"장비 사양", "excerpt":text, "url":f"https://example.org/{i}"}
        rows = [source(1,"요금 미정"), source(2,"월 45,000원"), source(2,"월 45,000원")]
        reasons = []
        kept = search.rerank(rows,"offer",(),date.today(),False,
                             excluded=lambda i,row,reason:reasons.append((i,reason)))
        self.assertEqual(kept,[rows[1]])
        self.assertEqual(reasons,[(1,"missing_currency"),(3,"duplicate")])

    def test_wrong_external_figures_never_become_a_local_claim(self):
        for text in ("시세는 40만원이지만 확인되지 않았습니다.",
                     "외부 자료가 확인되지 않아도 전국 최저가입니다."):
            result = search.unavailable_answer({"cause":"insufficient"},text,True,
                                               facts={"registered_price":200})
            self.assertNotIn(text,result)

    def test_schema_does_not_drop_real_title_fields(self):
        data = {"title":"Sample", "properties":{"title":{"title":"Title","type":"string"}},
                "required":["title"], "additionalProperties":False}
        agent._compact_schema(data)
        self.assertEqual(data,{"properties":{"title":{"type":"string"}},
                              "required":["title"], "additionalProperties":False})

    def test_split_numeric_claim_without_losing_valuation(self):
        facts = dict(registered_price="8000", pos_units_before_refunds=6,
                     item_record=dict(min_price=8000, max_price=8000, orders=4, item_amount=48000))
        facts["item_comparison"] = b.item_comparison(facts)
        opinion = "일반적인 한 잔으로 보기에는 이례적입니다."
        limit = "외부 가격이 확인되지 않아 지역 시세 비교도 할 수 없습니다."
        text = "항목 금액은 48,000원이고 건당·개당 가격은 8,000원으로 나와, " + opinion + " " + limit
        result = search.unavailable_answer({"cause":"insufficient"}, text, True, [], facts=facts)
        self.assertIn(opinion, result)
        self.assertIn(limit, result)
        self.assertNotIn("건당·개당", result)
        self.assertNotIn("검색 자료에서", result)
        self.assertIn("48,000원",result)
        self.assertIn("개당 평균 항목 금액은 8,000원",result)
        self.assertNotIn("건당",result)

    def test_units_and_orders(self):
        def basis(n, high):
            return b.item_comparison(dict(registered_price=7500, pos_units_before_refunds=n,
                item_record=dict(orders=2, item_amount=30000, min_price=7500, max_price=high)))
        self.assertEqual(basis(4,7500)["per_unit"], Decimal(7500))
        self.assertEqual(basis(4,7500)["per_order"], Decimal(15000))
        self.assertTrue(basis(4,7500)["registered_matches_all_pos_units"])
        self.assertFalse(basis(4,8500)["registered_matches_all_pos_units"])
        self.assertNotIn("per_unit",basis(0,7500))
        self.assertNotIn("registered_matches_all_pos_units",basis(4,None))

    def test_complete_answer_is_not_reassembled(self):
        for goal in ("세탁소 배달 구독료 조정","공방 재료비와 수강료 검토","꽃집 정기 배송 단가 평가"):
            outcome = evaluate(goal, goal=goal, price_question="raise",market_basis="local_offer")
            views=[]
            text="추가 인상에 반대합니다. 현재 구성의 가치를 먼저 개선하세요."
            result = agent._finalize_decision(outcome,(2,None),text,True,
                SimpleNamespace(current={}),views,privacy.ModelBoundary(),assessment=True)
            self.assertEqual(result,text)
            self.assertEqual(views[0]["selected_index"],2)
            self.assertIn(views[0]["reason"],text)
            from eatlog_api.domains.ai import conversation_reports
            stored = conversation_reports.evidence([dict(role="assistant",created_at="2026-12-15T14:00:00+09:00",
                                                          content=result,read_views=views)])
            self.assertIn("추천안 1",stored["conversation"][-1]["text"])
            self.assertNotIn("추천안 2",stored["conversation"][-1]["text"])
            self.assertTrue(stored["conversation"][-1]["text"].startswith(text))
