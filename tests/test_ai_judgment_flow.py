"""Merchant judgment, data boundaries and final presentation. Offline."""
import unittest
from types import SimpleNamespace

from test_ai_decision_support import evaluate
from eatlog_api.domains.ai import agent, business_decision as b, presentation, privacy


class JudgmentFlow(unittest.TestCase):
    def setUp(self):
        from eatlog_api.domains.ai import contacts
        # Simulate the store-scoped lookup performed before a merchant turn.
        self.enterContext(contacts.scope(contacts.Contacts(names="김대로 김가상 김민서 강민이나 김이나 김가은 이하나".split())))

    def test_openai_receives_complete_evidence_during_research_and_synthesis(self):
        import json
        from copy import deepcopy
        from eatlog_api.domains.ai import external_search

        outcome = evaluate("20만원 8만원 19만원", proposed_price="20만원", unit_cost="8만원",
                           new_unit_cost="19만원", economic_focus=["게임이론"])
        original = deepcopy(outcome)
        state = b.reasoning_input(outcome)
        self.assertEqual(state["economic_analysis"], outcome["economic_analysis"])
        self.assertEqual(state["price_scenario"], outcome["price_scenario"])
        payload = dict(model="fixture", tools=[], input=[
            dict(type="function_call", name=b.TOOL, call_id="p", arguments="{}"),
            dict(type="function_call_output", call_id="p", output=json.dumps(state, default=str))])
        for final in (False, True):
            payload["tool_choice"] = "none" if final else {"type":"function", "name":external_search.TOOL}
            request = agent._model_request(payload, privacy.ModelBoundary(), outcome if final else None,
                                           30, decision=True)
            wire = json.loads(request["input"][-1]["output"])
            self.assertEqual(wire["economic_focus"], ["게임이론"])
            self.assertEqual(wire["price_scenario"]["scenarios"],
                             json.loads(json.dumps(original["price_scenario"]["scenarios"], default=str)))
            self.assertEqual(len(wire["economic_analysis"]), 8)
            for stage, raw in zip(wire["economic_analysis"], original["economic_analysis"], strict=True):
                self.assertEqual(stage["stage"], raw["stage"])
                self.assertEqual(stage["result"], json.loads(json.dumps(raw["result"], default=str)))
        self.assertEqual(outcome, original)
        b.resolve_choice(outcome, 0, "후속 판단")
        self.assertNotIn("후속 판단", json.dumps(b.reasoning_input(outcome), default=str, ensure_ascii=False))

    def test_advice_fields_keep_aggregate_language_without_creating_aliases(self):
        lines = [
            "재구매 고객 유지", "기존 고객", "잠재 고객", "신규 고객", "단골 고객",
            "고객 반응", "고객 만족도", "고객 만족도와 고객 방문 수",
            "타 매장과 비교하면 고객 선택의 이유가 보입니다.",
            "효과가 생길 가능성이 있지만 고객 반응을 예측할 수 없습니다.",
            "구매 이력이 없는 고객에게 안내하세요.", "유입 경로와 고객 반응을 살펴보세요.",
            "고객 반응을 살피고 고객 이탈을 줄이세요.", "가격 저항과 고객 이탈을 비교하세요.",
            "선택한 구성이나 직원 만족도를 점검하세요.",
            "원가가 안정돼도 고객 반응이 약하면 중단하세요.",
            "운영 여건과 고객 반응을 비교하세요.",
        ]
        boundary = privacy.ModelBoundary()
        from unittest.mock import patch
        with patch.object(privacy.ModelBoundary, "_alias_person", side_effect=AssertionError):
            self.assertEqual(boundary.display(lines), lines)
            self.assertNotIn("김가상", boundary.display("김가상 고객 방문"))

    def test_advice_and_card_share_name_evidence_but_not_weak_guesses(self):
        text = "고객 반응을 살피세요. 김가상 고객의 연락처는 010-0000-1234입니다."
        card = {"measure": "김가상", "note": "담당자 이름은 김가상입니다. sample@example.invalid"}
        parts = [text, card, "가상대로 999 102동 301호", "신규 고객 유입"]
        result = presentation.decision_display(parts, privacy.ModelBoundary(), evaluate("운영"))
        self.assertTrue(result[0].startswith("고객 반응을 살피세요."))
        self.assertEqual(result[-1], parts[-1])
        for protected in ("김가상", "010-0000-1234", "sample@example.invalid", "가상대로", "301호"):
            self.assertNotIn(protected, str(result))
            self.assertNotIn(protected, str(privacy.ModelBoundary().responses({"input": parts})))

    def test_coordinated_nouns_survive_before_alias_cleanup(self):
        lines = [
            "유사 이름 표본은 동일한 상품이나 고객의 지불 의사를 증명하지 않습니다.",
            "현재 자료로는 좌석·조리 여력이나 고객 반응을 확인할 수 없습니다.",
            "변경된 일정이나 직원 만족도를 비교하세요.",
            "필요한 예산이나 회원의 구매 빈도를 검토하세요.",
        ]
        boundary = privacy.ModelBoundary()
        card = {"measure": lines, "cost_or_risk": lines[1]}
        self.assertEqual(boundary.display(card), card)
        self.assertEqual(presentation.decision_display(card, boundary, evaluate("운영 검토")), card)
        for line in lines:
            self.assertEqual(privacy.ModelBoundary().responses({"input": line})["input"], line)

    def test_coordination_does_not_override_identity_signals(self):
        line = "선택한 강민이나 고객 반응을 확인하세요."
        for name in ("강민", "강민이나"):
            boundary = privacy.ModelBoundary()
            boundary.minimize_text("고객 이름: " + name)
            boundary.pin_advice_people()
            self.assertNotIn(name, boundary.display(line))
            self.assertNotIn(name, str(privacy.ModelBoundary().display([line, "직원 이름: " + name])))
        for name, text in [
            ("김이나", "선택한 김이나 고객 반응을 확인하세요."),
            ("김가은", "방문한 김가은 고객의 주문 건수"),
            ("이하나", "방문한 이하나 고객의 주문 건수"),
            ("강민이나", "강민이나 고객 반응을 확인하세요."),
            ("강민이나", "선택한 강민이나 고객님에게 안내하세요."),
            ("강민이나", "선택한 강민이나 고객 예약을 확인하세요."),
            ("김가상", "동일한 상품이나 고객 이름: 김가상"),
        ]:
            self.assertNotIn(name, privacy.ModelBoundary().display(text))

    def test_display_preserves_connected_prose_and_card_metrics(self):
        lines = [
            "가격을 정당화할 구성이나 고객 반응의 근거가 없습니다.",
            "다른 상품을 고를 수 있는 고객에게는 부담입니다.",
            "다른 식사와 비교하면 고객이 추가로 지출할 이유가 필요합니다.",
            "판매 가능성이 있지만 고객 반응을 확인하세요.",
            "다른 방법도 있습니다. 반대로 직원 한 명은 여러 일을 합니다.",
            "운반을 도울 수 있지만 고객 응대나 정리까지 직원 한 명을 대체하지 못합니다.",
            "장비가 줄여주는 직원 업무시간을 측정하세요.",
            "수익을 개선할 수 없는 회원에게는 부담이 됩니다.",
        ]
        boundary = privacy.ModelBoundary()
        card = {"action": lines, "measure": "반응", "benefit": "구성이나 가치를 설명합니다."}
        self.assertEqual(presentation.decision_display(card, boundary, evaluate("가격 검토")), card)
        self.assertEqual(boundary.display("\n".join(lines)), "\n".join(lines))

    def test_coordinated_comparison_keeps_both_sides_on_wire_and_display(self):
        text = "평일 할인과 직원 추가 채용 중 어느 쪽이 유리한지 살펴보세요."
        boundary = privacy.ModelBoundary()
        self.assertEqual(boundary.display(text),text)
        self.assertEqual(text,boundary.responses({"input":text})["input"])
        self.assertNotIn("김가상",boundary.display(text.replace("할인과","김가상")))
        boundary.minimize_text("직원 이름: 할인")
        boundary.pin_advice_people()
        self.assertNotIn("할인과",boundary.display(text))

    def test_display_grammar_never_exempts_identified_people_or_outbound_requests(self):
        for name in ("김가상", "반응", "비교하면", "줄여주는"):
            b = privacy.ModelBoundary()
            b.minimize_text("직원 이름: " + name)
            b.pin_advice_people()
            for text in (f"가격과 {name} 고객이 방문", f"장비가 {name} 직원 업무", f"고객 {name}의 방문"):
                self.assertNotIn(name, b.display(text))
        b = privacy.ModelBoundary()
        for key in ("고객 이름: 반응", "직원 반응님", "고객: 반응의 방문"):
            self.assertNotIn("반응", str(b.display(["고객 반응의 변화", key])))
        self.assertNotIn("김가상", b.display("김가상 고객이 예약했습니다."))
        self.assertNotIn("김대로", b.display("김대로 직원 한 명이 방문했습니다."))
        for punctuation in ".!?。！？":
            text = "직원 이름: 김가상" + punctuation
            self.assertNotIn("김가상", privacy.ModelBoundary().display(text))
            self.assertNotIn("김가상", privacy.ModelBoundary().responses({"input":text})["input"])
        self.assertIn("비교하면", b.responses({"input":"다른 상품과 비교하면 고객이 방문"})["input"])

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
        self.assertNotIn("similar_name",str(state))
        self.assertEqual(facts["catalog_reference"]["product"],"세탁권")
        self.assertEqual(b.choice_view(result)["catalog_reference"]["match"],"similar_name")
        self.assertNotIn("Name the match level",b.answer_focus(result))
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

    def test_new_comparison_is_independent_and_cannot_authorize_a_trial(self):
        out = evaluate("운영 방향 검토")
        original = list(out["alternatives_as_hypotheses"])
        row = {k:"운영 부담 변화" for k in b.REVIEW_FIELDS}
        row.update(action="서비스 세분화")
        boundary = privacy.ModelBoundary()
        for bad in (row, dict(row,action="비용 조정",trial_price="300원"),
                    dict(row,action="변경 완료"),dict(row,action="예약자 010-1234-5678")):
            out = evaluate("운영 방향 검토")
            index = b.revise_options(out,[row,bad],boundary)
            self.assertEqual(out["alternatives_as_hypotheses"],original+[dict(row,scope="review")])
        self.assertEqual(index,len(original)+1)
        b.resolve_choice(out,index,"기본 서비스와 부가 혜택을 분리하세요.")
        card = b.choice_view(out)
        self.assertEqual(len(card["options"]),len(original)+1)
        self.assertEqual(card["recommendation"],row["action"])
        self.assertIsNone(card["experiment"])

    def test_proposals_follow_evidence_and_keep_numeric_hypotheses(self):
        from eatlog_api.domains.ai import harness
        tool = next(t for t in harness.definitions("merchant",decision=True) if t["name"]==b.TOOL)
        self.assertNotIn("alternatives",str(tool["parameters"]))
        decision = b.Decision(b.DecisionPlan(goal="수요 검토",proposal="가격 변경"),"가격을 바꿀까?",[])
        snapshot = decision.evaluate()
        self.assertEqual(len(snapshot["economic_analysis"]),8)
        self.assertFalse(snapshot["alternatives_as_hypotheses"])
        self.assertIn("alternatives",b.appraisal_schema(snapshot)["format"]["schema"]["properties"])
        boundary = privacy.ModelBoundary()
        draft = dict(option=1,alternatives=[dict(action="2주간 구성 시험",scope="pilot",
            benefit_hypothesis="구매 전환",cost_or_risk="운영 부담",measure="구매량",stop_condition="구매량 감소")])
        out=b.simulate_options(decision,draft,snapshot,boundary)
        self.assertEqual(out["alternatives_as_hypotheses"][0]["action"],"2주간 구성 시험")
        self.assertEqual(len(out["economic_analysis"]),8)
        self.assertIn("2주간 구성 시험",str(out["economic_analysis"]))
        self.assertEqual(b.revise_options(out,[{"action":"변경 완료"},{"action":"3일간 시험"}],boundary),0)
        self.assertEqual(out["alternatives_as_hypotheses"][-1]["action"],"3일간 시험")
        self.assertIsNone(out["action_plan"])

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
        # 2026-12-16 결정: 매장 고유 메뉴명은 공개 자료에 나오지 않으므로 일반 시세(라떼)를 근거로 쓰고 한계를 붙인다.
        self.assertFalse(result.product_digest)
        self.assertEqual(result.category_basis,"라떼")
        self.assertTrue(plan([product,"김가상"]).blocked)
        self.assertNotEqual(ev.assess(result,dict(url="https://example.com/a",title="라떼",excerpt="라떼 4000원"),date.today())[0],"지정 상품명 미확인")

    def test_offer_measure_is_not_part_of_the_subject(self):
        from eatlog_api.domains.ai import external_search as es, research_evidence as ev
        def plan(subject):
            message = "라떼 한 잔의 가격 조사"
            return ev.build(message, [], [subject], "offer", False, es.public_terms(message), es.CONCEPTS)
        self.assertEqual(plan("라떼 가격").must, ("라떼",))
        self.assertFalse(plan("라떼 가격").blocked)
        self.assertEqual(plan("라떼가격").must, ("라떼",))
        self.assertFalse(plan("라떼가격").blocked)
        self.assertTrue(plan("라떼요금").blocked)
        self.assertTrue(plan("김가상가격").blocked)
        self.assertTrue(plan("김가상 가격").blocked)
        self.assertTrue(plan("라떼 김가상 가격").blocked)

    def test_spaced_store_menu_searches_only_generic_menu(self):
        # 띄어 쓴 매장 메뉴명도 끝의 일반 메뉴 단어만 밖으로 나가고, 일반 시세와 비교했다는 표시가 남는다.
        from eatlog_api.domains.ai import harness, market_comparison, external_search as es
        product="홍수 파스타"
        message=product+" 가격이 적당한지 주변이랑 비교해줘"
        def plan(fields, scope=None):
            req=harness.PublicResearchRequest(purpose="offer", required_entities=fields)
            return market_comparison.scoped_offer(message,req,es.public_terms(message),es.CONCEPTS,scope or {},product)
        result=plan([product])
        self.assertFalse(result.blocked)
        self.assertEqual(result.must,("파스타",))
        self.assertEqual(result.category_basis,"파스타")
        self.assertNotIn("홍수",str(result))
        self.assertIn("product:category_basis",result.diagnostics)
        self.assertEqual(plan([product],{"area":"수원"}).must,("파스타","수원"))
        # 확인되지 않은 다른 이름이 함께 오면 막힌다.
        self.assertTrue(plan([product,"김가상"]).blocked)
        # 일반 메뉴 단어로 끝나지 않는 이름은 그대로 막힌다.
        other="홍수 특선"
        req=harness.PublicResearchRequest(purpose="offer", required_entities=[other])
        self.assertTrue(market_comparison.scoped_offer(other+" 가격 비교해줘",req,(),es.CONCEPTS,{},other).blocked)

    def test_general_purpose_price_question_without_bound_menu(self):
        # 앱 로그 재현: 모델이 purpose=general, 추가 concepts 2개를 보내고 서버가 매장 메뉴를 묶지 않은 경우.
        from eatlog_api.domains.ai import harness, market_comparison, external_search as es
        message="홍수 파스타 가격이 적당한지 주변이랑 비교해서 워드로 저장해줘"
        def plan(fields, purpose="general", text=message):
            req=harness.PublicResearchRequest(purpose=purpose, required_entities=fields, concepts=["시장 가격","경쟁 매장"])
            return market_comparison.scoped_offer(text,req,es.public_terms(text),es.CONCEPTS,{},None)
        result=plan(["홍수 파스타"])
        self.assertFalse(result.blocked)
        self.assertEqual(result.must,("파스타",))
        self.assertNotIn("홍수",str(result))
        # 가격 질문이 아니면 general 요청을 가격 비교로 바꾸지 않는다.
        self.assertTrue(plan(["홍수 파스타"],text="홍수 파스타 후기 찾아줘").blocked)
        # 앱 2차 로그 재현: 대상을 2개로 쪼개 보내도 메시지에서 찾은 일반 메뉴로만 검색한다.
        split=plan(["홍수 파스타","주변 파스타 가격"])
        self.assertEqual(split.must,("파스타",))
        self.assertNotIn("홍수",str(split))
        # 메시지에 없는 이름이 섞이면 여전히 막힌다.
        self.assertTrue(plan(["김가상 파스타"]).blocked)
        # 일반 메뉴만 말해도 그 단어로 검색한다.
        self.assertEqual(plan(["매장 파스타"],text="우리 매장 파스타 가격이 적당한지 비교해줘").must,("파스타",))
        # 메뉴 이름이 없으면 여전히 막힌다.
        self.assertTrue(plan(["매장 메뉴"],text="우리 매장 메뉴 가격이 적당한지 비교해줘").blocked)

    def test_category_basis_adds_limitation_line(self):
        # 일반 시세로 비교한 결과에는 서버가 한계 문장을 붙인다(매장 메뉴명은 넣지 않는다).
        from eatlog_api.domains.ai import external_search as es
        src={"url":"https://example.com/a","title":"수원 파스타 가격","excerpt":"파스타 15,000원","published_date":"2026-12-01"}
        result={"status":"ok","public_evidence":[src],"category_basis":"파스타"}
        answer,_=es.grounded_answer(result,"주변 파스타는 15,000원 수준입니다. https://example.com/a")
        self.assertIn("일반 파스타 가격과 비교했습니다",answer)
        self.assertNotIn("홍수",answer)

    def test_own_price_judgment_reads_store_menu(self):
        # 앱 재현(12-17 09:45): '순대국 가격이 적당한지'는 '우리 매장' 없이도 매장 메뉴 가격을 함께 읽어야 한다.
        from eatlog_api.domains.ai import external_search as es
        for message in ("순대국 가격이 적당한지 주변이랑 비교해서 워드로 저장해줘", "파스타 가격 올릴까?"):
            self.assertEqual(es.store_research_reads(message), frozenset({"store_menu_settings"}), message)
        for message in ("주변 파스타 가격대 알려줘", "요즘 외식 물가 동향 알려줘"):
            self.assertEqual(es.store_research_reads(message), frozenset(), message)

    def test_store_area_and_suffix_menu_are_found(self):
        # 앱 재현(12-17 09:49): 용인 매장의 '한방순대국'을 '순대국'으로 물으면 지역과 등록 가격을 못 찾았다.
        from eatlog_api.domains.ai import market_comparison as mc, external_search as es
        from test_ai_decision_support import BASE, PILOT
        store={"is_published":True,"address":"경기도 용인시 기흥구 보라동"}
        self.assertEqual(mc.public_scope({mc.PROFILE:{"store":store}},es.CONCEPTS),{"area":"용인"})
        plan=b.DecisionPlan(goal="수익",proposal="가격 검토",menu_name="순대국",alternatives=[BASE,PILOT])
        def menus(*names):
            d=b.Decision(plan,"순대국 가격이 적당한지 주변이랑 비교해줘",[],[])
            d.observe(b.MENU,dict(status="ok",menus=[dict(name=n,is_active=True,price="13000",currency="KRW") for n in names]))
            return [r["name"] for r in d.active_product()]
        self.assertEqual(menus("한방순대국","홍수 파스타"),["한방순대국"])
        self.assertEqual(menus("순대국","한방순대국"),["순대국"])  # 정확히 같은 이름이 우선
        self.assertEqual(menus("한방순대국","얼큰순대국"),[])        # 여럿이면 고르지 않는다

    def test_loose_menu_quote_for_benchmark(self):
        # V107: 단위가 빠진 가격은 게시일 기준 참고로만 보존한다. 다른 지역·판매처 불명은 뺀다.
        from datetime import date
        from eatlog_api.domains.ai import market_comparison as mc
        today=date(2026,12,17)
        good={"url":"https://example.com/a","title":"용인 순대국 맛집 '연탄순대국밥'","excerpt":"연탄순대국밥 (기본 / 순대만): 11,000원","published_date":"2026-10-09"}
        rows=mc.quotes([good],"용인","순대국",today)
        self.assertEqual([(r["seller"],r["price"],r["unit"]) for r in rows],[("연탄순대국밥",11000,"단위 미확인")])
        self.assertEqual(rows[0]["date_basis"],"post_month")
        self.assertFalse(rows[0]["comparable"])
        self.assertIsNone(mc.compare(rows,"용인",12000,"기본 1그릇"))
        self.assertEqual(mc.quotes([dict(good,published_date="2026-04-01")],"용인","순대국",today),[])
        self.assertEqual(mc.quotes([dict(good,title="수원 순대국 맛집 '연탄순대국밥'")],"용인","순대국",today),[])
        self.assertEqual(mc.quotes([dict(good,title="용인 순대국 맛집")],"용인","순대국",today),[])

    def test_verified_price_excerpt_survives_rejected_claims(self):
        # 앱 재현(12-17 10:35): 근거 2건이 검증됐는데 모델 문장이 대조에서 모두 떨어져 근거가 사라졌다.
        from eatlog_api.domains.ai import external_search as es
        src={"url":"https://example.com/a","title":"용인 순대국 맛집 '연탄순대국밥'",
             "excerpt":"\u200b 연탄순대국밥 (기본 / 순대만): 11,000원","published_date":"2026-10-09"}
        answer="**순대국 가격은 등록가 13,000원으로 확인되지만,\n주변 사례 12,500원 수준입니다 https://example.com/a"
        text,refs=es.grounded_answer({"status":"ok","public_evidence":[src]},answer,mixed=True)
        self.assertIn("11,000원",text)
        self.assertNotIn("12,500원",text)        # 검증되지 않은 모델 수치는 붙이지 않는다
        self.assertNotIn("확인되지만,",text)      # 끊긴 문장 정리
        self.assertNotIn("\u200b",text)
        self.assertEqual([r["url"] for r in refs["data"]],[src["url"]])

    def test_generic_menu_words_are_public(self):
        from eatlog_api.domains.ai import external_search as es, research_evidence as ev
        for word in ("파스타","김치찌개","돈까스","짜장면","삼겹살","떡볶이"):
            self.assertIn(word,es.MENU_TERMS)
            self.assertTrue(ev.public_word(word,es.CONCEPTS),word)

    def test_legacy_item_quantities_preserve_advice_without_cross_scope_reuse(self):
        facts = {"pos_units_before_refunds":12, "item_record":{"orders":8}}
        def display(line):
            return presentation.price_appraisal(line, privacy.ModelBoundary(), facts=facts)
        line = "최근 8건에서 12개만 팔려 인하를 검토하세요."
        self.assertEqual(display(line), line)
        self.assertFalse(display("전체 주문 8건에서 12개만 팔려 인하를 검토하세요."))
        self.assertFalse(display("최근 12건에서 8개만 팔려 인하를 검토하세요."))
        self.assertFalse(display("12개월 후 주문 8건을 예상합니다."))

    def test_discount_without_product_and_no_false_margin(self):
        from eatlog_api.domains.ai import external_search
        for msg in ("작년 10% 할인 매출은?", "10% 할인 없이 유지", "매출을 10% 늘리자"):
            self.assertNotIn("discount_test",evaluate(msg,menu_name=None)["verified_facts"])
        out=evaluate("모든 강좌를 60% 할인하면?",discount="60%",menu_name=None)
        facts=out["verified_facts"]
        self.assertEqual(facts["discount_test"]["required_multiple"],2.5)
        self.assertEqual(out["validation"]["status_quo"]["cost_ceiling_exclusive_pct"],40)
        line="60% 할인 시 매출 유지를 위해 판매량이 2.5배 필요합니다."
        self.assertIn(line,external_search.unavailable_answer({},line,True,facts=facts))
        self.assertIsNone(evaluate("100% 할인",discount="100%",menu_name=None)["verified_facts"]["discount_test"]["required_multiple"])
        self.assertNotIn("discount_test",evaluate("10% 할인 또는 30% 할인",menu_name=None)["verified_facts"])

    def test_generated_role_connectives_and_identity(self):
        boundary=privacy.ModelBoundary()
        for line in ("가격 민감 고객의 주문 감소 가능성","수요 감소 또는 고객 이탈 가능성",
                     "가격을 낮추지 않아도 고객이 느끼는 가치","단가를 바꾸지 않더라도 고객이 선택"):
            self.assertEqual(boundary.display(line),line)
        boundary.minimize_text("고객 이름: 김가상")
        self.assertNotIn("김가상",boundary.display("가격 김가상 고객의 주문"))

    def test_generated_advice_preserves_prose_only(self):
        for word in ("근거와","고르는","원가와","가격은","비교해","비용과","고려하는"):
            line = word + " 고객 반응을 살펴보세요."
            self.assertEqual(presentation.price_appraisal(line,privacy.ModelBoundary()),line)
        for line in ("김가상 고객 확인", "고객 이름: 근거와", "고객명: 원가와", "가상 010-1234-5678"):
            self.assertFalse(presentation.price_appraisal(line,privacy.ModelBoundary()))
        boundary=privacy.ModelBoundary()
        self.assertEqual(boundary.minimize_text("가격은 고객 반응"), "가격은 고객 반응")
        self.assertEqual(presentation.price_appraisal("가격은 고객 반응",boundary),"가격은 고객 반응")

    def test_display_does_not_inherit_tool_guesses(self):
        boundary = privacy.ModelBoundary()
        boundary.minimize_text("직원 이름: 김가상")
        boundary.pin_advice_people()
        boundary.minimize_text("낮춰서 고객 이탈과 비용을 비교")
        card = {"action":"가격을 낮춰서 고객 반응을 확인",
                "measure":"가격을 낮춰서 단위당 매출을 줄이는 위험"}
        self.assertEqual(boundary.display(card),card)
        for secret in ("김가상", "010-9876-5432", "test@example.invalid"):
            self.assertNotIn(secret,boundary.display("측정 기준 " + secret))
        self.assertEqual("낮춰서 고객 이탈",boundary.minimize_text("낮춰서 고객 이탈"))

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
        boundary.minimize_text(f"고객 이름: {label}")
        self.assertNotIn(label, presentation.decision_display(text,boundary,outcome))
        self.assertNotIn("김민서",presentation.decision_display("예약을 김민서 고객에게 안내",boundary,outcome))

    def test_opinion_is_not_a_market_quote(self):
        line="시세를 떠나 다른 선택지로 옮길 위험이 있습니다."
        self.assertEqual(presentation.price_appraisal(line+" 경쟁점 가격은 낮습니다.",privacy.ModelBoundary()),line)
        self.assertFalse(presentation.price_appraisal("시세를 떠나 전국 최저가입니다.",privacy.ModelBoundary()))

    def test_market_gap_does_not_remove_an_advisory_option(self):
        from test_ai_decision_support import PILOT
        proposal = {k:v for k,v in PILOT.items() if k != "scope"}
        for market in ("internal", "local_offer"):
            out = evaluate("구성 비교", market_basis=market, alternatives=[proposal])
            self.assertEqual(b.selectable(out), [0,1])
            b.resolve_choice(out,1,"운영 부담과 추가 수요를 비교하세요.")
            self.assertIsNone(out["action_plan"])
            self.assertEqual(b.choice_view(out)["recommendation"],proposal["action"])
            self.assertFalse(b.valid_choice(out,True))
            self.assertFalse(b.valid_choice(out,2))

    def test_reversible_advice_is_not_execution(self):
        outcome=evaluate("조건 검토",market_basis="local_offer",price_question="raise")
        self.assertTrue(outcome["guard"])
        self.assertIn(2,b.selectable(outcome))
        outcome["alternatives_as_hypotheses"][1]["blocked"]="불가능"
        self.assertNotIn(2,b.selectable(outcome))
        outcome["alternatives_as_hypotheses"][1].update(blocked=None,scope="rollout")
        self.assertIn(2,b.selectable(outcome))
        b.resolve_choice(outcome,2,"조건을 검토한 뒤 확대하세요.")
        self.assertEqual(outcome["validation"]["selected_index"],2)
        self.assertIsNone(outcome["action_plan"])
        outcome["alternatives_as_hypotheses"][1]["blocked"]="회수 조건 미달"
        self.assertNotIn(2,b.selectable(outcome))

    def test_scope_and_unit_do_not_change_the_recommendation(self):
        values = {"item.units":"12개", "catalog.own_to_mean":"2배"}
        raw = "등록가는 800원입니다. 인상에는 반대합니다.\n판매 {{item.units}}건, 가상 표본 평균의 4배입니다."
        self.assertEqual(presentation.render_decision(raw,values,facts={"registered_price":1000}),
                         "등록가는 1,000원입니다. 인상에는 반대합니다.\n판매 12개, 가상 표본 평균의 〔수치 미확인〕입니다.")

    def test_independent_advice_survives_rejected_quote(self):
        from eatlog_api.domains.ai import external_search as search
        for advice in ("가격 인상에 반대합니다.", "구성 변경에 찬성합니다."):
            result=search.unavailable_answer({"cause":"empty"}, "경쟁점 가격은 9,500원입니다; "+advice,
                                             True, facts={"registered_price":12000}, optional=True)
            self.assertEqual(result,advice)

    def test_sentence_trace_does_not_store_prose(self):
        from eatlog_api.domains.ai import external_search as search
        before = "인상에 반대합니다.\n경쟁점 가격은 9,500원입니다.\n\n기본 구성을 나눠 보세요."
        after = search.unavailable_answer({"cause":"empty"}, before, True, facts={}, optional=True)
        self.assertEqual(after,"인상에 반대합니다.\n\n기본 구성을 나눠 보세요.")
        self.assertEqual(search.sentence_changes(before,after),dict(kept=2,removed=1,added=0,changed=0))

    def test_model_focus_does_not_filter_missing_stage_constraints(self):
        from copy import deepcopy
        from typing import get_args
        out = evaluate("서비스 개선", units=None, market_basis="industry",
                       economic_focus=["기회비용", "수요와 공급", "기회비용"])
        original = deepcopy(out)
        wire = b.synthesis_evidence(out)
        self.assertEqual(out, original)
        self.assertEqual(wire["economic_focus"],["기회비용","수요와 공급"])
        self.assertEqual([r["stage"] for r in wire["economic_analysis"]], list(get_args(b.Lens)))
        macro, demand, choice, risk, elasticity, game, margin, opportunity = [
            row["result"] for row in wire["economic_analysis"]]
        self.assertEqual(macro["source_count"],0)
        self.assertTrue(macro["market_uncertain"])
        self.assertFalse(macro["local_effect_verified"])
        self.assertTrue(demand["test_without_growth"])
        self.assertFalse(demand["capacity_verified"])
        self.assertIn("constraint",demand)
        self.assertEqual([r["option_index"] for r in choice],[1,2])
        self.assertEqual([r["option_index"] for r in risk],[1,2])
        self.assertIsNone(elasticity["observed_elasticity"])
        self.assertFalse(game["competitor_response_verified"])
        self.assertIsNone(margin["contribution_floor_units"])
        self.assertIn("status_quo",opportunity)
        self.assertNotIn("recommended_trial",opportunity)
        self.assertNotIn("pos_units_before_refunds",wire["verified_facts"])

    def test_focus_is_advisory_and_cannot_change_math_or_authorize_tools(self):
        args=dict(proposed_price="20만원", price_question="raise")
        normal=b.synthesis_evidence(evaluate("20만원", **args))
        focused=b.synthesis_evidence(evaluate("20만원",economic_focus=["한계분석"], **args))
        self.assertEqual(focused.pop("economic_focus"),["한계분석"])
        self.assertEqual(normal,focused)
        self.assertEqual(normal["price_scenario"]["required_units"],9)
        with self.assertRaises(ValueError):
            evaluate("20만원",economic_focus=["execute"], **args)

    def test_counterfactual_reaches_synthesis_without_market(self):
        for price, lost in (("20만원",4),("30만원",7)):
            outcome=evaluate(price,proposed_price=price,market_basis="local_offer")
            stages=b.reasoning_input(outcome)["economic_analysis"]
            self.assertEqual(len(stages),8)
            self.assertTrue(stages[0]["result"]["market_uncertain"])
            comparison=stages[-1]["result"]["tradeoffs"][0]
            self.assertEqual(comparison["lost_units_to_miss_revenue"],lost)
            self.assertIsNone(comparison["contribution_unit_buffer"])
            self.assertTrue(comparison["market_uncertain"])
            self.assertEqual(comparison["test_against"],stages[3]["result"][comparison["option_index"]-1]["check"])

    def test_independent_proposal_does_not_borrow_last_option_or_force_baseline(self):
        from test_ai_decision_support import BASE, PILOT
        lower = dict(PILOT,action="진입 가격 인하",measure="첫 구매",stop_condition="공헌이익 악화")
        redesign = dict(PILOT,scope="review",action="서비스 분리",measure="선택률",
                        stop_condition="운영 부담 증가",opportunity_cost="통합 서비스의 편의성")
        for options in ([lower,redesign],[redesign,lower],[BASE,redesign,lower]):
            outcome=evaluate("20만원",price_question="raise",proposed_price="20만원",alternatives=options)
            state=b.reasoning_input(outcome)
            steps=state["economic_analysis"]
            last=steps[-1]["result"]
            proposal=next(t for t in last["tradeoffs"] if t.get("scope")=="proposal")
            self.assertNotIn("test_against",proposal)
            self.assertEqual(proposal["revenue_unit_buffer"],3)
            self.assertEqual(len(state["alternatives_as_hypotheses"]),len(options))
            self.assertEqual(last["opportunity_costs"],[dict(option_index=options.index(redesign)+1,
                                                            hypothesis=redesign["opportunity_cost"])])
            self.assertEqual(len(last["status_quo"]["forgone_benefits"]),2)
            for i,row in enumerate(steps[3]["result"]):
                self.assertEqual(row["counter_test"]["stop_condition"],options[i]["stop_condition"])
            self.assertIsNone(outcome["validation"]["recommended_trial"])
            for i in range(len(options)+1):
                b.resolve_choice(outcome,i,"검토")
                self.assertEqual(outcome["validation"]["selected_index"],i)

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

    def test_final_request_uses_latest_calculation_after_duplicate(self):
        import json
        outcome=evaluate("20만원",proposed_price="20만원")
        outcome["verified_facts"]["phone"]="010-0000-1111"
        stale={"economic_analysis":["stale"],"specialist_review":{"risk":"반론"}}
        for nested in (False, True):
            items=[dict(type="function_call",name=b.TOOL,call_id="p"),
                   dict(type="function_call_output",call_id="p",output=json.dumps(stale))]
            if nested:
                items.extend([dict(type="function_call",name=b.POS,call_id="r"),
                    dict(type="function_call_output",call_id="r",output=json.dumps(
                        {"read":"자료","economic_decision":{"economic_analysis":["old"]}}))])
            items.extend([dict(type="function_call",name=b.POS,call_id="d"),
                          dict(type="function_call_output",call_id="d",output='{"status":"duplicate"}')])
            wire=agent._model_request(dict(input=items,tool_choice="none"),privacy.ModelBoundary(),outcome,10,decision=True)
            serialized=json.dumps(wire,ensure_ascii=False)
            self.assertNotIn("010-0000-1111",serialized)
            self.assertIn("stale",items[1]["output"])
            self.assertNotIn("stale",serialized)
            self.assertIn("반론",serialized)
            self.assertEqual(serialized.count("economic_analysis"),1)
            data=json.loads(wire["input"][-3]["output"])
            state=data["economic_decision"] if nested else data
            self.assertEqual(len(state["economic_analysis"]),8)
            self.assertEqual(int(state["price_scenario"]["required_units"]),9)
            self.assertNotIn("action_plan",state)

    def test_bound_answer_is_not_prefixed_or_mined_for_a_card_reason(self):
        outcome=evaluate("이 구성의 가치는?",market_basis="local_offer",price_question="assess")
        views=[]
        body="먼저 판매량을 봤습니다.\n\n가격을 낮추는 방향을 권합니다."
        result=agent._finalize_decision(outcome,(2,"현재 가격을 유지하세요."),body,True,
            SimpleNamespace(current={}),views,privacy.ModelBoundary(),bound=True,
            assessment="가격을 높이세요.")
        self.assertEqual(result,body)
        self.assertEqual(views[0]["selected_index"],2)
        self.assertEqual(views[0]["reason"],"")
        self.assertEqual(outcome["validation"]["rationale"],"")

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
        self.assertEqual("원가와 고객 반응",masked)
        line="원가와 제공 가치를 먼저 확인하세요."
        self.assertEqual(presentation.price_appraisal(line,boundary),line)
        self.assertEqual(line,boundary.minimize_text(line))
        boundary.minimize_text("직원 이름: 원가와")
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

    def test_decision_without_profile_reads_published_area(self):
        """V107: 메뉴·POS만 읽은 가격 판단도 공개 프로필의 시 단위 지역으로 검색 범위를 좁힌다."""
        from unittest import mock
        from eatlog_api.domains.ai import agent, market_comparison as market
        class Budget:
            calls,max_calls = 2,8
            def take(self,name,args): return True
            def check_time(self): pass
        profile={"status":"ok","store":{"is_published":True,"address":"경기도 용인시 기흥구 보라동"}}
        used=["store_menu_settings","store_pos_report"]
        observations={"store_menu_settings":{"status":"ok"}}
        with mock.patch.object(agent.harness,"dispatch",return_value=profile) as call:
            scope=agent._published_area(observations,"a","s",Budget(),None,used)
        call.assert_called_once()
        self.assertEqual(scope,{"area":"용인"})
        self.assertIn(market.PROFILE,used)
        self.assertNotIn("보라동",str(scope))
        hidden={"status":"ok","store":{"is_published":False,"address":"경기도 용인시"}}
        with mock.patch.object(agent.harness,"dispatch",return_value=hidden):
            self.assertEqual(agent._published_area({},"a","s",Budget(),None,[]),{})
