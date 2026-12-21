"""No outbound calls. Decision plan arguments are synthetic, not NLU assertions."""
import json
import unittest
from decimal import Decimal as D
from unittest.mock import patch

from merchant_planner import openai_areas
from eatlog_api.domains.ai import business_decision as b, decision_metrics as m, conversation_reports, workflow

BASE=dict(scope="baseline",action="기존안 유지",benefit_hypothesis="비용 유지",cost_or_risk="기회 상실",measure="주문",stop_condition="감소")
PILOT=dict(scope="pilot",action="구간 한정 시험",benefit_hypothesis="추가 판매",cost_or_risk="이탈",measure="공헌이익",stop_condition="공헌이익 감소")
PERIOD=dict(start_date="2026-11-15",end_date="2026-12-14",timezone="Asia/Seoul")


def finalize(outcome, text, choice=(0, None), *, failed=False):
    from types import SimpleNamespace
    from eatlog_api.domains.ai import agent, privacy
    views = []
    answer = agent._finalize_decision(outcome, choice, text, failed, SimpleNamespace(current={}),
                                      views, privacy.ModelBoundary())
    return answer, views[0]


def evaluate(message, history=(), units=12, **kwargs):
    args=dict(goal="수익",proposal="가격 검토",menu_name="제품",alternatives=[BASE,PILOT])
    plan=b.DecisionPlan(**{**args,**kwargs})
    d=b.Decision(plan,message,history,history)
    d.observe(b.MENU,dict(status="ok",menus=[dict(name="제품",is_active=True,price="150000",currency="KRW")]))
    if units is not None:
        d.observe(b.POS,dict(status="ok",period=PERIOD,popular_menu=[dict(name="제품",quantity=units,currency="KRW",orders=11,min_price="130000",max_price="145000")]))
    return d.evaluate()


