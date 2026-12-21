"""Offline, full orchestrator with fake store and both provider transports."""
from datetime import date
import json
import os
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from merchant_planner import openai_areas
import test_ai_research_specialist as spec
from eatlog_api.domains.ai import agent, business_decision as business, external_search as search, harness
from eatlog_api.domains.ai import market_comparison as market


def menu(shop, price, key):
    return dict(title="공개 메뉴", content=f"{date.today():%Y년 %m월} 수원시 {shop}식당 라떼 1잔 {price}원",
                url="https://data.go.kr/"+key)


@patch.dict(os.environ, {**spec.CONFIG,"TAVILY_API_KEY":"fixture"})
class Market(unittest.TestCase):
    @openai_areas("decision")
    def test_price_reviewer_is_reachable_from_research_stage(self):
        from eatlog_api.domains.ai import price_context
        from test_ai_price_context import review
        original = menu
        def mixed(shop, price, key):
            row = original(shop, price, key)
            if shop == "가람":
                row["content"] = "과거 2000원 | " + row["content"].replace("라떼","현재 라떼")
            return row
        with patch(__name__+".menu",side_effect=mixed), patch.object(
                price_context,"classify",side_effect=lambda *a:review(*a[-2:])) as classify:
            self.exercise(True,True,True)
            classify.assert_called_once()

    @openai_areas("decision")
    def test_price_decision_and_file_survive_optional_search_failure(self):
        self.exercise(False,False,history=[],save=True)
        self.exercise(False,False,valuation=("raise","라떼 가격을 인상할까?"),history=[],save=True)

    @openai_areas("decision")
    def test_listing_only_survives_insufficient_benchmark(self):
        self.exercise(False,False,listing=1)
        self.exercise(False,False,listing=2)
        self.exercise(False,False,listing=3)

    def exercise(self, public, specialist, ranking=False, structured=False, adaptive=False, valuation=None, history=None, save=False, listing=False):
        inputs, queries, reviews, appraisals = [], [], [], []
        request = dict(goal="수익",proposal="가격 인상" if structured=="challenge" else "가격 변경",menu_name="라떼",market_basis="local_offer",
                       alternatives=[dict(action="구성 변경",benefit_hypothesis="만족도",
                       cost_or_risk="고정비",measure="재구매 고객 유지",stop_condition="공헌이익 감소")])
        if valuation:
            intent,question=valuation
            request.update(price_question=intent,proposal=question)
            request["alternatives"].append(dict(request["alternatives"][0],scope="review",action="구성별 지불 의사 확인"))
            if history is not None:
                request["alternatives"][0].update(scope="pilot",action="현재 가격 유지")
            if "9천원" in question:
                request.update(proposed_price="9천원")
        else:
            # A selectable control must be proposed by the planner itself.
            request["alternatives"].append(dict(scope="baseline",action="현행 조건 유지",
                benefit_hypothesis="전환 비용 절감",cost_or_risk="수요 이탈",measure="재구매",stop_condition="재구매 감소"))
        if not ranking:
            request["specialist_task"]="adaptive" if adaptive else "economics"
        def transport(req):
            body = json.loads(req.content)
            if req.url.host=="api.tavily.com":
                if listing and "urls" in body:
                    return httpx.Response(200,json=dict(results=[]))
                queries.append(body["query"])
                if listing:
                    unit = "1잔 " if listing==3 else ""
                    return httpx.Response(200,json=dict(results=[dict(title=name+" - 수원시 라떼",
                        content=f"라떼 {unit}5300원",url=f"https://www.diningcode.com/profile.php?rid=AbC123xyZ{i}")
                        for i,name in enumerate(["다온","마루","나래"][:listing])]))
                if not public:
                    return httpx.Response(429)
                rows = [menu("가람",4000,"a")] if len(queries)==1 else [menu("누리",6000,"b")]
                return httpx.Response(200,json=dict(results=rows))
            if req.url.host!="api.openai.com":
                reviews.append(body)
                if not specialist:
                    return httpx.Response(503)
                instruction = body["messages"][0]["content"]
                if "focus" in instruction:
                    reply = dict(focus=0, variant=1)
                elif "grades" in instruction:
                    reply = dict(order=[1,0],grades=["direct","direct"])
                else:
                    reply = spec.NOTES
                return httpx.Response(200,json=dict(model=spec.MODEL,choices=[
                    dict(finish_reason="stop",message=dict(content=json.dumps(reply)))]))
            if save and not inputs and any(t["name"]==harness.PLAN_REPORT for t in body["tools"]):
                call=dict(type="function_call",name=harness.PLAN_REPORT,call_id="file",
                          arguments=json.dumps(dict(target="current_analysis",selection="explicit",formats=["pdf"])))
                return httpx.Response(200,json=dict(status="completed",output=[call]))
            if body.get("text",{}).get("format",{}).get("name")=="initial_appraisal":
                self.assertNotIn("Treat unit as a hypothesis",body["instructions"])
                self.assertNotIn("unit_hypothesis",str(body["text"]))
                self.assertIn("offer_type",body["text"]["format"]["schema"]["properties"])
                appraisals.append(body)
                self.assertEqual(len(inputs),2)
                self.assertEqual(body["tools"],[])
                self.assertIn("economic_analysis",str(body["input"]))
                return httpx.Response(200,json=dict(status="completed",output=[dict(type="message",
                    content=[dict(type="output_text",text=json.dumps(spec.APPRAISAL))])]))
            inputs.append(body)
            if len(inputs)==1:
                if save:
                    self.assertIn(business.TOOL,[t["name"] for t in body["tools"]])
                    self.assertIn(harness.PLAN_REPORT,str(body["input"]))
                    self.assertNotIn("store_customer_name_candidates", [t["name"] for t in body["tools"]])
                call = dict(type="function_call",name=business.TOOL,arguments=json.dumps(request),call_id="plan")
            elif len(inputs)==2:
                self.assertEqual(body["tool_choice"],"auto"); self.assertIn(search.TOOL, {t["name"] for t in body["tools"]})
                args=dict(purpose="offer",required_entities=["라떼"])
                if ranking:
                    args["specialist_task"]="ranking"
                call = dict(type="function_call",name=search.TOOL,call_id="search",arguments=json.dumps(args))
            else:
                answer="현행 조건과 구성 변경을 비교하세요."
                if valuation:
                    schema=body["text"]["format"]["schema"]
                    self.assertIn("price_assessment",schema["required"])
                    self.assertIn(2,schema["properties"]["option"]["enum"])
                    self.assertNotIn("next_step",schema["properties"])
                    self.assertIn("2: review",schema["properties"]["option"]["description"])
                    answer=json.dumps(dict(price_assessment="기본 한 잔이라면 9,000원은 대체 음료에 비해 부담이 클 수 있습니다.",
                        option=1 if history is not None else 2,next_step="review",
                        judgment="구성별 지불 의사를 먼저 확인하세요.",answer=answer,display_tools=[]))
                elif structured:
                    option = body["text"]["format"]["schema"]["properties"]["option"]
                    self.assertEqual(option["enum"],[0,1,2])
                    self.assertIn("1: review", option["description"])
                    if structured=="numeric":
                        answer=json.dumps(dict(answer="추가 인상은 보류하고 원가를 확인하세요.",option=2,
                                               judgment="30만 원은 권하지 않습니다.",display_tools=[]))
                    else:
                        answer=json.dumps(dict(answer=answer,option=2,judgment="추가 인상은 보류하고 현재 조건을 유지하세요.",display_tools=[]))
                call = dict(type="message",content=[dict(type="output_text",text=answer)])
            return httpx.Response(200,json=dict(status="completed",output=[call]))

        dispatch = harness.dispatch
        def read(name,*args,**kw):
            if name==business.MENU:
                return dict(status="ok",menus=[dict(name="라떼",price="9000",description="기본 1잔",currency="KRW",is_active=True)])
            if name==market.PROFILE:
                return dict(status="ok",store=dict(is_published=True,address="경기도 수원시 비공개주소",name="자사식당"))
            if name==business.POS:
                return dict(status="ok",popular_menu=[])
            return dispatch(name,*args,**kw)
        client, async_client = httpx.Client, httpx.AsyncClient
        db = MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value = None
        with patch.object(agent.auth,"connection",return_value=db),patch.object(search,"authorize"), \
             patch.object(harness,"dispatch",side_effect=read), \
             patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(transport))), \
             patch.object(httpx,"AsyncClient",side_effect=lambda **kw:async_client(transport=httpx.MockTransport(transport),**kw)):
            prompt=question if valuation else "우리 매장 라떼 가격 올릴까?"
            result=agent.respond(prompt+(" 그리고 분석한 거 PDF 만들어줘" if save else ""),[],"merchant",uuid4(),uuid4(),trusted_history=history)
        if save:
            self.assertEqual(result["report_request"]["formats"],["pdf"])
            self.assertEqual(result["analysis_text"],result["answer"])
        self.assertEqual(len(reviews), 3 if adaptive and public else 1)
        self.assertEqual(len(inputs),3)
        for body in inputs[1:]:
            self.assertNotIn("If the unit is uncertain",body["instructions"])
            self.assertNotIn("If the unit is unknown",body["instructions"])
        self.assertLessEqual(len(appraisals),1)
        self.assertEqual(len(appraisals),int(result["_slots"]["analysis_trace"]["appraisal_status"]=="accepted"))
        if appraisals:
            self.assertIn("initial_appraisal",str(inputs[-1]["input"]))
            self.assertIn("initial_appraisal",str(reviews[-1]))
        brief=json.loads(inputs[1]["input"][-1]["output"])
        self.assertEqual(len(brief["economic_analysis"]),8)
        # The planning model retains evidence. Public queries and specialist inputs
        # below must still exclude the store price, identity and private address.
        self.assertTrue(all("result" in stage for stage in brief["economic_analysis"]))
        self.assertEqual(brief["verified_facts"]["registered_price"], "9000")
        if listing:
            card=result["read_views"][0]
            self.assertEqual(card["kind"],"decision_options")
            self.assertFalse(card.get("market_sample"))
            self.assertIn("중앙값 5,300원",result["answer"])
            self.assertEqual(card["price_grades"]["b"],listing)
            self.assertNotIn("AbC123xyZ",str(inputs)+str(reviews))
            self.assertNotIn("grade_b_signals",str(inputs[:-1])+str(reviews))
            final=json.loads(inputs[-1]["input"][-1]["output"])["economic_decision"]
            if listing==1:
                self.assertNotIn("grade_b_signals",final)
            else:
                self.assertIn("B등급 참고",inputs[-1]["instructions"])
                self.assertEqual(final["grade_b_signals"],[dict(stores=listing,
                    unit="1잔" if listing==3 else "단위 미확인",median_krw=5300,low_krw=5300,high_krw=5300,
                    use="conditional_check" if listing==3 else "hypothesis_only")])
            return
        self.assertEqual(len(queries),2 if public else 1,queries)
        self.assertTrue(all("수원" in q and "라떼" in q for q in queries))
        for private in ("9000","비공개주소","자사식당"):
            self.assertNotIn(private,str(queries)+str(reviews))
        final=json.loads(inputs[-1]["input"][-1]["output"])["economic_decision"]
        self.assertEqual(len(final["economic_analysis"]),8)
        self.assertTrue(any(stage.get("result") for stage in final["economic_analysis"]))
        if adaptive:
            self.assertEqual(final["specialist_review"], spec.NOTES)
            if public:
                self.assertEqual(result["_slots"]["analysis_trace"]["specialist"]["attempts"],
                                 dict(strategy="accepted", ranking="accepted", economics="accepted"))
        self.assertEqual(len(final["economic_analysis"]),8)
        self.assertEqual(final["verified_facts"]["registered_price"],"9000")
        if not valuation:
            self.assertIn("재구매 고객 유지",str(final["economic_analysis"]))
            self.assertIn("고유 고객 수",final["basis"])
            self.assertNotIn("인물_",str(final))
            self.assertNotIn("재구매 고객 유지",str(reviews))
        if valuation:
            self.assertTrue(result["answer"].startswith("기본 한 잔이라면"),result["answer"])
            card=result["read_views"][0]
            self.assertTrue(result["answer"].startswith(card["reason"]))
            if history is not None:  # option 1 conflicts with next_step=review
                self.assertEqual(card["selected_index"],0)
                self.assertIsNone(card["recommendation"])
            else:
                self.assertEqual(card["recommendation"],"구성별 지불 의사 확인")
            self.assertEqual(len(card["options"]),2)
            self.assertIsNone(card["price_change"])
            self.assertIsNone(card["scenario"])
            self.assertIsNone(card["experiment"])
            self.assertNotIn("추가 인상에 반대",result["answer"])
            self.assertIn("9,000원",result["answer"])
            return result
        if structured:
            self.assertIn("보류",result["answer"])
        else:
            self.assertIn("현행 조건과 구성 변경을 비교하세요.",result["answer"])
            self.assertNotIn("보류",result["answer"])
            self.assertIsNone(result["read_views"][0]["recommendation"])
        view=result["read_views"][0]
        self.assertNotIn("익명 고객",str(view))
        self.assertNotIn("인물_",str(view))
        self.assertEqual(view["kind"],"decision_options")
        if structured:
            if structured=="challenge":
                self.assertNotIn("추가 인상에 반대",result["answer"])
                self.assertTrue(result["answer"].startswith("추가 인상은 보류하고 현재 조건을 유지하세요."))
                self.assertIn("status_quo",final["economic_analysis"][-1]["result"])
            if structured=="numeric":
                self.assertIn("원가를 확인하세요",result["answer"])
                self.assertNotIn("30만",result["answer"])
            self.assertNotIn("recommended_trial",str(final))
            self.assertNotIn("action_plan",final)
            self.assertEqual(view["recommendation"],view["options"][1]["action"])
            self.assertIsNone(view["experiment"])
            self.assertTrue(result["answer"].startswith(view["reason"]))
            from eatlog_api.domains.ai import conversation_reports
            evidence=conversation_reports.evidence([dict(role="assistant",created_at=date.today().isoformat(),
                content=result["answer"],read_views=[view])])
            body=evidence["conversation"][0]["text"]
            self.assertIn("추천안 1 (가설) "+view["recommendation"],body)
            self.assertNotIn("추천안 2",body)
            if structured == "numeric":
                # A rejected numeric headline must not turn the first sentence
                # into a card rationale. Preserve the actual advice exactly once.
                self.assertEqual(view["reason"], "")
                self.assertEqual(body.count("추가 인상은 보류하고 원가를 확인하세요."), 1)
                self.assertNotIn("30만", body)
            else:
                self.assertTrue(view["reason"])
                self.assertEqual(body.count(view["reason"]),1)
        self.assertGreaterEqual(len(view["options"]),2)
        sample=view["market_sample"]
        if public:
            self.assertNotIn("https://",str(view))
            self.assertNotIn("요청한 외부 근거를 확인하지 못했습니다",result["answer"])
            if ranking or adaptive:
                self.assertEqual(sample["rows"][0]["price"],6000)
            self.assertEqual([sample[k] for k in ("low","high","median","mean","difference","difference_pct")],
                             [4000,6000,5000,5000,4000,80])
            self.assertEqual([r["reference"] for r in sample["rows"]],[1,2])
        else:
            self.assertIsNone(sample)
            self.assertIn("공헌이익",str(view["options"]))

    @openai_areas("decision")
    def test_valuation_contract_survives_failed_search_across_intents(self):
        for case in [("raise","우리 매장 라떼 9천원인데 더 받아도 될까?"),
                     ("lower","라떼 값을 내려 볼까?"),
                     ("compare","라떼가 다른 매장보다 비싼가?"),
                     ("assess","우리 라떼 9천원인데 어떻게 생각해?")]:
            with self.subTest(case=case):
                self.exercise(False,False,valuation=case)

    @openai_areas("decision")
    def test_omitted_product_stays_bound_across_four_turns(self):
        history=[]
        for intent,text in [("raise","라떼 가격을 올릴까?"),("lower","낮추는 건?"),
                            ("compare","다른 매장보다 비싼가?"),("assess","9천원인데 어떻게 생각해?")]:
            result=self.exercise(False,False,valuation=(intent,text),history=history)
            history.extend([dict(role="user",content=text),
                            dict(role="assistant",content=result["answer"],_slots=result["_slots"])])

    @openai_areas("decision")
    def test_cross_review(self):
        self.exercise(True,True,True)

    @openai_areas("decision")
    def test_adaptive_delegation_keeps_economic_critique(self):
        for public in (True,False):
            self.exercise(public,True,adaptive=True)

    def test_isolated_menu_rows(self):
        row=menu("가람",4000,"a")
        def prices(extra):
            return market.quotes([dict(row,excerpt=row["content"]+extra)],"수원","라떼",date.today())
        self.assertEqual(prices(" | 홍차 1잔 4500원")[0]["price"],4000)
        self.assertFalse(prices(" | 라떼 1잔 4500원"))
        self.assertFalse(prices(" | 4500원"))
        self.assertFalse(prices(" 홍차 1잔 4500원"))

    @openai_areas("decision")
    def test_missing_market_and_specialist_still_challenge_baseline(self):
        self.exercise(False,False,structured="challenge")

    @openai_areas("decision")
    def test_model_chooses_baseline(self):
        self.exercise(True,True,structured=True)

    @openai_areas("decision")
    def test_invalid_headline_does_not_erase_filtered_advice(self):
        self.exercise(True,True,structured="numeric")

    def test_internal_only_plan_has_no_search_directive(self):
        payload=dict(instructions="",tools=[])
        agent._offer_decision(payload,"merchant",may_research=False)
        self.assertNotIn(search.TOOL,payload["instructions"])
        self.assertEqual([t["name"] for t in payload["tools"]],[business.TOOL])
        self.assertNotIn("store_pos_report",agent._read_instructions("customer",None))
        self.assertNotIn("my_memberships",agent._read_instructions("merchant",None))

    @openai_areas("decision")
    def test_outage_matrix(self):
        for public in (True,False):
            for specialist in (True,False):
                with self.subTest(public=public,specialist=specialist):
                    self.exercise(public,specialist)

    def test_reject_mixed_offer_and_unknown_unit(self):
        rows=[menu("가람",4000,"a"),menu("가람",5000,"b"),menu("누리",6000,"c")]
        rows=[dict(r,excerpt=r["content"]) for r in rows]
        quotes=market.quotes(rows,"수원","라떼",date.today())
        self.assertEqual([r["price"] for r in quotes],[6000])
        self.assertNotIn("difference",market.compare(quotes,"수원",6000,"기본 1개"))
        self.assertFalse(market.quotes(rows,"서울","라떼",date.today()))
        self.assertFalse(market.public_scope({market.PROFILE:{"store":{"address":"수원시"}}},search.CONCEPTS))
        self.assertNotIn("difference",market.compare(quotes,"수원",6000,"일반 11잔"))

    def test_non_menu_approval_independent_of_search(self):
        for basis in ("industry","investment","demand"):
            plan=business.DecisionPlan(goal="운영 개선",proposal="공간 재배치",market_basis=basis,
                alternatives=[dict(action="일부 구역 전환",benefit_hypothesis="편의",cost_or_risk="공간",
                                   measure="처리량",stop_condition="처리량 감소")])
            decision=business.Decision(plan,"공간을 재배치하면 어떨까?",[])
            self.assertTrue(decision.needs_market())
            decision.observe(search.TOOL,dict(status="unavailable",cause="missing_public_subject"))
            result=decision.evaluate()
            self.assertEqual(len(result["economic_analysis"]),8)
            self.assertEqual([r["action"] for r in result["alternatives_as_hypotheses"]],["일부 구역 전환"])
            self.assertIsNone(result["validation"]["baseline"])
            self.assertEqual(result["validation"]["status_quo"]["forgone_benefits"][0]["hypothesis"],"편의")
            self.assertFalse(business.reasoning_input(result)["economic_analysis"][-1]["result"]["status_quo"]["capacity_verified"])
            self.assertFalse(result["external_sources"])
            self.assertIsNone(result["market_sample"])
