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

from merchant_planner import openai_areas
from eatlog_api.domains.ai import agent, business_decision as b, external_search as search, privacy
from test_ai_decision_support import evaluate


class Advice(unittest.TestCase):
    def setUp(self):
        from eatlog_api.domains.ai import contacts
        # Simulate the store-scoped lookup performed before a merchant turn.
        self.enterContext(contacts.scope(contacts.Contacts(names="김가상 김민서".split())))

    def test_failure_keeps_scoped_catalog_without_authorizing_market_claims(self):
        facts=dict(catalog_reference=dict(stores=3,test_stores=3,mean=6000,own_to_mean=2),
                   reference_stress=dict(minimum_units=14,baseline_units=7))
        observation="가상 표본은 등록 메뉴 3개입니다. 표본 평균 가격은 6,000원, 현재가는 평균의 2배입니다."
        advice="지금은 인상에 반대합니다.\\n\\n" + observation
        stress="평균 가격에 같은 매출을 내려면 14개가 필요합니다."
        def check(text):
            return search.unavailable_answer(dict(cause="empty"),text,True,facts=facts,optional=True)
        self.assertEqual(check(advice+" "+stress),advice+" "+stress)
        for false_claim in ("인근 지역 평균 가격은 6,000원입니다.", "평균 가격은 7,000원입니다.",
                            "다른 매장보다 2배 비쌉니다.", stress.replace("14개","13개")):
            self.assertEqual(check(advice+" "+false_claim),advice)
        self.assertNotIn("6,000원",check("표본 평균 가격은 6,000원입니다."))

    def test_failure_preserves_verified_growth_but_not_wrong_goal_or_period(self):
        goal=dict(field="net_amount",period=dict(start_date="2026-10-01",end_date="2026-10-10"),
                  percent=20,baseline="75000",target="90000",difference="15000")
        def check(text):
            return search.unavailable_answer(dict(cause="empty"),text,True,facts=dict(growth_goal=goal),optional=True)
        text="최근 10일 순결제액은 75,000원이고, 목표액은 90,000원으로 15,000원이 더 필요합니다."
        self.assertEqual(check(text),text)
        for bad in ("최근 20일", "95,000원", "10,000원"):
            incorrect=text.replace("최근 10일" if "일" in bad else "90,000원",bad)
            self.assertNotIn(incorrect,check(incorrect))

    def test_generated_coordination_survives_display_only(self):
        boundary=privacy.ModelBoundary()
        for text in ("구성이 포함돼 있는지와 고객이 원하는 내용을 확인하세요.",
                     "새 주문을 받을 여유나 고객 반응을 확인하세요."):
            self.assertEqual(boundary.display(text), text)
        for person in ("김가상", "여유나"):
            boundary.minimize_text("고객 이름: "+person)
            self.assertNotIn(person,boundary.display("주문을 받을 "+person+" 고객 반응을 확인하세요."))

    def test_scoped_measurements_reject_wrong_roles_and_sums(self):
        facts=dict(registered_price=12000,catalog_reference=dict(stores=3,test_stores=3,mean=6000,own_to_mean=2),
                   reference_stress=dict(minimum_units="14",baseline_units="7.000"))
        def check(text):
            return search.unavailable_answer(dict(cause="empty"),text,True,facts=facts,optional=True)
        lead="가상 표본은 3개 매장으로 평균 가격은 6,000원입니다. "
        text=lead+"평균 가격인 6,000원에 판매할 경우 현재 7개 매출액 84,000원에 맞추려면 14개를 팔아야 합니다."
        self.assertEqual(check(text),text)
        for change in ("현재 8개","매출액 83,000원","13개를"):
            bad=text.replace("현재 7개" if "현재" in change else "매출액 84,000원" if "매출액" in change else "14개를",change)
            self.assertNotIn(change,check(bad))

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

    def test_lost_sample_numbers_remain_on_card_without_rewriting_text(self):
        facts=dict(registered_price=150000, catalog_reference=dict(stores=4,test_stores=4,
            match="similar_name",median=10500,own_to_median=14.29,source="eatlog_public_listings"),
            reference_stress=dict(minimum_units=172,baseline_units=12))
        lead="**인상에 반대합니다.**"
        original=lead+"\n\n가상 표본 중앙값 10,500원과 비교하면 14.29배 높습니다.\n172개가 필요합니다. https://untrusted.invalid"
        filtered=search.unavailable_answer({"cause":"missing_public_subject"},original,True,facts=facts,optional=True)
        self.assertNotIn("14.29배",filtered)
        self.assertIn(lead,filtered)
        self.assertNotIn("https",filtered)
        self.assertEqual(b.metric_mentions(original,facts),["median","multiple","reference_units"])
        self.assertNotIn("multiple", b.metric_mentions(filtered,facts))
        from test_ai_decision_support import finalize
        outcome=evaluate("가격 검토", market_basis="local_offer")
        outcome["verified_facts"].update(facts)
        text,card=finalize(outcome,filtered,failed=True)
        self.assertEqual(text,filtered)
        self.assertEqual(card["catalog_reference"],facts["catalog_reference"])
        self.assertEqual(card["reference_stress"],facts["reference_stress"])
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
        boundary.minimize_text("고객 이름: 김가상")
        self.assertNotIn("김가상",boundary.display("기본 김가상 고객을 유지하면서"))

    @patch.dict(os.environ, DEEPSEEK_ENABLED="false", TAVILY_API_KEY="fixture", OPENAI_API_KEY="fixture")
    @openai_areas("decision")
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
                schema = data["text"]["format"]["schema"]
                self.assertEqual(next(iter(props)), "price_assessment")
                assessment = dict(buyer_comparison="substitute",current_value="overpriced",direction="redesign")
                self.assertEqual(set(assessment),set(props["price_assessment"]["required"]))
                self.assertIn("price_assessment",schema["required"])
                answer=dict(answer=original,option=2,public_claims=[],redesign=None,price_assessment=assessment,display_tools=[])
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
            expected_narrative = original
            replay = agent.respond("라떼 가격 올릴까?",[],"merchant",uuid4(),uuid4())
            original = saved
            self.assertTrue(replay["answer"].startswith("**추가 인상에 반대합니다.**"))
            self.assertIn("기본 상품을 재설계하세요.",replay["answer"])
            trace = replay["_slots"]["analysis_trace"]
            self.assertEqual(trace["model_metrics"],["median","multiple","reference_units"])
            # Failed search must not splice the model's independent, internally calculated answer.
            self.assertEqual(trace["display_metrics"], trace["model_metrics"])
            self.assertEqual(replay["answer"],expected_narrative)
            self.assertEqual(replay["_slots"]["analysis_trace"]["final_assessment"]["direction"],"redesign")
            self.assertEqual(replay["read_views"][0]["catalog_reference"]["median"],4000)
            self.assertEqual(replay["read_views"][0]["catalog_reference"]["own_to_median"],2)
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
        boundary.minimize_text("고객 이름: 김민서")
        self.assertNotIn("김민서",boundary.display("김민서 고객 반응"))

    def test_untrusted_source_only_removes_its_own_claim(self):
        sources = [{"url":"https://verified.invalid/a"}]
        local = "원가를 모르면 인상은 보류하세요."
        cited = "공개 자료입니다. https://verified.invalid/a"
        bad = "평균 가격은 9만원입니다. https://unknown.invalid/q"
        text = local + " " + bad + "\n\n" + cited
        self.assertEqual(search.retain_cited_lines(text, sources), local + "\n\n" + cited)
        self.assertNotIn("9만원", search.retain_cited_lines(bad, sources))
        self.assertEqual(search.retain_cited_lines(cited, sources), cited)
        advice = "현재 가격도 다시 검토하세요！"
        self.assertEqual(search.retain_cited_lines(advice + " " + bad, sources), advice)

    @patch.dict(os.environ, DEEPSEEK_ENABLED="false", TAVILY_API_KEY="fixture", OPENAI_API_KEY="fixture")
    @openai_areas("decision")
    def test_merchant_transport_uses_one_narrative(self):
        from eatlog_api.domains.ai import harness, market_comparison
        from test_ai_decision_support import BASE

        for product, question, proposal in [
            ("수선권", "수선권 이용료를 높여도 괜찮을까요?", "repair"),
            ("필름 현상", "필름 현상 요금을 인상할까요?", "film"),
            ("화분 분갈이", "화분 분갈이 단가 올리는 건 어때?", "garden"),
            ("촬영권", "촬영권 가격을 인상할까요?", "metadata"),
            ("강습권", "강습권 가격을 인상할까요?", "partial"),
            ("수강권", "수강권 가격을 높여도 될까요?", "alternative"),
        ]:
            with self.subTest(industry=proposal):
                message = f"{product} 가격을 더 올리는 데 반대합니다. 제공 범위를 재설계하세요. 외부 시세는 확인되지 않았습니다."
                if proposal == "alternative":
                    message = "인상보다 시간대별 정원 조정과 대기 등록을 함께 검토하세요."
                steps = []
                def transport(req):
                    data = json.loads(req.content)
                    if req.url.host=="api.tavily.com":
                        return httpx.Response(200,json={"results":[]})
                    self.assertEqual(req.url.host,"api.openai.com")
                    steps.append(data)
                    if len(steps)==1:
                        params=dict(goal="수익 개선",economic_focus=["소비자 선택","기회비용"],proposal="가격 인상",price_question="raise",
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
                        outputs = [json.loads(item["output"]) for item in data["input"]
                                   if item.get("type") == "function_call_output"]
                        snapshots = [row.get("economic_decision",row) for row in outputs
                                     if isinstance(row,dict) and ("economic_analysis" in row or "economic_decision" in row)]
                        self.assertEqual(len(snapshots),1)
                        self.assertEqual(snapshots[0]["economic_focus"],["소비자 선택","기회비용"])
                        self.assertTrue(all("result" in r for r in snapshots[0]["economic_analysis"]))
                        self.assertEqual(len(snapshots[0]["economic_analysis"]),8)
                        registered = int(snapshots[0]["verified_facts"]["registered_price"])
                        self.assertIn("{{item.registered_price}}="+f"{registered:,}원",schema["properties"]["answer"]["description"])
                        answer=dict(answer=message,option=2,price_assessment=True,redesign=None,display_tools=[],
                                    public_claims=[])
                        self.assertNotIn("generic_roles",schema["properties"])
                        self.assertEqual(set(answer),set(schema["required"]))
                        if proposal == "alternative":
                            self.assertNotIn("next_step", schema["properties"])
                            revision = dict(action="시간대별 정원조정과 대기 등록", cost_or_risk="수요 불일치",
                                            benefit_hypothesis="빈자리 감소",measure="참석 인원",
                                            stop_condition="취소 증가",opportunity_cost="다른 강좌 개설")
                            answer.update(option=0,redesign=revision)
                        if proposal == "metadata":
                            del answer["option"]
                            answer["display_tools"]=False
                        if proposal == "partial":
                            answer.update(display_tools=[{}],public_claims={"url":"https://unknown.invalid"},
                                          answer=message+" 기준 금액 {{item.registered_price}}원. 직원 이름: 김가상. "
                                          "전국 평균은 9만원입니다. https://unknown.invalid")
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
                if proposal == "partial":
                    self.assertTrue(result["answer"].startswith(message+" 기준 금액 8,000원."))
                    self.assertNotIn("김가상", result["answer"])
                    self.assertNotIn("unknown.invalid", result["answer"])
                    self.assertNotIn("9만원", result["answer"])
                    trace = result["_slots"]["analysis_trace"]
                    self.assertEqual(trace["rejected_fields"], ["display_tools","public_claims"])
                    self.assertTrue(trace["render_changed"] and trace["finalization_changed"])
                    self.assertNotIn("김가상", str(trace))
                else:
                    self.assertEqual(message,result["answer"])
                card = result["read_views"][0]
                if proposal == "metadata":
                    self.assertEqual(result["_slots"]["analysis_trace"]["rejected_fields"],["display_tools","option"])
                    self.assertEqual(result["_display_tools"],[])
                    self.assertEqual(card["selected_index"],0)
                    self.assertFalse(result["confirmations"])
                elif proposal == "alternative":
                    self.assertEqual(card["selected_index"],3)
                    self.assertEqual(card["recommendation"],"시간대별 정원조정과 대기 등록")
                    self.assertEqual(b.owner_options(card)[0][1]["scope"],"review")
                    self.assertIsNone(card["experiment"])
                    self.assertFalse(result["confirmations"])
                else:
                    self.assertEqual(card["selected_index"],2)
                self.assertNotIn("권장 가격이나",result["answer"])
                self.assertLessEqual(len(steps),4)

    def test_bound_quantities_keep_natural_language_and_combined_case(self):
        from eatlog_api.domains.ai import presentation, decision_metrics
        period = dict(start_date="2026-11-01",end_date="2026-11-30",timezone="Asia/Seoul")
        goal = decision_metrics.payment_goal("순결제액을 30% 늘리려면?",dict(
            store_recorded_payments=dict(period=period,payments=[dict(currency="KRW",net_amount="1950000")]),
            store_pos_report=dict(period=period,orders_by_status={"paid":12})))
        values=decision_metrics.answer_values({"verified_facts":{"growth_goal":goal}})
        template=("일괄 할인은 권하지 않습니다.\n\n주문을 {{store_mixed.extra_orders}} 늘린다면 "
                  "전체 주문에 건당 {{store_mixed.extra_krw_per_order}}을 더 확보해야 합니다.")
        self.assertEqual(presentation.render_decision(template,values),
            "일괄 할인은 권하지 않습니다.\n\n주문을 2건 늘린다면 전체 주문에 건당 18,572원을 더 확보해야 합니다.")
        self.assertNotIn("item.orders",values)
        self.assertEqual(values["store.extra_orders_if_net_per_order_fixed"],"4건")
        self.assertEqual(presentation.render_decision("한 달에 {{item.orders}}. 인상에 반대합니다.",values),
                         "한 달에 〔수치 미확인〕. 인상에 반대합니다.")
        self.assertNotIn("99배",presentation.render_decision("평균의 99배입니다.",values))

    def test_current_turn_references_are_typed_and_public_claims_cannot_replace_advice(self):
        from eatlog_api.domains.ai import presentation, decision_metrics
        facts=dict(registered_price="5200.00",item_scope=dict(units="9.000",orders=5),
                   catalog_reference=dict(test_stores=3,stores=3,mean=4000,own_to_mean=1.3))
        values=decision_metrics.answer_values(dict(verified_facts=facts))
        text="판매 {{item.units}} · 메뉴 주문 {{item.orders}}입니다. 가상 표본 평균 {{virtual.mean}}의 {{virtual.own_to_mean}}입니다."
        self.assertEqual(presentation.render_decision(text,values),
            "판매 9개 · 메뉴 주문 5건입니다. 가상 표본 평균 4,000원의 1.3배입니다.")
        self.assertEqual(search.grounded_answer({"status":"empty"},"가짜 5,000원 https://example.org",citations_only=True),("",None))
        self.assertNotIn("4,000원",presentation.render_decision(text,{}))
        self.assertNotIn("1.3배", presentation.render_decision("등록 매장 평균의 2배", values))
        self.assertIn("1.3배", presentation.render_decision("가상 표본 평균의 2배", values))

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
        for cause in ("budget","not_run"):
            self.assertEqual(search.unavailable_answer({"cause":cause},opinion+" "+limit,True,
                facts=facts),opinion+" "+limit)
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
