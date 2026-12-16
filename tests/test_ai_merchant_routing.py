import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from eatlog_api.domains.ai import agent, merchant_routing as routing


class MerchantRoutingTests(unittest.TestCase):
    def test_audit_accepts_only_registered_decision_name(self):
        from datetime import datetime, timezone
        from eatlog_api.domains.ai import audit
        with patch.object(audit.auth, "connection") as db:
            log = audit.ExecutionAudit(uuid4(), "merchant", uuid4())
            for name, expected in [(routing.business_decision.TOOL, "evaluate_business_decision"),
                                   ("unrecognized_private_input", "unknown")]:
                log.tool(name, "completed", datetime.now(timezone.utc))
                self.assertEqual(db.return_value.__enter__.return_value.execute.call_args.args[1][2], expected)

    def capture(self, question, expand=False, history=None, read=None, mode="auto"):
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            output = {"type":"message","content":[{"type":"output_text","text":"확인했습니다."}]}
            if expand and len(requests) == 1:
                output = {"type":"function_call","name":routing.EXPAND,
                          "arguments":json.dumps(expand if isinstance(expand, dict) else {}),"call_id":"more"}
            if read and len(requests) == 1:
                output = {"type":"function_call","name":read[0],"arguments":json.dumps(read[1]),"call_id":"read"}
            return httpx.Response(200, json={"status":"completed","output":[output]})

        client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY":"offline","EATLOG_OPENAI_MODEL":"gpt-6-luna"}), \
                patch.object(agent.write_preview, "current_scope", return_value=None), \
                patch.object(httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(handler))):
            result = agent.respond(question, [], "merchant", uuid4(), uuid4(), trusted_history=history or [], answer_mode=mode)
        self.assertEqual(result["answer"], "확인했습니다.")
        return requests

    def test_one_pass_greeting_and_no_auto_rewrite(self):
        for mode in ("auto", "creative", "strategy", "analysis"):
            request, = self.capture("안녕하세요!", mode=mode)
            self.assertEqual(request["tools"], [])
            self.assertLess(len(request["instructions"]), 900)
        self.assertEqual(len(self.capture("고마워요")), 1)
        first, = self.capture("운영 방법 알려줘", mode="creative")
        self.assertEqual([t["name"] for t in first["tools"]], [routing.EXPAND])
        self.assertEqual(first["temperature"], 0.9)

    def test_natural_prompts_all_modes(self):
        for mode in ("auto","analysis","strategy","creative"):
            for q in ("고마워요", "안녕 반가워"):
                request, = self.capture(q, mode=mode)
                self.assertFalse(request["tools"])
            for q in ("메뉴 가격이 적당한지 알려줘", "지난달 매출이 왜 떨어졌는지 알려줘",
                      "매출을 25% 늘리려면 어떻게 해야 해?", "장비 렌탈이 경제적일까?"):
                request, = self.capture(q, mode=mode)
                names = {t["name"] for t in request["tools"]}
                self.assertTrue({"evaluate_business_decision", "store_recorded_payments",
                                 "external_public_search", "store_menu_settings"} <= names, q)
                self.assertEqual(request["temperature"], 0.2)
            for q in ("비가 올 때 쓸 환영 문구를 써줘", "직원 간 의사소통 개선 방법 알려줘"):
                request, = self.capture(q, mode=mode)
                self.assertEqual([t["name"] for t in request["tools"]], [routing.EXPAND])

    def test_targeted_expansion_keeps_registry_and_resets_temperature(self):
        first, second = self.capture("환영 문구 써줘",
                                     {"areas":["decision","feedback"]}, mode="creative")
        self.assertEqual((first["temperature"],second["temperature"]), (0.9,0.2))
        names = {t["name"] for t in second["tools"]}
        self.assertTrue({"store_reviews","evaluate_business_decision"} <= names)
        self.assertFalse(names & {routing.EXPAND, "store_staff_summary","prepare_write_preview"})
        self.assertIn("evaluate_business_decision", second["instructions"])
        for text in ('{"areas":["unexpected"]}','{"areas":["menu"],"store_id":1}', '[]', 'bad'):
            self.assertIsNone(routing.expansion(text))

    def test_advice_uses_aggregates_without_order_or_visitor_details(self):
        first, second = self.capture("메뉴 가격이 합리적인지 분석해줘", {"areas":["visits","pos"]})
        names = {t["name"] for t in first["tools"]}
        self.assertTrue({"store_visit_comparison","store_pos_report","store_recorded_payments"} <= names)
        detail = {"store_visit_orders","store_order_detail"}
        self.assertFalse(names & detail)
        self.assertTrue(detail <= {t["name"] for t in second["tools"]})

    def test_batched_evidence_reaches_final_request_without_another_selection(self):
        self._growth_turn(False)

    def test_model_writes_advice_using_verified_store_fields(self):
        self._growth_turn(True)

    def _growth_turn(self, bound):
        from test_ai_decision_support import BASE, PILOT
        from unittest.mock import MagicMock
        from eatlog_api.domains.ai import harness
        period = dict(start_date="2026-11-01",end_date="2026-11-30",timezone="Asia/Seoul")
        reads = {
            "store_recorded_payments": dict(period=period,current=[dict(currency="KRW",net_amount="16000")],
                previous=[dict(currency="KRW",net_amount="12000")]),
            "store_visit_comparison": dict(current=dict(visit_count=4,guest_count=9),previous=dict(guest_count=7)),
            "store_pos_report": dict(period=period,orders_by_status={"paid":3},
                popular_menu=[dict(name="실험 상품",quantity="7",orders=3,private_note="PRIVATE_SENTINEL")]),
        }
        requests=[]
        def respond(req):
            wire=json.loads(req.content)
            requests.append(wire)
            if len(requests)==1:
                plan=dict(goal="운영",proposal="판매 활성화",alternatives=[BASE,PILOT],
                          evidence_tools=[*reads,"store_pos_report"])
                item=dict(type="function_call",name="evaluate_business_decision",
                          arguments=json.dumps(plan),call_id="plan")
            else:
                answer=dict(answer="주문당 구매 품목을 살펴보세요.",option=0,next_step="defer",display_tools=[])
                if bound:
                    schema=wire["text"]["format"]["schema"]
                    self.assertIn("public_claims",schema["required"])
                    self.assertIn("{{store.difference}}=4,000원",schema["properties"]["answer"]["description"])
                    answer.update(answer="목표까지 {{store.difference}} 남았습니다.\n\n건당 순액을 유지하면 매장 전체 주문 {{store.extra_orders_if_net_per_order_fixed}}을 더 확보하세요.",
                                  public_claims=["불필요한 외부 주장 https://example.org"])
                item=dict(type="message",content=[dict(type="output_text",text=json.dumps(answer))])
            return httpx.Response(200,json=dict(status="completed",output=[item]))
        client=httpx.Client
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value=None
        with patch.dict(os.environ,dict(OPENAI_API_KEY="mock",EATLOG_OPENAI_MODEL="gpt-6-luna",DEEPSEEK_ENABLED="false")), \
                patch.object(agent.auth,"connection",return_value=db), \
                patch.object(agent.write_preview,"current_scope",return_value=None), \
                patch.object(agent.read_views,"project",return_value=None), \
                patch.object(harness,"dispatch",side_effect=lambda name,*a: dict(status="ok",**reads[name])) as dispatch, \
                patch.object(httpx,"Client",side_effect=lambda **kw: client(transport=httpx.MockTransport(respond))):
            response=agent.respond("매출을 25% 늘리는 방법 알려줘",[],"merchant",uuid4(),uuid4(),answer_mode="strategy")
        self.assertEqual([c.args[0] for c in dispatch.call_args_list],list(reads))
        first, final = requests
        self.assertEqual(final["tools"],[])
        self.assertIn("one concrete trial",final["instructions"])
        self.assertNotIn("PRIVATE_SENTINEL",str(final))
        self.assertLess(len(final["instructions"]),len(first["instructions"]))
        state=json.loads(final["input"][-1]["output"])
        self.assertEqual(len(state["economic_analysis"]),8)
        facts=state["verified_facts"]
        self.assertEqual(facts["growth_goal"]["target"],"20000")
        execution=facts["growth_goal"]["execution"]
        self.assertEqual(response["read_views"][0]["growth_goal"]["execution"],execution)
        if bound:
            self.assertEqual(response["answer"],"목표까지 4,000원 남았습니다.\n\n건당 순액을 유지하면 매장 전체 주문 1건을 더 확보하세요.")
        else:
            self.assertEqual(response["answer"],"주문당 구매 품목을 살펴보세요.")
        self.assertEqual(response["read_views"][0]["growth_goal"]["target"],"20000")
        self.assertEqual(execution["daily_gap_krw"],134)
        self.assertEqual(execution["extra_krw_per_order_if_count_fixed"],1334)
        self.assertEqual(execution["extra_orders_if_net_per_order_fixed"],1)
        last=state["economic_analysis"][-1]["result"]
        self.assertEqual(last["status_quo"]["gap_if_unchanged_krw"],"4000")
        growth=next(row for row in last["tradeoffs"] if row.get("scope")=="growth")
        self.assertEqual((growth["additional_orders"],growth["uplift_per_order_krw"]),(1,1334))
        self.assertIsNone(growth["mixed"])
        op=facts["operations"]
        self.assertEqual(op["store_recorded_payments"]["previous_payments"][0]["net_amount"],"12000")
        self.assertEqual(op["store_visit_comparison"]["current"]["guest_count"],9)
        self.assertEqual(op["store_pos_report"]["popular_menu"][0]["quantity"],"7")

    def test_growth_hurdles_are_conditional_and_survive_missing_market_data(self):
        from eatlog_api.domains.ai import decision_metrics, external_search
        period=dict(start_date="2026-11-01",end_date="2026-11-30",timezone="Asia/Seoul")
        pos=dict(period=period,orders_by_status={"paid":8,"cancelled":7})
        def goal(**changes):
            return decision_metrics.payment_goal("매출을 30% 늘리려면?",dict(
                store_recorded_payments=dict(period=period,payments=[dict(currency="KRW",net_amount="1800000")]),
                store_pos_report={**pos,**changes}))
        facts=dict(growth_goal=goal())
        self.assertEqual(facts["growth_goal"]["target"],"2340000")
        combined = facts["growth_goal"]["execution"]["combined_case"]
        self.assertEqual(combined["extra_orders"],1)
        self.assertEqual(combined["extra_krw_per_order"],35000)
        self.assertEqual((8+1)*(1800000//8+35000),2340000)
        for line in ("주문 수를 유지한다면 건당 67,500원을 더 확보해야 합니다.",
                     "건당 순액을 유지한다면 주문이 3건 더 필요합니다.","하루 평균 18,000원이 더 필요합니다."):
            def filtered(text):
                return external_search.unavailable_answer(dict(cause="empty"),text,True,facts=facts,optional=True)
            self.assertIn(line,filtered(line))
            wrong=line.replace("67,500","67,499").replace("3건","2건").replace("18,000","18,001")
            self.assertNotIn(wrong,filtered(wrong))
        for changes in (dict(period={**period,"timezone":"UTC"}),dict(orders_by_status={"paid":0}),
                        dict(period={**period,"start_date":"2026-11-02"}),dict(popular_menu=[dict(currency="USD")])):
            self.assertEqual(goal(**changes)["execution"],dict(calendar_days=30,daily_gap_krw=18000))

    def test_planned_breakdowns_share_dates_without_second_selection(self):
        from test_ai_decision_support import BASE, PILOT
        from eatlog_api.domains.ai import business_decision as b, harness
        dates=dict(start_date="2026-11-01",end_date="2026-11-30")
        reads=dict(store_pos_segments=dict(dimension="weekday",segments=[]),
                   store_refunds=dict(totals=[dict(currency="KRW",amount="850")],
                                      refunds=[dict(payment_ref="PRIVATE_SENTINEL")]))
        plan=b.DecisionPlan(goal="운영",proposal="판매 분석",alternatives=[BASE,PILOT],evidence_tools=list(reads))
        decision=b.Decision(plan,"지난달 매출 변화",[])
        with patch.object(agent.read_views,"project",return_value=None), patch.object(
                harness,"dispatch",side_effect=lambda name,*a:dict(status="ok",**reads[name])) as dispatch:
            agent._collect_decision_reads(decision,[dict(name=n) for n in reads],[],harness.Budget(),None,
                uuid4(),uuid4(),may_research=False,search_attempted=False,used=[],merchant_views=[],dates=dates)
        self.assertEqual([c.args[0] for c in dispatch.call_args_list],list(reads))
        for call in dispatch.call_args_list:
            self.assertTrue(dates.items() <= call.args[1].items())
        self.assertEqual(decision.reads(reads),[])
        facts=decision.evaluate()["verified_facts"]
        self.assertEqual(facts["operations"]["store_refunds"]["totals"],reads["store_refunds"]["totals"])
        self.assertNotIn("PRIVATE_SENTINEL",str(facts))

    def test_invalid_plan_correction_never_dispatches_invalid_inputs(self):
        from test_ai_decision_support import BASE, PILOT
        from unittest.mock import MagicMock
        from eatlog_api.domains.ai import harness
        from fastapi import HTTPException
        requests=[]
        def respond(req):
            wire=json.loads(req.content)
            requests.append(wire)
            if len(requests)<=2:
                plan=dict(goal="운영",proposal="판매 개선",alternatives=[BASE,PILOT])
                if len(requests)==1 or invalid_again:
                    plan.update(period_days=31, PRIVATE_SENTINEL="hidden")
                item=dict(type="function_call",name="evaluate_business_decision",
                          arguments=json.dumps(plan),call_id=f"plan{len(requests)}")
            else:
                answer=dict(answer="조건을 확인하세요.",option=0,next_step="defer",display_tools=[])
                item=dict(type="message",content=[dict(type="output_text",text=json.dumps(answer))])
            return httpx.Response(200,json=dict(status="completed",output=[item]))
        client=httpx.Client
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value=None
        for invalid_again in (False,True):
            requests.clear()
            with patch.dict(os.environ,dict(OPENAI_API_KEY="mock",EATLOG_OPENAI_MODEL="gpt-6-luna",DEEPSEEK_ENABLED="false")), \
                    patch.object(agent.auth,"connection",return_value=db), \
                    patch.object(agent.write_preview,"current_scope",return_value=None), \
                    patch.object(harness,"dispatch") as dispatch, self.assertLogs("uvicorn.error") as logs, \
                    patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(respond))):
                def ask():
                    return agent.respond("매출 개선 전략",[],"merchant",uuid4(),uuid4())
                if invalid_again:
                    with self.assertRaises(HTTPException) as err:
                        ask()
                    self.assertEqual(err.exception.detail["code"],"AI_DECISION_PLAN_INVALID")
                else:
                    self.assertTrue(ask()["answer"])
                self.assertEqual(len(requests),2 if invalid_again else 3)
                self.assertEqual([t["name"] for t in requests[1]["tools"]],["evaluate_business_decision"])
                self.assertIn("period_days",str(logs.output))
                self.assertNotIn("PRIVATE_SENTINEL",str(logs.output)+str(requests[1:]))
                dispatch.assert_not_called()

    def test_sales_end_after_correct_period_including_empty(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        day = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
        with patch.object(agent.auth, "connection") as db, patch.object(agent.harness.tools, "execute") as execute:
            db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
            for name, args, data in [
                ("store_recorded_payments", {"start_date":day,"end_date":day},
                 {"period":{"start_date":day,"end_date":day,"timezone":"Asia/Seoul"},"current":[],"previous":[]}),
                ("store_sales_summary", {"period":"today"}, {"summary":{"paid_totals_by_currency":[]}}),
            ]:
                execute.return_value = {"status":"ok", **data}
                first, final = self.capture("오늘 매출 얼마야?", read=(name,args))
                self.assertIn(name, {t["name"] for t in first["tools"]})
                self.assertEqual(final["tool_choice"], "none")
                self.assertEqual(final["tools"], [])
                self.assertEqual(final["input"][-1]["call_id"], "read")

    def test_report_dates_apply_before_dispatch(self):
        from datetime import date, datetime
        from zoneinfo import ZoneInfo
        day = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
        with patch.object(agent.auth, "connection") as db, patch.object(agent.harness.tools, "execute") as execute:
            db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
            execute.return_value = {"status":"ok","current":[],"period":{"start_date":day,"end_date":day}}
            _, final = self.capture("오늘 매출 얼마야?", read=("store_recorded_payments",{"period_days":7}))
            self.assertEqual(final["tools"], [])
            bound = execute.call_args.args[1]
            self.assertEqual((bound.start_date, bound.end_date), (date.fromisoformat(day),)*2)
        today = date(2024,3,5)
        span = routing.reporting_dates("지난달 매출 감소 원인 알려줘", None, today)
        self.assertEqual(span, {"start_date":"2024-02-01","end_date":"2024-02-29"})
        self.assertEqual(routing.report_args("store_pos_report",{},span),span)
        self.assertEqual(routing.report_args("store_visit_comparison",{},span),{})
        self.assertFalse(routing.reporting_dates("지난달과 이번달 매출 비교",None,today))

    def test_wrong_period_or_mixed_request_keeps_options(self):
        from datetime import date
        for question in ("오늘 매출 알려줘", "오늘 매출과 환불 추이 분석해줘", "오늘 매출 확인하고 PDF 저장"):
            plan = routing.route(question, [], "auto", "merchant_data", preferred=None, selected=None, roster=False)
            self.assertFalse(plan.covers_sales("store_recorded_payments", {}, {
                "status":"ok","current":[],"period":{"start_date":"2026-06-01","end_date":"2026-06-07"}
            }, date(2026,6,7)))
            if question != "오늘 매출 알려줘":
                self.assertFalse(plan.sales_window)

    def test_simple_read_keeps_model_and_excludes_unrelated_domains(self):
        request = self.capture("오늘 매출 얼마야?")[0]
        names = {t["name"] for t in request["tools"]}
        self.assertIn("store_recorded_payments", names)
        self.assertIn(routing.EXPAND, names)
        self.assertTrue(names.isdisjoint({"store_reviews","external_public_search","prepare_write_preview"}))
        self.assertNotIn("store_customer_booking_analysis", request["instructions"])

    def test_expansion_restores_only_authorized_tools(self):
        first, second = self.capture("오늘 매출 얼마야?", True)
        names = {t["name"] for t in second["tools"]}
        self.assertGreater(len(names), len(first["tools"]))
        self.assertIn("store_reviews", names)
        self.assertNotIn(routing.EXPAND, names)
        self.assertNotIn("prepare_write_preview", names)
        self.assertEqual(second["input"][-1]["call_id"], "more")

    def test_booking_queue_and_price_advice(self):
        request = self.capture("예약과 웨이팅 현황 알려줘")[0]
        names = {t["name"] for t in request["tools"]}
        self.assertTrue({"store_current_waiting","store_reservations"} <= names)
        request = self.capture("디저트 가격 인상은 어떨까?")[0]
        names = {t["name"] for t in request["tools"]}
        self.assertTrue({"store_menu_settings","evaluate_business_decision","external_public_search"} <= names)

    def test_greeting_and_unrecognized_followup(self):
        self.assertFalse(self.capture("안녕")[0]["tools"])
        self.assertIsNone(routing.route("그건?", [{}], "auto", "general",
                                        preferred=None, selected=None, roster=False))

    def test_incomplete_task_retains_full_context(self):
        history = [{"role":"assistant","content":"필수 정보가 필요합니다.",
                    "_slots":{"missing":["date"],"tool":"store_reservations"}}]
        request = self.capture("오늘 매출 얼마야?", history=history)[0]
        names = {t["name"] for t in request["tools"]}
        self.assertTrue({"store_reservations","store_recorded_payments"} <= names)
        self.assertNotIn(routing.EXPAND, names)
        self.assertIn("Previous scoped fields", request["instructions"])

    def test_preview_schema_and_final_turn_budget(self):
        plan = routing.route("전화 예약을 등록해줘", [], "prepare", "merchant_data",
                             preferred=None, selected=None, roster=False)
        preview = {"name":"prepare_write_preview","parameters":{"required":["request"]}}
        payload = {"tools":[preview, {"name":"store_reviews"}]}
        self.assertEqual(plan.select(payload, can_expand=False), [preview])
        self.assertEqual(plan.select(dict(payload, tool_choice="none"), can_expand=True), [])
