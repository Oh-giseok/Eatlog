"""Merchant judgment, data boundaries and final presentation. Offline."""
import unittest
from types import SimpleNamespace

from test_ai_decision_support import evaluate
from eatlog_api.domains.ai import agent, business_decision as b, presentation, privacy


class JudgmentFlow(unittest.TestCase):
    def test_mean_drives_economic_stages_evidence_and_report(self):
        from test_ai_decision_support import BASE, PILOT
        from eatlog_api.domains.ai import external_search, conversation_reports
        plan = b.DecisionPlan(goal="매출",proposal="가격 검토",menu_name="세탁권",price_question="raise",
                              proposed_price="16000원", alternatives=[BASE,PILOT])
        d = b.Decision(plan,"16000원으로 바꿀까?",[],[])
        d.observe(b.MENU,dict(status="ok",menus=[dict(name="세탁권",price=12000,is_active=True,currency="KRW")]))
        d.observe(b.POS,dict(status="ok",popular_menu=[dict(name="세탁권",quantity=12,orders=7,currency="KRW")]))
        d.catalog=dict(product="세탁권", match="same_name", stores=4, test_stores=4,
                       mean=5000, own_to_mean=2.4, median=4000, own_to_median=3)
        result=d.evaluate()
        facts=result["verified_facts"]
        self.assertEqual(facts["reference_stress"]["minimum_units"],29)
        self.assertEqual(str(facts["catalog_comparison"]["proposed_to_mean"]),"3.20")
        text="가상 표본 평균 가격 5,000원의 2.4배입니다."
        self.assertIn(text,external_search.unavailable_answer({},text,True,facts=facts))
        self.assertNotIn("3배",external_search.unavailable_answer({},text.replace("2.4배","3배"),True,facts=facts))
        report=conversation_reports.evidence([dict(role="assistant",created_at="2026-12-16T00:00:00+09:00",
            content=text,read_views=[b.choice_view(result)])])
        self.assertIn("catalog:mean",[m["field"] for m in report["metrics"]])
        self.assertNotIn("중앙값",str(report["conversation"]))

    def test_peer_does_not_become_own_product_and_proposal_is_not_every_trial(self):
        from test_ai_decision_support import BASE, PILOT
        from eatlog_api.domains.ai import external_search, conversation_reports
        sample = dict(product="세탁권", match="similar_name", stores=4, test_stores=4,
                      median=4000, own_to_median=3)
        prior = dict(role="assistant", _slots={"decision":dict(menu_name="세탁", price_question="lower")},
                     read_views=[dict(kind="decision_options",menu="세탁",catalog_reference=sample)])
        plan = b.DecisionPlan(goal="효율",proposal="검토",menu_name="세탁권",price_question="raise",
                              proposed_price="16000원", alternatives=[BASE,dict(PILOT,scope="review",action="재구성"),PILOT])
        d = b.Decision(plan,"16000원으로 바꿀까?",[],[prior])
        self.assertEqual(plan.menu_name,"세탁")
        self.assertEqual(dict(d.menu_reads({b.MENU}))[b.MENU]["query"],"세탁")
        d.observe(b.MENU,dict(status="ok",menus=[dict(name="세탁",price=12000,is_active=True,currency="KRW")]))
        d.observe(b.POS,dict(status="ok",popular_menu=[dict(name="세탁",quantity=12,orders=7,currency="KRW")]))
        d.catalog = sample
        result = d.evaluate()
        state = b.reasoning_input(result)
        facts = dict(state["verified_facts"],price_scenario=state["price_scenario"])
        self.assertEqual(facts["item_scope"]["orders"],7)
        stages = [s.get("result") for s in state["economic_analysis"]]
        self.assertEqual(stages[1]["comparison"]["proposed_to_median"],4)
        self.assertEqual(stages[2][0]["value_gap"],8000)
        self.assertEqual(stages[4]["reference_stress"]["minimum_units"],36)
        self.assertEqual(stages[7]["status_quo"]["volume_delta_at_reference"],24)
        self.assertEqual(stages[3][0]["counter_test"],stages[7]["status_quo"]["value_test"])
        self.assertEqual([t["option"] for t in stages[4]["conditional_tests"]],[None])
        self.assertEqual(stages[7]["tradeoffs"][0]["lost_units_to_miss_revenue"],4)
        line="테스트 매장 4곳의 중앙값 4,000원보다 약 3배 수준입니다."
        floor="16000원이면 9개만 팔아도 기존 매출을 유지할 수 있습니다."
        def check(text):
            return external_search.unavailable_answer({"cause":"missing_public_subject"},text,True,facts=facts,optional=True)
        self.assertEqual(check(line+"\n"+floor),line+"\n"+floor)
        reverse="가상 표본 중앙값 4,000원으로 매출을 유지하려면 36개가 필요합니다."
        self.assertEqual(check(reverse),reverse)
        for text in ("가상 표본 중앙값 대비 제안가는 4배입니다.",
                     "기존 12개 중 9개를 팔면 매출을 유지할 수 있습니다.",
                     "16000원으로 인상할 경우 8개가 팔리면 매출은 128,000원입니다.",
                     "기존 매출을 유지하려면 판매량 감소율이 25% 이하여야 합니다.",
                     "해당 메뉴는 7건의 주문에서 12개 판매됐습니다."):
            self.assertEqual(check(text),text)
        for bad in ("가상 표본 중앙값 대비 제안가는 3배입니다.",
                    "16000원으로 인상할 경우 8개가 팔리면 매출은 140,000원입니다.",
                    "기존 매출을 유지하려면 판매량 감소율이 30% 이하여야 합니다."):
            self.assertNotIn(bad,check(bad))
        self.assertNotIn("35개",check(reverse.replace("36개","35개")))
        for bad in (line.replace("4곳","5곳"),line.replace("4,000","4,500"),line.replace("테스트","지역"),
                    "POS 주문은 12건입니다."):
            self.assertNotIn(bad,check(bad))
        view=b.choice_view(result)
        material=conversation_reports.evidence([dict(role="assistant",content="조건 검토",read_views=[view])])
        self.assertIn("가상 표본",str(material["conversation"]))
        self.assertIn("9개",str(material["conversation"]))
        d.catalog=None
        self.assertIsNone(d.evaluate()["validation"]["status_quo"]["value_test"])
        other=plan.model_copy(update={"menu_name":"세탁권"})
        b.Decision(other,"세탁권을 올릴까?",[],[prior])
        self.assertEqual(other.menu_name,"세탁권")

    def test_reassess_after_data_is_read_only(self):
        out = evaluate("운영 방향 검토")
        draft = {k:"비용과 반응을 검토" for k in b.REVIEW_FIELDS}
        draft.update(action="규격 재설계")
        boundary = privacy.ModelBoundary()
        self.assertEqual(b.add_review(out,draft,"별도 판단",boundary),0)
        self.assertEqual(b.add_review(out,dict(draft,trial_price="300원"),"규격 재설계",boundary),0)
        i=b.add_review(out,draft,"규격 재설계를 검토하세요.",boundary)
        self.assertGreater(i,0)
        b.resolve_choice(out,i,"규격 재설계를 검토하세요.")
        self.assertEqual(b.choice_view(out)["recommendation"],draft["action"])
        self.assertIsNone(out["action_plan"])

    def test_only_public_category_leaves_server(self):
        from eatlog_api.domains.ai import harness, market_comparison, external_search as es, research_evidence as ev
        from datetime import date
        product="솔빛라떼"
        message=product+" 가격 올릴까?"
        def plan(fields):
            req=harness.PublicResearchRequest(purpose="offer", required_entities=fields)
            return market_comparison.scoped_offer(message,req,es.public_terms(message),es.CONCEPTS,{},product)
        result=plan([product,"가격"])
        self.assertEqual(result.must,("라떼",))
        self.assertNotIn(product,str(result))
        self.assertTrue(result.product_digest)
        self.assertTrue(plan([product,"김가상"]).blocked)
        self.assertEqual(ev.assess(result,dict(title="라떼",excerpt="라떼 4000원"),date.today())[0],"지정 상품명 미확인")

    def test_discount_without_product_and_no_false_margin(self):
        from eatlog_api.domains.ai import external_search
        out=evaluate("모든 강좌를 60% 할인하면?",menu_name=None)
        facts=out["verified_facts"]
        self.assertEqual(facts["discount_test"]["required_multiple"],2.5)
        self.assertEqual(out["validation"]["status_quo"]["cost_ceiling_exclusive_pct"],40)
        line="60% 할인 시 매출 유지를 위해 판매량이 2.5배 필요합니다."
        self.assertIn(line,external_search.unavailable_answer({},line,True,facts=facts))
        self.assertIsNone(evaluate("100% 할인",menu_name=None)["verified_facts"]["discount_test"]["required_multiple"])
        self.assertNotIn("discount_test",evaluate("10% 할인 또는 30% 할인",menu_name=None)["verified_facts"])

    def test_generated_role_connectives_and_identity(self):
        boundary=privacy.ModelBoundary()
        for line in ("가격 민감 고객의 주문 감소 가능성","수요 감소 또는 고객 이탈 가능성",
                     "가격을 낮추지 않아도 고객이 느끼는 가치","단가를 바꾸지 않더라도 고객이 선택"):
            self.assertEqual(boundary.display(line),line)
        boundary.minimize_text("고객 이름은 김가상")
        self.assertNotIn("김가상",boundary.display("가격 김가상 고객의 주문"))

    def test_generated_advice_preserves_prose_only(self):
        for word in ("근거와","고르는","원가와","가격은","비교해","비용과","고려하는"):
            line = word + " 고객 반응을 살펴보세요."
            self.assertEqual(presentation.price_appraisal(line,privacy.ModelBoundary()),line)
        for line in ("김가상 고객 확인", "고객 이름은 근거와", "원가와 고객님", "가상 010-1234-5678"):
            self.assertFalse(presentation.price_appraisal(line,privacy.ModelBoundary()))
        boundary=privacy.ModelBoundary()
        self.assertNotEqual(boundary.minimize_text("가격은 고객 반응"), "가격은 고객 반응")
        self.assertFalse(presentation.price_appraisal("가격은 고객 반응",boundary))

    def test_display_does_not_inherit_tool_guesses(self):
        boundary = privacy.ModelBoundary()
        boundary.minimize_text("직원 이름은 김가상")
        boundary.pin_advice_people()
        boundary.minimize_text("낮춰서 고객 이탈과 비용을 비교")
        card = {"action":"가격을 낮춰서 고객 반응을 확인",
                "measure":"가격을 낮춰서 단위당 매출을 줄이는 위험"}
        self.assertEqual(boundary.display(card),card)
        for secret in ("김가상", "010-9876-5432", "test@example.invalid"):
            self.assertNotIn(secret,boundary.display("측정 기준 " + secret))
        self.assertNotIn("낮춰서",boundary.minimize_text("낮춰서 고객 이탈"))

    def test_decision_display_only_uses_verified_menu(self):
        boundary = privacy.ModelBoundary()
        outcome = evaluate("운영 검토")
        boundary.pin_advice_people()
        label = outcome["menu_name"]
        text = f"{label} 고객 반응과 가격을 고객 가치에 맞춰 검토"
        for sentence in (text, "18,500원으로 고객 가치를 높일 수 있을까요?", "주문 처리 고객 불편을 비교",
                         "방문 건수와 고객 반응을 비교하세요.", "기회가 생기면 고객 반응과 주문 수를 확인하세요."):
            boundary.minimize_text(sentence)
            self.assertEqual(presentation.decision_display(sentence,boundary,outcome),sentence)
        boundary.minimize_text(f"고객 이름은 {label}")
        self.assertNotIn(label, presentation.decision_display(text,boundary,outcome))
        self.assertNotIn("김민서",presentation.decision_display("예약을 김민서 고객에게 안내",boundary,outcome))

    def test_opinion_is_not_a_market_quote(self):
        line="시세를 떠나 다른 선택지로 옮길 위험이 있습니다."
        self.assertEqual(presentation.price_appraisal(line+" 경쟁점 가격은 낮습니다.",privacy.ModelBoundary()),line)
        self.assertFalse(presentation.price_appraisal("시세를 떠나 전국 최저가입니다.",privacy.ModelBoundary()))

    def test_reversible_advice_is_not_execution(self):
        outcome=evaluate("조건 검토",market_basis="local_offer",price_question="raise")
        self.assertTrue(outcome["guard"])
        self.assertIn(2,b.selectable(outcome))
        outcome["alternatives_as_hypotheses"][1]["blocked"]="불가능"
        self.assertNotIn(2,b.selectable(outcome))
        outcome["alternatives_as_hypotheses"][1].update(blocked=None,scope="rollout")
        self.assertNotIn(2,b.selectable(outcome))

    def test_counterfactual_reaches_synthesis_without_market(self):
        for price, lost in (("20만원",4),("30만원",7)):
            outcome=evaluate(price,proposed_price=price,market_basis="local_offer")
            stages=b.reasoning_input(outcome)["economic_analysis"]
            self.assertEqual(len(stages),8)
            self.assertTrue(stages[0]["result"]["market_uncertain"])
            comparison=stages[-1]["result"]["tradeoffs"][0]
            self.assertEqual(comparison["lost_units_to_miss_revenue"],lost)
            self.assertIsNone(comparison["contribution_unit_buffer"])
            self.assertIn("가설",comparison["challenge"])
            self.assertEqual(comparison["test_against"],stages[3]["result"][-1]["check"])

    def test_absent_demand_never_creates_a_threshold(self):
        outcome=evaluate("제안 23만원",units=None,proposed_price="23만원",market_basis="local_offer")
        for gap in outcome["validation"]["tradeoffs"]:
            self.assertNotIn("lost_units_to_miss_revenue",gap)

    def test_luna_only_for_final_business_synthesis_with_time(self):
        body=dict(model="gpt-6-luna",temperature=0.2,input=[],tool_choice="none",max_output_tokens=1200)
        for synthesis,remaining in ((None,30),({"review_price":True},5)):
            self.assertEqual(agent._model_request(body,privacy.ModelBoundary(),synthesis,remaining),body)
        final=agent._model_request(body,privacy.ModelBoundary(),{"review_price":True},20)
        self.assertNotIn("temperature",final)
        self.assertEqual(final["reasoning"]["effort"],"low")
        self.assertIn("temperature",body)

    def test_critique_uses_categories_not_text_or_amounts(self):
        from eatlog_api.domains.ai.specialist import _economic_context
        for price,direction in (("11만원","down"),("21만원","up")):
            value=evaluate(price,proposed_price=price,market_basis="local_offer")
            context=_economic_context(b.reasoning_input(value))
            self.assertEqual(context["price_direction"],direction)
            self.assertTrue(context["margin_unknown"])
            self.assertEqual(context["growth_required"],direction=="down")
            self.assertNotRegex(str(context),r"[가-힣0-9]")

    def test_bounded_snapshots_preserve_observations_and_critique(self):
        import json
        state={"economic_analysis":["stage"],"specialist_review":{"risk":"반론"}}
        payload=dict(input=[dict(type="function_call",name=b.TOOL,call_id="p"),
            dict(type="function_call_output",call_id="p",output=json.dumps(state)),
            dict(type="function_call_output",call_id="r",output=json.dumps(
                {"read":"자료","economic_decision":{"economic_analysis":["latest"]}}))],
            tools=[{"name":"r"},{"name":"s"}],tool_choice={"type":"function","name":"s"})
        wire=agent._model_request(payload,privacy.ModelBoundary(),None,15,decision=True)
        self.assertEqual(wire["tools"],[{"name":"s"}])
        self.assertEqual(len(payload["tools"]),2)
        self.assertIn("stage",payload["input"][1]["output"])
        self.assertIn("반론",wire["input"][1]["output"])
        self.assertNotIn("stage",wire["input"][1]["output"])
        self.assertIn("자료",wire["input"][2]["output"])
        self.assertIn("latest",wire["input"][2]["output"])

    def test_model_to_card_to_report(self):
        from eatlog_api.domains.ai import conversation_reports
        for question in ("인상 근거는?", "값을 내리면?", "다른 곳과 비교", "이 구성의 가치는?"):
            outcome=evaluate(question,market_basis="local_offer",price_question="assess")
            views=[]
            judgment="근거와 고객 반응을 확인하고 시험하세요."
            assessment="다른 상품을 고르는 고객이 늘 수 있습니다."
            result=agent._finalize_decision(outcome,(2,judgment),"비용도 확인하세요.",True,
                SimpleNamespace(current={}),views,privacy.ModelBoundary(),assessment=assessment)
            self.assertTrue(result.startswith(assessment+"\n"+judgment))
            self.assertTrue(result.startswith(views[0]["reason"]))
            self.assertEqual(views[0]["selected_index"],2)
            evidence=conversation_reports.evidence([dict(role="assistant",created_at="2026-12-14T10:00:00+09:00",
                                                         content=result,read_views=views)])
            text=evidence["conversation"][-1]["text"]
            self.assertIn("추천안 1",text)
            self.assertNotIn("추천안 2",text)
            self.assertIn(judgment,text)

    def test_tool_alias_does_not_destroy_final_judgment(self):
        boundary=privacy.ModelBoundary()
        boundary.pin_advice_people()
        masked=boundary.minimize_text("원가와 고객 반응")
        self.assertNotIn("원가와",masked)
        line="원가와 제공 가치를 먼저 확인하세요."
        self.assertEqual(presentation.price_appraisal(line,boundary),line)
        self.assertNotIn("원가와",boundary.minimize_text(line))
        boundary.minimize_text("직원 이름은 원가와")
        self.assertFalse(presentation.price_appraisal(line,boundary))

    def test_only_published_area_can_satisfy_repeated_city(self):
        from eatlog_api.domains.ai import harness, market_comparison as market, external_search
        vocab=external_search.CONCEPTS
        args=harness.PublicResearchRequest(purpose="offer",required_entities=["라떼","수원"])
        sources={market.PROFILE:{"store":{"is_published":True,"address":"수원시 비공개주소"}}}
        scope=market.public_scope(sources,vocab)
        def plan(message,area):
            return market.scoped_offer(message,args,(),vocab,area,"라떼")
        self.assertTrue(plan("라떼 가격 검토",{}).blocked)
        self.assertTrue(plan("가격 검토",scope).blocked)
        result=plan("라떼 가격 검토",scope)
        self.assertFalse(result.blocked)
        self.assertEqual(set(result.must),{"라떼","수원"})
        self.assertNotIn("비공개주소",str(result))