class Support(unittest.TestCase):
    def test_new_quoted_price_units_bind_only_to_verified_selling_price(self):
        for text, quote, intent, minimum in [
            ("20만원으로 올려도 팔릴 것 같은데?", "200,000원", "raise", 9),
            ("30만원으로 고급화한다면?", "300000원", "raise", 6),
            ("15만원에서 30만 원으로 바꾸는 안을 비교", "300,000원", "compare", 6),
            ("10만원이면?", "100,000원", "assess", 18)]:
            outcome = evaluate(text, price_question=intent, proposed_price=quote)
            self.assertEqual(outcome["price_scenario"]["required_units"],minimum)
        for text in ("30만원", "130만원", "3만원"):
            outcome = evaluate(text, price_question="raise", proposed_price="20만원")
            self.assertIsNone(outcome["price_scenario"])
            self.assertIn("unverified_proposed_price",outcome["missing_data"])
        self.assertIsNone(evaluate("원가가 8만원", price_question="raise",unit_cost="8만원")["price_scenario"])
        self.assertIsNone(evaluate("등록가 15만원", price_question="assess",proposed_price="150000원")["price_scenario"])

    def test_unpriced_options_keep_their_links_for_model_review(self):
        state = b.reasoning_input(evaluate("가격을 변경하는 게 좋을까?", units=None))
        rows = {r["stage"]: r["result"] for r in state["economic_analysis"]}
        self.assertEqual(len(rows), 8)
        for i, option in enumerate(rows["소비자 선택"], 1):
            self.assertIn("substitution", option)
            cost = rows["한계분석"]["exposure"][i-1]
            self.assertEqual(cost["option_index"], option["option_index"])
            self.assertEqual(cost["option_index"], i)
            self.assertIsNone(cost["break_even"])

    def test_current_item_goal_uses_line_amount_even_with_store_payments(self):
        plan = b.DecisionPlan(goal="성장", proposal="확대", menu_name="꽃다발", alternatives=[BASE,PILOT])
        d = b.Decision(plan,"꽃다발 매출을 30% 늘리려면?",[])
        d.observe("store_recorded_payments",dict(status="ok",period=PERIOD,
                  current=[dict(currency="KRW",net_amount="1950000")]))
        d.observe(b.POS,dict(status="ok",period=PERIOD,popular_menu=[
            dict(name="꽃다발",currency="KRW",quantity=12,orders=8,item_amount="1800000")]))
        outcome = d.evaluate()
        state = b.reasoning_input(outcome)
        facts = state["verified_facts"]
        self.assertNotIn("growth_goal",facts)
        goal = facts["sales_goal"]
        self.assertEqual((goal["target"],goal["difference"],goal["required_units"],goal["additional_units"]),
                         ("2340000","540000",16,4))
        self.assertEqual(state["economic_analysis"][-1]["result"]["status_quo"]["gap_if_unchanged_krw"],"540000")
        self.assertEqual(m.answer_values(outcome)["item.additional_units"],"4개")
        stages = {row["stage"]:row.get("result") for row in state["economic_analysis"]}
        self.assertEqual(stages["수요와 공급"]["additional_item_units"],4)
        self.assertFalse(stages["게임이론"]["competitor_response_verified"])
        trade = next(t for t in stages["기회비용"]["tradeoffs"] if t.get("scope")=="item")
        self.assertEqual(trade["demand_options"],stages["게임이론"]["substitution_options"])
        self.assertEqual(trade["demand_options"],[1,2])
        self.assertEqual([r["counter_test"]["measure"] for r in stages["행동경제학"]],["주문","공헌이익"])
        self.assertEqual((trade["required_units"],trade["additional_units"]),(16,4))
        self.assertNotIn("additional_orders",trade)
        self.assertEqual(b.metric_mentions("234만원, 추가 4개",facts),["target","additional_units"])

    def test_contribution_threshold_distinct_from_revenue_on_wire(self):
        result=evaluate("20만원 8만원 19만원",proposed_price="20만원",unit_cost="8만원",new_unit_cost="19만원")
        scenario=b.reasoning_input(result)["price_scenario"]
        rows={row["units"]:row for row in scenario["scenarios"]}
        self.assertEqual(rows[9]["revenue_delta"],0)
        self.assertEqual(rows[83]["incremental_result"],-10000)
        self.assertEqual(rows[84]["incremental_result"],0)
        values=m.answer_values(result)
        self.assertEqual(values["proposal.integer_volume_loss_pct"],"25%")
        self.assertEqual(values["proposal.new_unit_contribution"],"10,000원")

    def test_segment_goal_excludes_unselected_hours_and_unquoted_rates(self):
        def run(rate, buckets):
            plan=b.DecisionPlan(goal="성장",proposal="확대",sales_growth=rate,pos_dimension="hour",
                                buckets=buckets, alternatives=[BASE,PILOT])
            d=b.Decision(plan,"오전 열 시에 25% 더 팔고 싶어",[])
            d.observe("store_pos_segments",dict(status="ok",period=PERIOD,dimension="hour",menu_name=None,
                segments=[dict(currency="KRW",bucket=h,units=2,orders=1,item_amount=v,item_discount=0)
                          for h,v in [(10,8000),(11,9000)]]))
            return d.evaluate()["verified_facts"]
        goal=run("25%",[10])["sales_goal"]
        self.assertEqual((goal["scope"],goal["target"]),("segment","10000"))
        self.assertNotIn("required_units",goal)
        self.assertNotIn("sales_goal",run("20%",[10]))
        self.assertNotIn("sales_goal",run("25%",[]))

    def test_natural_quantities_and_legacy_units(self):
        from eatlog_api.domains.ai.presentation import render_decision
        prose="30% 목표는 234만원입니다. 540,000원 더 필요합니다. 15.6개라 총 16개, 추가 4개입니다."
        self.assertEqual(render_decision(prose,{}),prose)
        self.assertEqual(render_decision("{{item.units}}개, {{virtual.stores}}곳, {{store.paid_orders}}건",
            {"item.units":"12개","virtual.stores":"4곳","store.paid_orders":"11건"}),"12개, 4곳, 11건")

    def test_store_goal_uses_current_net_only(self):
        plan = b.DecisionPlan(goal="성장", proposal="구성 개선", alternatives=[BASE,PILOT])
        def run(message, payments):
            d = b.Decision(plan,message,[])
            d.observe("store_recorded_payments",dict(status="ok",period=PERIOD,current=payments,previous=[]))
            return b.reasoning_input(d.evaluate())
        rows = [dict(currency="KRW",paid_amount="2110000",refund_amount="160000",net_amount="1950000")]
        message = "매출을 30% 증가시키려면 어떤 전략이 필요할까?"
        result = run(message,rows)
        goal = result["verified_facts"]["growth_goal"]
        self.assertEqual((goal["baseline"],goal["target"],goal["difference"]),("1950000","2535000","585000"))
        self.assertEqual(goal["period"],PERIOD)
        self.assertEqual(goal["execution"]["daily_gap_krw"],19500)
        self.assertEqual(result["economic_analysis"][-1]["result"]["status_quo"]["gap_if_unchanged_krw"],"585000")
        natural = "순결제액 목표는 253.5만원이며 58.5만원을 더 확보해야 합니다."
        self.assertEqual(b.metric_mentions(natural, result["verified_facts"]), ["target","difference"])
        self.assertEqual(len(result["economic_analysis"]),8)
        for q,entries in [(message,[]),(message,rows*2),(message,[dict(rows[0],net_amount="0")]),
                          ("매출이 30% 증가했나요?",rows),("가격을 30% 올릴까?",rows)]:
            self.assertNotIn("growth_goal",run(q, entries)["verified_facts"])

    def test_floor(self):
        for p,q in [(150000,12),(160000,12),(180000,10),(200000,9),(250000,8),(300000,6)]:
            s=b.price_scenario(150000,12,p)
            self.assertEqual(s["required_units"],q)
            self.assertTrue(any(x["units"]>12 for x in s["scenarios"]))
            for row in s["scenarios"]:
                self.assertEqual(row["revenue_delta"],p*row["units"]-1800000)
                self.assertEqual(row["revenue"]>=1800000,row["units"]>=q)
        s=b.price_scenario(150000,12,150000,D(".30"))
        self.assertEqual((s["required_units"],s["required_volume_change_pct"]),(18,D("42.86")))
        self.assertEqual(b.price_scenario(150000,12,200000,D(".10"))["price_change_pct"],20)

    def test_evidence_and_sensitivity(self):
        result=evaluate("20만원",proposed_price="20만원")
        self.assertEqual(result["verified_facts"]["item_record"]["orders"],11)
        self.assertEqual(result["verified_facts"]["item_record"]["min_price"],"130000")
        self.assertEqual(result["price_scenario"]["baseline_units"],12)
        self.assertIsNone(result["price_scenario"]["baseline_contribution"])
        answer="20만원에는 9개가 필요하고 8개면 160만원입니다."
        self.assertEqual(finalize(result, answer)[0],answer)
        for q in (None,0):
            result=evaluate("20만원",units=q,proposed_price="20만원")
            self.assertEqual(result["price_change"]["price_change_pct"],D("33.33"))
            self.assertEqual(result["price_scenario"] is None,q is None)

    def test_cost_and_no_endorsement(self):
        result=evaluate("20만원이면 되겠지? 원가 21만원",proposed_price="20만원",unit_cost="21만원")
        self.assertFalse(result["action_plan"])
        self.assertIn(2,b.selectable(result))
        self.assertIn("공헌이익",result["alternatives_as_hypotheses"][1]["prerequisite"])
        self.assertFalse(result["validation"]["rationale"])
        self.assertIsNone(result["price_scenario"]["contribution_required_units"])
        row=b.price_scenario(100,20,120,old_cost=20,new_cost=60,fixed=100,volumes=[20])["scenarios"][0]
        self.assertGreater(row["revenue_delta"],0)
        self.assertEqual(row["incremental_result"],-500)
        self.assertIsNone(b.price_scenario(0,0,0)["required_volume_change_pct"])

    def test_investment(self):
        r=m.recovery(30000000,1000000,24,4500000,6000)
        self.assertEqual(list(r.values()),[30,1250000,15,5000])
        self.assertIsNone(m.recovery(0,0,1,100)["roi_pct"])
        self.assertIsNone(m.recovery(10,0)["periods_to_recover"])
        self.assertIsNone(m.recovery(10,-20)["periods_to_recover"])
        self.assertEqual(m.payment_means(300,2,3,same_scope=True),dict(per_order=150,per_guest=100))
        self.assertFalse(m.payment_means(300,2,3,same_scope=False))
        self.assertEqual(b.quoted_amount("3천만원","3천만원 투자"),30000000)
        alt=dict(PILOT,investment="3천만원",periodic_cash="100만원",comparison_period="월",target_periods=24)
        result=evaluate("3천만원 투자 24개월 월 순현금 유입 100만원",alternatives=[BASE,alt])
        self.assertEqual(result["alternatives_as_hypotheses"][1]["recovery"]["periods_to_recover"],30)
        self.assertEqual(m.answer_values(result)["trial_2.periods_to_recover"],"30개월")

    def test_arc_guard(self):
        x=dict(store="a",menu="x",currency="KRW",open_days=30,hours=200,promotion=False,season="winter",supply="normal",
               sample_verified=True,actual_price_verified=True,price=100,units=100)
        y=dict(x,price=200,units=50)
        self.assertEqual(m.comparable_arc(x,y)["category"],"단위탄력")
        for k,v in dict(store="b",currency="USD",menu="y",open_days=28,price=100,sample_verified=False,actual_price_verified=False).items():
            self.assertIsNone(m.comparable_arc(x,{**y,k:v}))

    def test_meal_time_question_reads_hourly_segments(self):
        def plan(**kw):
            return b.DecisionPlan(goal="점심 매출 회복",proposal="원인 진단",alternatives=[BASE,PILOT],**kw)
        self.assertIsNone(b.Decision(plan(),"점심 매출",[]).plan.pos_dimension)
        d=b.Decision(plan(pos_dimension="hour",buckets=[11,12,13]),"요즘 점심 매출이 줄었는데 어떻게 하면 좋을까?",[])
        self.assertEqual((d.plan.pos_dimension,d.plan.buckets),("hour",[11,12,13]))
        self.assertEqual(dict(d.menu_reads({"store_pos_segments"}))["store_pos_segments"]["dimension"],"hour")
        both=b.Decision(plan(pos_dimension="hour"),"점심이랑 저녁 중 어디에 집중할까?",[])
        self.assertEqual((both.plan.pos_dimension,both.plan.buckets),("hour",[]))
        chosen=b.Decision(plan(pos_dimension="weekday"),"점심 손님이 주말에 적어",[])
        self.assertEqual(chosen.plan.pos_dimension,"weekday")
        explicit=b.Decision(plan(pos_dimension="hour",buckets=[12]),"점심 12시만 봐줘",[])
        self.assertEqual(explicit.plan.buckets,[12])
        self.assertIsNone(b.Decision(plan(),"매출 늘리는 방법",[]).plan.pos_dimension)

    def test_segment_not_total(self):
        d=b.Decision(b.DecisionPlan(goal="수익",proposal="시간 한정",menu_name="제품",discount="10%",pos_dimension="weekday",buckets=[1,2,3,4,5],
            alternatives=[BASE,PILOT]),"평일에만 10% 할인",[])
        d.observe(b.POS,dict(status="ok",period=PERIOD,popular_menu=[dict(name="제품",quantity=12,currency="KRW")]))
        d.observe(b.MENU,dict(status="ok",menus=[dict(name="제품",is_active=True,price="150000",currency="KRW")]))
        row=dict(bucket=7,currency="KRW",units="10",orders=2,item_amount=3000,item_discount=100)
        obs=dict(status="ok",dimension="weekday",menu_name="제품",period=PERIOD,segments=[row])
        d.observe("store_pos_segments",obs)
        self.assertIsNone(d.evaluate()["price_scenario"])
        obs["segments"].extend([dict(row,bucket=2,units=2),dict(row,bucket=2,currency="USD")])
        self.assertEqual(d.evaluate()["price_scenario"]["baseline_units"],2)
        obs["period"]={}
        self.assertIsNone(d.evaluate()["price_scenario"])

    def test_continuation_and_scope(self):
        first=evaluate("20만원, 원가 8만원",proposed_price="20만원",unit_cost="8만원")
        history=[dict(role="assistant",content="요약",_slots=dict(decision=dict(menu_name="제품",inputs=first["inputs"],**first["scope"])))]
        result=evaluate("그럼 25만원이면?",history,continuation=True,reuse_inputs=["unit_cost"],proposed_price="25만원")
        self.assertEqual(result["price_scenario"]["new_unit_contribution"],170000)
        self.assertIsNone(evaluate("계속",history,continuation=True)["price_scenario"])
        result=evaluate("판매량이 아닌 손님만 절반이면?",history,continuation=True,reuse_inputs=["proposed_price"])
        self.assertEqual(result["price_scenario"]["baseline_units"],12)
        self.assertIsNone(evaluate("다른 주제",history)["price_scenario"])
        self.assertIsNone(evaluate("다른 메뉴",history,menu_name="별개",continuation=True)["price_scenario"])
        self.assertEqual(evaluate("가격 유지",history,continuation=True,reset_price=True)["price_change"]["price_delta"],0)

    def test_report_shared_values(self):
        result=evaluate("20만원 8만원",proposed_price="20만원",unit_cost="8만원")
        view=dict(kind=b.POS,period=PERIOD,price_scenario=result["price_scenario"],scenario_menu="제품")
        history=json.loads(json.dumps([dict(role="assistant",created_at="2026-12-14T10:00:00+09:00",content="매출",read_views=[view,b.choice_view(result)])],default=str))
        data=conversation_reports.evidence(history)
        facts={r["field"]:r for r in data["metrics"]}
        self.assertEqual(D(facts["simulation:8:revenue"]["value"]),1600000)
        self.assertEqual(D(facts["simulation:8:contribution"]["value"]),960000)
        self.assertEqual(facts["simulation:8:contribution"]["classification"],"scenario")
        from uuid import uuid4
        report=conversation_reports.get_report(uuid4(),uuid4(),uuid4(),"검수",data,use_saved_evidence=True)
        charts=[c for c in report["charts"] if c["labels"]=="scenario"]
        self.assertEqual(len(charts),2)
        for chart in charts:
            self.assertIn("예측 아님",chart["title"])
            for point in chart["data"]:
                self.assertEqual(point["exact_value"],report["metrics"][point["metric_index"]]["exact_value"])

    def test_option_handoff(self):
        view=dict(kind="decision_options",options=[BASE,dict(PILOT,action="재방문 쿠폰",coupon_amount=1000,coupon_minimum=8000)])
        history=[dict(role="assistant",read_views=[view])]
        with patch.object(workflow,"context",return_value=dict(name="가상",timezone="Asia/Seoul")):
            form=dict(operation="new",coupon=True,analyze=False,terms_quote="두 번째 안")
            r=workflow.campaign_draft("두 번째 안으로 쿠폰 만들어줘",history,None,None,form=form)
            self.assertEqual(r["read_views"][0]["fields"],dict(discount_amount=1000,minimum_payment_amount=8000))
            self.assertFalse(r["confirmations"])
            view["options"][1]["trial_discount"]="10%"
            self.assertFalse(workflow.campaign_draft("2번으로 쿠폰 만들어줘",history,None,None,
                                                    form={**form,"terms_quote":"2번"})["read_views"])
            self.assertFalse(workflow.campaign_draft("두 번째는 어때?",history,None,None))

    @openai_areas("decision")
    def test_advisory_path(self):
        """Model stub chooses the plan. Assert exposure, dispatch, carry and synthesis, not intent accuracy."""
        import os
        import httpx
        from test_ai_merchant_stage04 import MerchantStage04Reads
        from eatlog_api.domains.ai import agent
        case=MerchantStage04Reads()
        case.setUpClass()
        case.setUp()
        self.addCleanup(case.doCleanups)
        samples=[
            '순대국 가격을 15만원에서 20만원으로 올리면 매출이 증가하지 않을까?',
            '고급 재료를 사용하니까 30만원을 받아도 되지 않을까?',
            '가격을 20만원으로 올리고 평일에 10% 할인하면 어떨까?',
            '경쟁 매장이 가격을 30% 인하했는데 우리도 따라갈까?',
            '여유자금 3천만원으로 인테리어와 배달 주방 중 어떤 투자부터 하는 것이 좋을까?',
            '비싼 메뉴를 하나 추가하면 기존 메뉴가 저렴해 보여서 고객 구매율이 올라갈까?',
            '점심 가격을 올리고 저녁 가격을 낮추면 어떨까?',
            '할인 쿠폰을 발급하면 매출은 늘어도 이익은 줄어들까?',
            '아르바이트 직원을 추가 채용하는 것과 서빙로봇을 도입하는 것 중 어떤 방법이 좋을까?',
            '웨이팅이 긴데 테이블을 추가 설치해야 할까?',
            '예약 노쇼를 줄이기 위해 예약금을 받는 것이 좋을까?',
            '판매량이 적은 메뉴를 없애는 것이 좋을까?',
            '영업시간을 두 시간 연장하면 이익이 증가할까?',
            '고객 재방문을 늘리기 위해 멤버십을 만들고 싶어.',
            '광고비를 두 배로 늘리면 매출도 두 배가 될까?',
            '메뉴 가격을 유지하면서 제공량을 줄이면 어떨까?',
            '원가가 상승했지만 가격을 올리고 싶지 않아. 다른 방법을 찾아줘.',
            '매출 증가보다 순이익 증가가 더 중요한데 어떤 메뉴를 집중 판매해야 할까?',
            '평일 고객을 늘릴 대안을 비교하고 실제 실행 가능한 쿠폰을 만들어줘.',
            '지금까지 추천한 전략 중 가장 위험이 적은 방법을 구체적인 수치와 함께 알려줘.',
            '도시락 용기 보증제를 운영하면 회수 비용을 감당할까?',
            '빵을 마감 전에 묶어 팔면 폐기 비용을 줄일 수 있나?',
            '호텔 세탁을 외주화할지 고민이에요',
            '무인 보관함 설치가 창구 혼잡에 도움이 될까?',
            '공방 수업 정원을 줄여 만족도를 높이는 게 나을까?',
            '정기 배송을 격주로 바꾸는 게 효율적일까?',
            '농산물 직거래 대신 공동구매를 검토해줘',
            '심야에 공유 주방을 빌려주면 어떤 부담이 생길까?',
            '예약 고객에게 비대면 체크인을 제공할 가치가 있을까?',
            '오전 생산을 두 번으로 나눌 때 비용과 효과를 따져줘']
        def ask(question,mode="auto",history=None):
            outputs=[]
            def reply(client,url,json,**kw):
                if not outputs:
                    self.assertIn(b.TOOL,[t["name"] for t in json["tools"]],question)
                    if mode!="auto":
                        self.assertIn(agent.MODE_SETTINGS[mode][1],json["instructions"])
                    plan=dict(goal="운영 검토",proposal=question,alternatives=[BASE,PILOT],evidence_tools=["store_operations_report"])
                    output=dict(type="function_call",call_id="choice",name=b.TOOL,arguments=dumps(plan))
                else:
                    payload=loads(json["input"][-1]["output"])
                    self.assertEqual(len(payload["economic_analysis"]),8)
                    self.assertIn("Compare change and status_quo", json["instructions"])
                    self.assertIn("challenge it and consider reversal or redesign", json["instructions"])
                    if mode != "auto":
                        direction = agent.MODE_SETTINGS[mode][1]
                        self.assertEqual(json["instructions"].count(direction), 1)
                        self.assertIn(direction, json["text"]["format"]["schema"]["properties"]["answer"]["description"])
                        self.assertEqual(json["tool_choice"], "none")
                    else:
                        self.assertNotIn("이번 턴의 답변 방향",json["instructions"])
                        self.assertIn(agent.AUTO_FOCUS, json["instructions"])
                    self.assertIn("store_operations_report",payload["verified_facts"]["evidence_tools"])
                    text="조건부 시험을 검토하세요."
                    if "text" in json:
                        text=dumps(dict(answer=text,display_tools=[]))
                    output=dict(type="message",content=[dict(type="output_text",text=text)])
                outputs.append(output)
                return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[output]})
            dumps,loads=json.dumps,json.loads
            with patch.dict(os.environ,{"OPENAI_API_KEY":"offline-fixture"}),patch.object(httpx.Client,"post",reply):
                result=agent.respond(question,[],"merchant",case.owner,case.store,answer_mode=mode,trusted_history=history or [])
            self.assertFalse(result["confirmations"])
            self.assertTrue(any(v["kind"]=="decision_options" for v in result["read_views"]))
            self.assertEqual(result["tools_used"].count("store_operations_report"),1)
            return result
        for i,question in enumerate(samples):
            with self.subTest(case=i+1):
                ask(question)
        for mode in ["auto",*agent.MODE_SETTINGS]:
            with self.subTest(mode=mode):
                ask(samples[-1],mode)
