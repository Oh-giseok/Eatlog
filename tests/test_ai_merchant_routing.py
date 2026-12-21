import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from merchant_planner import openai_areas, shadow_shortlist
from eatlog_api.domains.ai import agent, merchant_routing as routing


class MerchantRoutingTests(unittest.TestCase):
    def test_monetary_followup_keeps_decision_optional_before_report_fallback(self):
        from eatlog_api.domains.ai import business_decision as b
        history = [{"role":"user","content":"세탁 서비스 가격을 올릴까?"}]
        for message in ("나는 20만원으로 올려도 충분히 팔릴 것 같은데?", "그럼 32,000원이면?"):
            for available in (True, False):
                scope = routing.route(message, history, "auto", previous_decision=True, report_available=available)
                payload = {"instructions":"", "tools":[], "tool_choice":"auto"}
                agent._offer_decision(payload, "merchant", may_research=False, message=message)
                request = scope.request(payload, True, "", "", "", "")
                definition = next(t for t in request["tools"] if t["name"] == b.TOOL)
                self.assertIn("proposed_price", definition["parameters"]["required"])
                self.assertEqual(request["tool_choice"],"auto")
        self.assertNotIn(b.TOOL,routing.route("야",history,"auto", previous_decision=True).names)

    def test_queue_roster_keeps_crm_separate_and_expandable(self):
        for msg in ("대기 고객 목록", "대기중인 고객님 목록 보여줘", "웨이팅 손님 명단", "호출 중인 고객"):
            plan = routing.route(msg, [{"role": "user", "content": "현재 웨이팅"}], "auto")
            self.assertIn("store_active_waitlist", plan.names)
            self.assertNotIn("store_customers", plan.names)
            self.assertIn("store_customers", plan.extend({"crm"}).names)
        for msg in ("고객 목록", "대기 고객과 CRM 고객 목록 따로 보여줘"):
            self.assertIn("store_customers", routing.route(msg, [], "auto").names)

    def test_waitlist_seat_snapshot_survives_empty_display_selection(self):
        from eatlog_api.domains.ai.presentation import visible
        entry = {"kind": "store_waitlist_entry"}
        pos = {"kind": "store_pos_tables", "tables": [{"pos_state": "occupied"}] * 8}
        seats = {"kind": "store_current_seats", "status": "ok"}
        def cards(views, selected=(), confirmations=()):
            return visible(dict(read_views=views, _display_tools=list(selected),
                                confirmations=list(confirmations)))["read_views"]
        self.assertEqual(cards([entry, pos]), [pos])
        self.assertEqual(cards([entry, pos, seats], ["store_pos_tables"]), [seats])
        self.assertEqual(cards([entry, pos], confirmations=[{}]), [])
        self.assertEqual(cards([pos]), [])
        self.assertEqual(cards([entry]), [])

    @openai_areas("queue", "operations")
    def test_partial_read_keeps_summary_and_model_explanation(self):
        from eatlog_api.domains.ai import presentation, audit
        from fastapi import HTTPException
        answer = "대기 중인 팀은 1팀입니다. 팀별 목록은 확인하지 못했습니다."
        requests = []
        def model(request):
            data = json.loads(request.content)
            requests.append(data)
            if len(requests) == 1:
                output = [dict(type="function_call", name=name, arguments=json.dumps(args), call_id=name)
                          for name, args in (("store_current_waiting", {}),
                                             ("store_active_waitlist", {"status": "invalid"}))]
            else:
                self.assertIn("AI_TOOL_SCHEMA_INVALID", str(data["input"]))
                self.assertIn("waiting_teams", str(data["input"]))
                self.assertNotIn("store_customers", {t["name"] for t in data.get("tools", [])})
                self.assertNotIn("text", data)  # only one successful card
                output = [dict(type="message", content=[dict(type="output_text", text=answer)])]
            return httpx.Response(200, json={"status":"completed", "output":output})
        real = httpx.Client
        summary = dict(status="ok", waiting_teams=1, called_teams=0, waiting_people=2, called_people=0)
        with patch.dict(os.environ, OPENAI_API_KEY="mock", EATLOG_OPENAI_MODEL="mock"), \
                patch.object(httpx, "Client", side_effect=lambda **kw: real(transport=httpx.MockTransport(model))), \
                patch.object(agent.harness, "dispatch", return_value=summary), patch.object(audit,"current") as current:
            result = agent.respond("대기 고객 목록", [], "merchant", uuid4(), uuid4(), trusted_history=[])
        self.assertEqual(result["answer"], answer)
        self.assertEqual(presentation.visible(result)["read_views"][0]["kind"], "store_current_waiting")
        self.assertEqual(current.return_value.tool.call_args.kwargs["failure_code"], "AI_TOOL_SCHEMA_INVALID")
        self.assertEqual(audit.tool_failure_code(HTTPException(409, {"code":"AI_PRIVATE_VALUE"})), "AI_TOOL_CONFLICT")
        self.assertEqual(audit.tool_failure_code(HTTPException(409, {"code":"AI_TABLE_UNAVAILABLE"})), "AI_TABLE_UNAVAILABLE")

    def test_explicit_weekday_guard(self):
        from fastapi import HTTPException
        from eatlog_api.domains.ai.merchant_settings import verify_weekly_scope
        def check(message, days):
            verify_weekly_scope(message,dict(action="replace_weekly_hours",edits=[dict(days=days,operation="clear_break")]))
        for message, correct, wrong in [("금요일 브레이크 타임 없애줘",["금"],["토"]),
                                        ("월요일 휴게시간 삭제",["월"],["화"]),
                                        ("평일만 브레이크타임 삭제","평일",["화","수","목","금","토"])]:
            check(message,correct)
            with self.assertRaises(HTTPException) as error:
                check(message,wrong)
            self.assertEqual(error.exception.detail["code"],"AI_HOURS_DAY_MISMATCH")

    def test_explicit_plan_calendar_and_research_choice(self):
        from eatlog_api.domains.ai.business_decision import Decision, DecisionPlan
        plan = dict(goal="원가",proposal="검토",market_basis="local_offer",
                    alternatives=[dict(action="조사",benefit_hypothesis="정보",cost_or_risk="시간",
                                       measure="원가",stop_condition="기간 종료")])
        for overrides, expected in (({},True),({"requires_research":False},False),
                                    ({"requires_research":True,"market_basis":"internal"},True)):
            decision=Decision(DecisionPlan(**{**plan,**overrides}),"원가 검토",[])
            self.assertEqual(decision.needs_market(),expected)
        for end in (None,"2026-01-01","2026-05-20"):
            with self.assertRaises(ValueError):
                DecisionPlan(**plan,start_date="2026-02-01",end_date=end)
        chosen=DecisionPlan(**plan,start_date="2026-02-01",end_date="2026-02-28")
        self.assertEqual(chosen.end_date.day,28)

    def test_audit_accepts_only_registered_decision_name(self):
        from datetime import datetime, timezone
        from eatlog_api.domains.ai import audit
        with patch.object(audit.auth, "connection") as db:
            log = audit.ExecutionAudit(uuid4(), "merchant", uuid4())
            for name, expected in [(routing.business_decision.TOOL, "evaluate_business_decision"),
                                   ("unrecognized_private_input", "unknown")]:
                log.tool(name, "completed", datetime.now(timezone.utc))
                self.assertEqual(db.return_value.__enter__.return_value.execute.call_args.args[1][2], expected)

    def capture(self, question, expand=False, history=None, read=None, mode="auto", context=None, answer="확인했습니다.", expected=None):
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            output = {"type":"message","content":[{"type":"output_text","text":answer}]}
            if requests[-1].get("text", {}).get("format", {}).get("name") == "merchant_choices":
                output["content"][0]["text"] = json.dumps(dict(choices=[dict(task="read",topic="sales",fields=[])]))
            elif requests[-1].get("text", {}).get("format", {}).get("name") == "clarify_task":
                output["content"][0]["text"] = json.dumps({"question":answer})
            elif requests[-1].get("text", {}).get("format", {}).get("name") == "merchant_turn":
                output["content"][0]["text"] = json.dumps(
                    {"answer":"","request_quote":question,"areas":expand["areas"]} if expand else
                    {"answer":answer,"request_quote":"","areas":[]})
            elif expand and len(requests) == 1:
                output = {"type":"function_call","name":routing.EXPAND,
                          "arguments":json.dumps(expand if isinstance(expand, dict) else {}),"call_id":"more"}
            if read and len(requests) == 1:
                output = {"type":"function_call","name":read[0],"arguments":json.dumps(read[1]),"call_id":"read"}
            return httpx.Response(200, json={"status":"completed","output":[output]})

        client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY":"offline","EATLOG_OPENAI_MODEL":"gpt-6-luna"}), \
                patch.object(agent.write_preview, "current_scope", return_value=None), \
                patch.object(httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(handler))):
            result = agent.respond(question, [], "merchant", uuid4(), uuid4(), trusted_history=history or [], answer_mode=mode, screen_context=context)
        if requests[0].get("text", {}).get("format", {}).get("name") == "merchant_choices":
            from eatlog_api.domains.ai import presentation
            self.assertTrue(result["_slots"]["merchant_choices"])
            self.assertTrue(result["_slots"]["choice_question"])
            self.assertIn("맞나요?",result["answer"])
            self.assertFalse(presentation.visible(result).get("read_views"))
            self.assertFalse(result["tools_used"])
        else:
            self.assertEqual(result["answer"], expected or answer)
        return requests

    def test_model_owns_choice_fields_without_invented_fallback(self):
        from eatlog_api.domains.ai import merchant_choices as mc
        self.assertEqual(mc.options([],"최근 30일 매출 비교"),{})
        raw=json.dumps(dict(choices=[dict(task="analysis",topic="sales",fields=["metric","period"])]))
        choices=mc.options([dict(type="message",content=[dict(type="output_text",text=raw)])],"최근 30일 매출 비교")
        self.assertEqual(choices,{"매출 분석":dict(task="analysis",topic="sales",fields=["비교 지표","조회 기간"])})

    def test_report_candidates_require_a_current_request(self):
        from eatlog_api.domains.ai import merchant_choices as mc
        rows=[dict(task="analysis_report",topic="operations",fields=[]),
              dict(task="report",topic="report",fields=[]),
              dict(task="read",topic="report",fields=[]),
              dict(task="analysis",topic="visits",fields=[])]
        items=[dict(type="message",content=[dict(type="output_text",text=json.dumps(dict(choices=rows)))])]
        for q in ("요즘 우리 매장 좀 봐줘","손님이 줄었는데 왜 그래?", "매출 정리해줘",
                  "보고서는 필요 없고 원인만 알려줘","보고서 작성 방법 알려줘","PDF로 만들지 말고 설명만"):
            props=mc.format_for(q)["format"]["schema"]["properties"]["choices"]["items"]["properties"]
            self.assertNotIn("report",props["topic"]["enum"])
            self.assertNotIn("analysis_report",props["task"]["enum"])
            self.assertEqual(list(mc.options(items,q)),["방문 분석"])
        for q in ("매출 보고서로 작성해줘","지난번 보고서 보여줘","PDF로 저장해줘"):
            self.assertEqual(sum("보고서" in k for k in mc.options(items,q)),1)
        self.assertIn("보고서 조회",mc.options(items,"지난번 보고서 보여줘"))
        self.assertIn("분석 보고서 작성",mc.options(items,"PDF로 저장해줘"))
        self.assertIn("analysis_report",mc.FORMAT["format"]["schema"]["properties"]["choices"]["items"]["properties"]["task"]["enum"])

    def test_report_scope_survives_jev_uncertainty_and_yes(self):
        from eatlog_api.domains.ai import merchant_choices as mc, jev
        q="우리 매장의 최근 30일간 매출, 방문 고객, 예약,\n웨이팅, 재방문율, 메뉴별 판매 실적을 종합적으로 분석해줘.\n\n매장의 강점과 문제점을 객관적으로 평가하고,\n경제적 관점에서 개선 우선순위를 정해줘.\n\n각 개선안의 기대 효과, 위험 요소, 실행 방법,\n성과 측정 지표까지 포함해서 경영 분석 보고서로 작성해줘."
        topics=["sales","visits","booking","queue","pos"]
        self.assertEqual(mc.report_tasks(q),("analysis_report",))
        for how in ("보고서 작성 방법 알려줘","보고서 작성법 알려줘","보고서로 작성하지 마"):
            self.assertFalse(mc.permits_report(how))
        ballot=dict(choices=[dict(task="analysis_report",topic="sales",topics=topics,fields=[])])
        def handler(request):
            body=json.loads(request.content)
            self.assertFalse(body["tools"])
            schema=body["text"]["format"]["schema"]["properties"]["choices"]
            self.assertEqual(schema["maxItems"],1)
            self.assertEqual(schema["items"]["properties"]["task"]["enum"],["analysis_report"])
            output=dict(type="message",content=[dict(type="output_text",text=json.dumps(ballot))])
            return httpx.Response(200,json=dict(status="completed",output=[output]))
        client=httpx.Client
        with patch.dict(os.environ,JEV_MODE="active",OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), patch.object(
                jev,"classify",return_value=jev.Hint("unclear",frozenset(),None)), patch.object(
                httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            result=agent.respond(q,[],"merchant",uuid4(),uuid4(),trusted_history=[])
        self.assertIn("한 건의 분석 보고서",result["answer"])
        self.assertFalse(result.get("read_views"))
        self.assertFalse(result.get("report_request"))
        slots=result["_slots"]
        self.assertIsNone(mc.selection(slots,"네 말고 예약만",original=q))
        self.assertEqual(mc.selection(slots,"네",original=q)["topics"],topics)
        history=[dict(role="user",content=q),dict(role="assistant",content=result["answer"],_slots=slots)]
        with patch.dict(os.environ,JEV_MODE="active"),patch.object(jev,"classify",side_effect=AssertionError):
            first,=self.capture("네",history=history)
        offered={t["name"] for t in first["tools"]}
        self.assertTrue({"plan_analysis_report","store_recorded_payments","store_repeat_visits",
                         "store_booking_comparison","store_current_waiting","store_pos_report"} <= offered)
        self.assertIn("최근 30일",str(first["input"]))

    def test_uncertain_report_goes_to_fresh_plan_without_intermediate_selection(self):
        from eatlog_api.domains.ai import jev
        seen=[]
        def handler(request):
            body=json.loads(request.content)
            seen.append(body)
            if len(seen)==1:
                self.assertEqual(body["text"]["format"]["name"],"merchant_resolution")
                self.assertFalse(body["tools"])
                answer=json.dumps(dict(state="ready",intent="analysis",action="none",output="file",
                    domains=["booking","queue","visits","sales","pos"],missing_fields=[],review="main"))
            else:
                self.assertTrue({"plan_analysis_report","store_booking_comparison","store_current_waiting",
                      "store_repeat_visits","store_recorded_payments","store_pos_report"} <= {t["name"] for t in body["tools"]})
                answer="근거를 확인할 수 없습니다."
            out=dict(type="message",content=[dict(type="output_text",text=answer)])
            return httpx.Response(200,json=dict(status="completed",output=[out]))
        client=httpx.Client
        with patch.dict(os.environ,JEV_MODE="active",OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), patch.object(
                jev,"classify",return_value=jev.Hint("unclear",frozenset(),None,verify=True)), patch.object(
                httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            result=agent.respond("최근 매출, 예약, 방문, 웨이팅, 메뉴 판매를 분석해 보고서로 작성해줘",[],
                                 "merchant",uuid4(),uuid4(),trusted_history=[])
        self.assertEqual(len(seen),2)
        self.assertFalse(result.get("report_request"))
        self.assertFalse(result.get("read_views"))

    def test_direct_clarification_is_not_execution(self):
        from eatlog_api.domains.ai import merchant_choices as mc,jev
        client=httpx.Client
        def handler(request):
            body=json.loads(request.content)
            names={t["name"] for t in body["tools"]}
            self.assertIn(mc.CLARIFY,names)
            self.assertNotIn("plan_analysis_report",names)
            self.assertNotIn("save_conversation_report",names)
            self.assertNotIn("merchant_resolution",str(body.get("text")))
            question=dict(type="function_call",name=mc.CLARIFY,call_id="q",
                          arguments=json.dumps(dict(choices=[dict(task="read",topic="sales",fields=[])])))
            sibling=dict(type="function_call",name="store_today_operations",call_id="r",arguments="{}")
            return httpx.Response(200,json=dict(status="completed",output=[question,sibling] if mixed else [question]))
        for mixed in (True,False):
            with patch.dict(os.environ,JEV_MODE="active",OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), patch.object(
                    jev,"classify",return_value=jev.Hint("unclear",frozenset(),None,direct=True)), patch.object(
                    httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))), patch.object(
                    agent.harness,"dispatch",side_effect=AssertionError):
                result=agent.respond("그 금액 좀 확인해줘",[],"merchant",uuid4(),uuid4(),trusted_history=[])
            self.assertFalse(result.get("tools_used"))
            self.assertFalse(result.get("read_views"))
            self.assertFalse(result.get("report_request"))
            if mixed:
                self.assertFalse(result["_slots"].get("choice_question"))
            else:
                self.assertIn("맞나요?",result["answer"])
                self.assertTrue(result["_slots"]["choice_question"])

    def test_confirm_only_single_complete_read(self):
        from eatlog_api.domains.ai import merchant_choices as mc
        row=dict(task="read",topic="sales",fields=[])
        self.assertTrue(mc.confirmation({"매출 조회":row}))
        self.assertFalse(mc.confirmation({"매출 조회":row,"예약 조회":dict(row,topic="booking")}))
        self.assertFalse(mc.confirmation({"매출 조회":dict(row,fields=["기간"])}))
        self.assertFalse(mc.confirmation({"변경 준비":dict(row,task="write")}))

    def test_old_report_choices_filtered_on_display_and_submit(self):
        from eatlog_api.domains.ai import merchant_choices as mc
        label="매출 분석 보고서 작성"
        card=dict(kind="merchant_choices",choices=[dict(label=label,fields=[]),dict(label="매출 조회",fields=[])])
        history=[dict(role="user",content="요즘 매출이 어때?"),
                 dict(role="assistant",content=mc.QUESTION,read_views=[card])]
        mc.filter_history(history)
        self.assertEqual(history[1]["read_views"][0]["choices"],card["choices"][1:])
        self.assertEqual(len(card["choices"]),2)
        slots={"merchant_choices":{label:dict(task="analysis_report",topic="sales",fields=[])}}
        self.assertIsNone(mc.selection(slots,"업무 선택 · "+label,original=history[0]["content"]))
        explicit="분석 보고서 작성"
        slots["merchant_choices"][explicit]=slots["merchant_choices"][label]
        self.assertIsNotNone(mc.selection(slots,"업무 선택 · "+explicit,original="매출 보고서 만들어줘"))
        self.assertNotIn("보고서",mc.READ_GUIDE)

    def test_mixed_aggregate_calls_in_one_model_round(self):
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        from eatlog_api.domains.ai import jev
        q="오늘 예약 현황을 알려주고 어제까지 최근 30일 매출과 그 이전 30일 매출을 비교해줘."
        today=datetime.now(ZoneInfo("Asia/Seoul")).date()
        names=["store_today_operations","store_recorded_payments"]
        requests=[]
        def handler(req):
            body=json.loads(req.content)
            i=len(requests)
            requests.append(body)
            if i == 0:
                self.assertTrue(body["parallel_tool_calls"])
                calls = [dict(type="function_call", name=n, arguments="{}", call_id=str(j))
                         for j,n in enumerate(reversed(names))]
                return httpx.Response(200,json=dict(status="completed",output=calls))
            self.assertEqual(i,1)
            self.assertEqual(body["tools"],[])
            self.assertEqual(body["tool_choice"],"none")
            answer=json.dumps(dict(answer="두 기간을 확인했습니다.",display_tools=names))
            out=dict(type="message",content=[dict(type="output_text",text=answer)])
            return httpx.Response(200,json=dict(status="completed",output=[out]))
        def dispatch(name,args,*a,**kw):
            if name==names[0]:
                self.assertFalse(args)
                return dict(status="ok",date=str(today),timezone="Asia/Seoul",reservation_count=1,
                            not_admitted_reservations=0,waiting_teams=0,called_teams=0,guest_count=0,visit_count=0)
            self.assertEqual(args,dict(start_date=str(today-timedelta(days=30)),end_date=str(today-timedelta(days=1))))
            return dict(status="ok",period=dict(**args,timezone="Asia/Seoul"),current=[],previous=[],
                        previous_start=str(today-timedelta(days=60)),previous_end=str(today-timedelta(days=31)))
        client=httpx.Client
        with patch.dict(os.environ,JEV_MODE="active",OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), \
             patch.object(jev,"classify",return_value=jev.Hint("read",frozenset({"sales","booking"}),None,guided=True)), \
             patch.object(agent.auth,"connection") as db,patch.object(agent.harness,"dispatch",side_effect=dispatch) as reads, \
             patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
            result=agent.respond(q,[],"merchant",uuid4(),uuid4(),trusted_history=[])
        self.assertEqual(reads.call_count,2)
        self.assertEqual(result["answer"],"두 기간을 확인했습니다.")

    def test_mixed_request_does_not_repeat_successful_payment_window(self):
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        from eatlog_api.domains.ai import jev
        q="오늘 예약 현황을 알려주고 어제까지 최근 30일 매출과 그 이전 30일 매출을 비교해줘."
        today=datetime.now(ZoneInfo("Asia/Seoul")).date()
        names=["store_today_operations","store_recorded_payments"]
        requests=[]
        def handler(req):
            body=json.loads(req.content)
            i=len(requests)
            requests.append(body)
            if i<2:
                self.assertIn(names[i],[t["name"] for t in body["tools"]])
                args={} if not i else {"period_days":30}
                out=dict(type="function_call",name=names[i],arguments=json.dumps(args),call_id=str(i))
            else:
                self.assertNotIn(names[1],[t["name"] for t in body["tools"]])
                answer="두 기간을 확인했습니다."
                if body.get("text"):
                    answer=json.dumps(dict(answer=answer,display_tools=names))
                out=dict(type="message",content=[dict(type="output_text",text=answer)])
            return httpx.Response(200,json=dict(status="completed",output=[out]))
        def dispatch(name,args,*a,**kw):
            if name==names[0]:
                self.assertFalse(args)
                return dict(status="ok",date=str(today),timezone="Asia/Seoul",reservation_count=1,
                            not_admitted_reservations=0,waiting_teams=0,called_teams=0,guest_count=0,visit_count=0)
            self.assertEqual(args,dict(start_date=str(today-timedelta(days=30)),end_date=str(today-timedelta(days=1))))
            return dict(status="ok",period=dict(**args,timezone="Asia/Seoul"),current=[],previous=[],
                        previous_start=str(today-timedelta(days=60)),previous_end=str(today-timedelta(days=31)))
        client=httpx.Client
        with patch.dict(os.environ,JEV_MODE="active",OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="gpt-6-luna"), \
             patch.object(jev,"classify",return_value=jev.Hint("read",frozenset({"sales","booking"}),None)), \
             patch.object(agent.auth,"connection") as db,patch.object(agent.harness,"dispatch",side_effect=dispatch) as reads, \
             patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
            result=agent.respond(q,[],"merchant",uuid4(),uuid4(),trusted_history=[])
        self.assertEqual(reads.call_count,2)
        self.assertEqual(result["answer"],"두 기간을 확인했습니다.")

    def test_compound_window_scoped_to_payments(self):
        from datetime import date
        from eatlog_api.domains.ai import merchant_choices as mc
        q="오늘 예약 현황을 알려주고 어제까지 최근 30일 매출과 그 이전 30일 매출을 비교해줘."
        self.assertEqual(mc.payment_window(q,date(2026,12,22)),dict(start_date="2026-11-22",end_date="2026-12-21"))
        self.assertFalse(mc.payment_window(q.replace("이전 30일","이전 7일"),date(2026,12,22)))
        self.assertTrue(mc.only_today_and_payments(q))
        reverse="어제까지 최근 30일 매출과 직전 30일을 비교하고 오늘 예약 현황도 알려줘"
        self.assertTrue(mc.only_today_and_payments(reverse))
        self.assertEqual(mc.payment_window(reverse,date(2026,12,22)),mc.payment_window(q,date(2026,12,22)))
        self.assertFalse(mc.only_today_and_payments(q.replace("예약 현황","예약자 명단")))
        self.assertFalse(mc.only_today_and_payments(q+" 그리고 리뷰도 분석해줘"))

    def test_choice_binds_once_and_preserves_original(self):
        from eatlog_api.domains.ai import merchant_choices as mc, jev
        raw = json.dumps({"choices":[dict(task="read",topic="sales",fields=["period","period"])]})
        choices = mc.options([{"type":"message","content":[{"type":"output_text","text":raw}]}],"매출 비교")
        slots = {"merchant_choices":choices}
        message = "업무 선택 · 기간별 매출 비교\n조회 기간 · 최근 30일과 이전 30일"
        self.assertIsNone(mc.selection({},message))
        self.assertIsNone(mc.selection(slots,"업무 선택 · 예약 조회"))
        self.assertIsNone(mc.selection(slots,"업무 선택 · 기간별 매출 비교"))
        self.assertEqual(mc.selection(slots,message)["topic"],"sales")
        history = [dict(role="user",content="매출 비교"),dict(role="assistant",content=mc.QUESTION,_slots=slots)]
        with patch.dict(os.environ,JEV_MODE="active",OPENCODE_API_KEY="dummy"), patch.object(
                jev,"classify",side_effect=AssertionError):
            with patch.object(agent.auth,"connection") as db:
                db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
                first, = self.capture(message, history=history)
        names = {t["name"] for t in first["tools"]}
        self.assertIn("store_recorded_payments",names)
        self.assertNotIn(routing.MONTH_TOOL["name"],names)
        self.assertIn(first.get("tool_choice"),(None,"auto"))
        self.assertIn("매출 비교",str(first["input"]))

    def test_bound_read_does_not_ask_for_store_again(self):
        from eatlog_api.domains.ai import merchant_choices as mc, jev
        slots = {"merchant_choices":{"매출 조회":dict(task="read",topic="sales",fields=[])}}
        history = [dict(role="user",content="매출"),dict(role="assistant",content=mc.QUESTION,_slots=slots)]
        with patch.dict(os.environ,JEV_MODE="active"), patch.object(jev,"classify",side_effect=AssertionError):
            self.capture("업무 선택 · 매출 조회",history=history,answer="어느 매장인가요?",
                         expected="선택한 업무와 입력한 조건으로 조회 범위를 확정하지 못해 조회를 중단했습니다. "
                                  "조회 대상과 기간을 한 문장으로 지정하면 새로 조회할 수 있습니다.")

        answer = "입력한 기간은 이번 달입니다. 이전 기간도 확인할까요?"
        with patch.dict(os.environ,JEV_MODE="active"), patch.object(jev,"classify",side_effect=AssertionError):
            self.capture("업무 선택 · 매출 조회",history=history,answer=answer,expected=answer)

    def test_rolling_comparison_not_calendar(self):
        from datetime import date
        from eatlog_api.domains.ai import merchant_choices as mc, jev
        text = "최근 30일 매출과 이전 30일 매출을 비교해줘"
        today = date(2026,12,21)
        dates = mc.rolling(text,today)
        self.assertEqual(dates,dict(start_date="2026-11-21",end_date="2026-12-20"))
        facts = mc.local_facts(dict(period=dict(**dates,timezone="Asia/Seoul"),previous_start="UTC"))
        self.assertNotIn("previous_start",facts)
        self.assertEqual(facts["previous_period"]["start_date"],"2026-10-22")
        self.assertEqual(facts["previous_period"]["end_date"],"2026-11-20")
        self.assertEqual(mc.rolling(text+" 오늘 포함",today)["start_date"],"2026-11-22")
        for q in ("이번 달과 지난달 매출 비교",text+" 원인 분석",text.replace("이전 30","이전 10")):
            self.assertFalse(mc.rolling(q,today))
        with patch.dict(os.environ,JEV_MODE="active"), patch.object(
                jev,"classify",return_value=jev.Hint("read",frozenset({"sales"}),None)):
            with patch.object(agent.auth,"connection") as db, patch.object(agent.harness.tools,"execute") as execute:
                db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
                execute.return_value = dict(status="ok", period=dict(**dates,timezone="Asia/Seoul"),current=[],previous=[])
                first, final = self.capture(text,read=("store_recorded_payments",dict(start_date="2026-12-01",end_date="2026-12-21")))
                self.assertEqual(final["tools"],[])
                self.assertIn("previous_period",str(final["input"]))
                self.assertEqual(execute.call_count,1)
                from zoneinfo import ZoneInfo
                from datetime import datetime
                actual = mc.rolling(text, datetime.now(ZoneInfo("Asia/Seoul")).date())
                sent = execute.call_args.args[1].model_dump(mode="json", include={"start_date","end_date"})
                self.assertEqual(sent, actual)
        names = {t["name"] for t in first["tools"]}
        self.assertIn("store_recorded_payments",names)
        self.assertNotIn(routing.MONTH_TOOL["name"],names)
        self.assertIn(first.get("tool_choice"),(None,"auto"))
        self.assertIn(routing.EXPAND,names)
        self.assertNotIn("save_conversation_report",names)
        self.assertNotIn("plan_analysis_report",names)
        self.assertNotIn("store_phone_booking_form",names)
        self.assertNotIn("save_conversation_report",final["instructions"])

    def test_merchant_never_uses_customer_intent_to_gate_a_mixed_request(self):
        from eatlog_api.domains.ai import workflow
        from test_ai_jev import result
        question = "할인이 어떨까? 발급하지 말고 효과를 분석하고 쿠폰 초안도 만들어줘"
        terms = "쿠폰 초안"
        for mode in ("active", "off"):
            requests = []
            def respond(request):
                body = json.loads(request.content)
                requests.append(body)
                if mode == "off" and len(requests) == 1:
                    self.assertEqual(body["tools"], [])
                    turn = dict(areas=["decision","benefit"], request_quote=terms, answer="")
                    output = dict(type="message",content=[dict(type="output_text",text=json.dumps(turn))])
                elif len(requests) == 1 + int(mode == "off"):
                    self.assertIn(workflow.FORM, {tool["name"] for tool in body["tools"]})
                    self.assertEqual(body.get("tool_choice", "auto"), "auto")
                    args = dict(operation="new", coupon=True, analyze=True, terms_quote=terms)
                    output = dict(type="function_call", name=workflow.FORM, call_id="form", arguments=json.dumps(args))
                else:
                    self.assertFalse({workflow.FORM, agent.write_preview.TOOL_NAME} &
                                     {tool["name"] for tool in body["tools"]})
                    output = dict(type="message", content=[dict(type="output_text", text="할인 효과 분석")])
                return httpx.Response(200, json=dict(status="completed", output=[output]))

            client = httpx.Client
            with self.subTest(mode=mode), patch.dict(os.environ, JEV_MODE=mode, OPENCODE_API_KEY="offline",
                    OPENAI_API_KEY="offline", EATLOG_OPENAI_MODEL="gpt-6-luna"), patch.object(
                    httpx.AsyncClient, "post", return_value=httpx.Response(200,json=result("analysis","benefit"))), patch.object(
                    workflow, "intent", side_effect=AssertionError("merchant intent prefilter")), patch.object(
                    agent.write_preview, "current_scope", return_value=True), patch.object(
                    workflow, "context", return_value=dict(name="가상",timezone="Asia/Seoul")), patch.object(
                    agent.auth, "connection") as db, patch.object(agent.write_preview, "prepare_preview") as preview, patch.object(
                    httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(respond))):
                db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {"timezone":"Asia/Seoul"}
                answer = agent.respond(question, [], "merchant", uuid4(), uuid4(), trusted_history=[])
                self.assertEqual(len(requests), 2 + int(mode == "off"))
                self.assertIn("할인 효과 분석", answer["answer"])
                self.assertEqual(answer["read_views"][0]["kind"], "campaign_input")
                self.assertFalse(answer["confirmations"])
                preview.assert_not_called()

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="A")  # legacy task/primary reverse ballot
    def test_explicit_abstention_requires_user_context_before_reverse(self):
        from test_ai_jev import result
        question = "매출과 입금액 중 어떤 금액을 말씀하시나요?"
        with patch.dict(os.environ, JEV_MODE="active", OPENCODE_API_KEY="dummy"), patch.object(
                httpx.AsyncClient, "post", side_effect=[httpx.Response(200, json=result("unclear")),
                    httpx.Response(200, json=result("read", "sales"))]) as post, patch.object(
                routing, "route", side_effect=AssertionError):
            text = "이번 달에 얼마가 들어왔어?"
            first, = self.capture(text, answer=question)
            self.assertFalse(first["tools"])
            post.assert_awaited_once()
            request, = self.capture("매출이야", history=[{"role":"user","content":text},
                {"role":"assistant","content":question,"_slots":{"jev_clarify":True}}])
            self.assertIn("store_recorded_payments", {t["name"] for t in request["tools"]})
            start, reverse = [call.kwargs["json"] for call in post.await_args_list]
            self.assertEqual(json.loads(reverse["state"]),dict(original_request=text, question=question,
                                                               current_request="매출이야"))
            self.assertNotEqual(start["questions"], reverse["questions"])
            self.assertEqual(start["model"], reverse["model"])

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="A")  # legacy task/primary reverse ballot
    def test_unclear_turn_asks_then_routes_followup_without_keyword_decisions(self):
        from test_ai_jev import result
        question = "어느 기간의 매출을 확인할까요?"
        with patch.dict(os.environ, JEV_MODE="active", OPENCODE_API_KEY="dummy"), patch.object(
                httpx.AsyncClient, "post", side_effect=[httpx.Response(200, json=result("unclear")),
                    httpx.Response(200, json=result("read", "sales"))]) as post, patch.object(
                routing, "route", side_effect=AssertionError), patch.object(
                routing, "reporting_dates", side_effect=AssertionError), patch.object(
                routing, "sales_window", side_effect=AssertionError):
            first, = self.capture("그거 매출", answer=question)
            self.assertEqual(first["tools"], [])
            second, = self.capture("이번 달", history=[{"role":"user","content":"그거 매출"},
                                                     {"role":"assistant","content":question,"_slots":{"jev_clarify": True}}])
            self.assertEqual(json.loads(post.call_args.kwargs["json"]["state"])["original_request"],"그거 매출")
            self.assertIn("store_recorded_payments", {t["name"] for t in second["tools"]})
            self.assertEqual(post.await_count, 2)

    def test_off_openai_selects_scoped_groups_without_keyword_routing(self):
        from eatlog_api.domains.ai import jev
        with patch.dict(os.environ, JEV_MODE="off"), patch.object(
                routing, "route", side_effect=AssertionError), patch.object(
                jev, "classify", side_effect=AssertionError):
            greeting, = self.capture("야", answer="네, 말씀하세요.")
            selected = agent.harness.ScreenContext(page="dashboard", selected_booking_ref=uuid4(), selected_booking_kind="reservation")
            followup, = self.capture("안녕", context=selected, answer="안녕하세요.")
            self.assertIn(followup.get("tool_choice"), (None, "auto"))
            self.assertIn(routing.EXPAND, {t["name"] for t in followup["tools"]})
            self.assertNotIn("store_customers", {t["name"] for t in followup["tools"]})
            self.assertEqual(greeting["tools"], [])
            for question, area, tool in [
                ("오늘 예약", "booking", "store_reservations"),
                ("줄 선 손님들 보여줘", "queue", "store_active_waitlist"),
                ("가게 수입은?", "sales", "store_recorded_payments"),
                ("값을 조정하는 게 좋을까?", "decision", routing.business_decision.TOOL),
            ]:
                with self.subTest(area=area):
                    plan, scoped = self.capture(question, expand={"areas": [area]})
                    self.assertEqual(plan["tools"], [])
                    # Responses defaults to auto with tools and no explicit choice.
                    self.assertEqual(scoped.get("tool_choice", "auto"), "auto")
                    names = {item["name"] for item in scoped["tools"]}
                    self.assertIn(tool, names)
                    self.assertNotIn("store_customers", names)

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="A")  # legacy task/primary reverse ballot
    def test_jev_exclusive_routing_and_fallback(self):
        from test_ai_jev import result
        for mode, answer, expected in [
            ("active", result("read", "sales"), 0),
            ("active", result("unclear"), 0),
            ("shadow", result("read", "sales"), 1),
            ("off", result(), 0),
        ]:
            with self.subTest(mode=mode, expected=expected), patch.dict(
                    os.environ, JEV_MODE=mode, OPENCODE_API_KEY="dummy"), patch.object(
                    httpx.AsyncClient, "post", return_value=httpx.Response(200,json=answer)) as post, patch.object(
                    routing, "route", wraps=routing.route) as fallback:
                uncertain = mode == "active" and answer["answers"]["task"]["choice"] == "unclear"
                requests = self.capture("오늘 매출 얼마야", expand={"areas":["sales"]} if mode == "off" else False, answer="어느 기간인가요?" if uncertain else "확인했습니다.")
                if mode == "off":
                    plan, first = requests
                    self.assertEqual(plan["tools"], [])
                    self.assertEqual(plan["text"]["format"]["name"], "merchant_turn")
                    self.assertIn("store_recorded_payments", {t["name"] for t in first["tools"]})
                elif uncertain:
                    first, = requests
                    self.assertEqual(first["tools"], [])
                    self.assertEqual(first["text"]["format"]["name"], "merchant_choices")
                else:
                    first, = requests
                    self.assertIn("store_recorded_payments", {t["name"] for t in first["tools"]})
                self.assertEqual(fallback.call_count, expected)
                self.assertEqual(post.await_count, int(mode != "off"))
                if not expected and not uncertain:
                    self.assertIn("exact local date range", first["instructions"])

    def test_jev_critique_is_only_an_offer(self):
        from test_ai_jev import result
        from test_ai_research_specialist import CONFIG
        from eatlog_api.domains.ai import specialist
        classification = result("analysis", "menu", "sales", "critique")
        plan = {"goal":"수익", "proposal":"구성 조정", "market_basis":"internal",
                "alternatives":[{"action":"구성 확인","scope":"review","benefit_hypothesis":"수요 파악",
                                 "cost_or_risk":"시간","measure":"주문 수","stop_condition":"수요 감소"}]}
        with patch.dict(os.environ, **CONFIG, JEV_MODE="active", OPENCODE_API_KEY="dummy"), patch.object(
                httpx.AsyncClient, "post", return_value=httpx.Response(200,json=classification)) as post, patch.object(
                specialist.Specialist, "review") as review:
            requests = self.capture("메뉴 구성을 바꿀까?", read=(routing.business_decision.TOOL,plan))
            self.assertIn("Optional second opinion suggested: economics", requests[0]["instructions"])
            self.assertNotIn("Optional second opinion suggested", requests[-1]["instructions"])
            post.assert_awaited_once()
            review.assert_not_called()

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="A")  # legacy task/primary reverse ballot
    def test_jev_reverse_tool_free_response_can_recover_benefit_group(self):
        from test_ai_jev import result
        first = result("chat", "benefit", "benefit")
        reverse = result("chat", "none", "benefit")
        for data, scores in [(first,(.58,.45,.64)), (reverse,(.93,.53,.28))]:
            for row, score in zip(data["answers"].values(), scores):
                row["confidence"] = score
        with patch.dict(os.environ, JEV_MODE="active", OPENCODE_API_KEY="dummy"), patch.object(
                httpx.AsyncClient, "post", side_effect=[httpx.Response(200,json=v) for v in (first,reverse)]) as post:
            start, expanded = self.capture("다시 오는 손님한테 뭘 주면 좋을까?", expand={"areas":["benefit"]})
        self.assertEqual(post.await_count, 2)
        self.assertEqual(start["tools"], [])
        self.assertEqual(start["text"]["format"]["name"], "merchant_turn")
        names = {t["name"] for t in expanded["tools"]}
        self.assertTrue({"store_coupon_totals", "store_coupon_history"} <= names)
        self.assertTrue(names.isdisjoint({routing.FORM, agent.write_preview.TOOL_NAME}))
        self.assertIn(expanded.get("tool_choice"), (None, "auto"))

    def test_pos_period_is_only_context_for_model(self):
        period = {"start_date":"2026-04-11", "end_date":"2026-04-12"}
        history = [{"role":"user","content":"주문 조회"},
                   {"role":"assistant","content":"주문입니다.",
                    "read_views":[{"kind":"store_pos_report", "period":period}]}]
        first = self.capture("미결제 주문 보여줘", history=history)[0]
        self.assertIn("2026-04-11",first["input"][-1]["content"])
        self.assertIn("2026-04-12",first["input"][-1]["content"])

    def test_jev_initial_offer_not_forced_or_repeated(self):
        from test_ai_jev import result
        with patch.dict(os.environ, JEV_MODE="active", OPENCODE_API_KEY="dummy"):
            for question, data, tool in [
                ("잇로그야",result("chat","none"),None),
                ("대기 고객 목록",result(),"store_active_waitlist"),
                ("오늘 매출",result("read","sales"),"store_recorded_payments"),
                ("가격 바꿀까?",result("analysis","menu","none","critique"),routing.business_decision.TOOL),
            ]:
                with patch.object(httpx.AsyncClient,"post",return_value=httpx.Response(200,json=data)) as post:
                    first, = self.capture(question)
                    post.assert_awaited_once()
                    names = {t["name"] for t in first["tools"]}
                    if tool:
                        self.assertIn(tool,names)
                        self.assertIn(routing.EXPAND,names)
                        self.assertIn(first.get("tool_choice"), (None,"auto"))
                    else:
                        self.assertFalse(names)
                    if tool=="store_active_waitlist":
                        self.assertNotIn("store_customers",names)

    def test_assistant_address_reaches_model_without_alias_or_tools(self):
        for text in ("잇로그야", "잇로그야 안녕", "잇로그야!"):
            first, = self.capture(text)
            self.assertEqual(first["tools"], [])
            self.assertIn("잇로그", first["instructions"])
            self.assertIn(text, str(first["input"]))
            self.assertNotIn("인물_", str(first["input"]))

    def test_unknown_opener_has_no_default_read_and_can_expand(self):
        for q in ("야", "저기요", "잠시만요"):
            first, = self.capture(q)
            self.assertEqual(first["tools"], [])
            self.assertEqual(first["tool_choice"], "none")
        for prev in ("오늘 매출 얼마야?", "순대국 가격 올릴까?"):
            history = [{"role":"user","content":prev},{"role":"assistant","content":"확인했습니다."}]
            followup, = self.capture("야",history=history)
            self.assertEqual(followup["tools"], [])
        first, second = self.capture("이쪽 좀 봐줘", expand={"areas":["booking","sales"]})
        self.assertEqual(first["tools"], [])
        self.assertTrue({"store_reservations","store_recorded_payments"} <= {t["name"] for t in second["tools"]})
        plan, direct = self.capture("오늘 매장 현황 알려줘", expand={"areas":["operations"]})
        self.assertFalse(plan["tools"])
        self.assertIn("store_today_operations", {t["name"] for t in direct["tools"]})

    def test_follow_up_receives_verified_totals_not_just_prior_prose(self):
        first = {"role":"assistant", "content":"기간 실적입니다.", "created_at":"2026-12-18T14:55:28+09:00",
                 "tools_used":["store_sales_summary"], "read_views":[{"kind":"store_visit_summary",
                 "start":"2026-12-11T05:55:28+00:00","end":"2026-12-18T05:55:28+00:00","visit_count":8,
                 "paid_totals_by_currency":[{"currency":"KRW","paid_amount":"880000","net_amount":"880000","refund_amount":"0"}]}]}
        req, = self.capture("뭐라고?", history=[first])
        self.assertEqual(req["tools"], [])
        self.assertEqual(req["input"][-1]["content"],"뭐라고?")
        prior = json.loads(req["input"][0]["content"].split("[조회 근거] ")[1])
        self.assertEqual(prior["reads"],["store_sales_summary"])
        self.assertEqual(prior["recorded_at"],first["created_at"])
        self.assertIn(["순결제액","880000","KRW"],prior["metrics"][0]["values"])
        self.assertIn(["환불액","0","KRW"],prior["metrics"][0]["values"])
        self.assertNotIn("empty",prior)
        self.assertEqual(first["content"],"기간 실적입니다.")
        today = {**first,"read_views":[{**first["read_views"][0],"visit_count":0,
                    "start":"2026-12-17T15:00:00+00:00","paid_totals_by_currency":[]}]}
        history = [first,{"role":"user","content":"오늘 매출 분석"},today]
        req, = self.capture("없는게 맞아?", history=history)
        wire = json.dumps(req["input"],ensure_ascii=False)
        self.assertIn("no_records",wire)
        self.assertNotIn("880000",wire)
        self.assertIn("no_records",req["instructions"])
        self.assertEqual(req["tools"],[])
        history.extend([{"role":"user","content":"없는게 맞아?"},{"role":"assistant","content":"기록이 없습니다."}])
        req, = self.capture("확인해봐",history=history)
        self.assertIn("no_records",json.dumps(req["input"]))
        self.assertEqual(req["input"][-1]["content"],"확인해봐")

    def test_prior_snapshot_respects_private_and_empty_boundaries(self):
        current = {"role":"assistant","created_at":"2026-12-18T14:56:00+09:00","content":"조회 결과",
                   "read_views":[{"kind":"store_recorded_payments","period":{"start_date":"2026-12-18","end_date":"2026-12-18"},
                    "previous_start":"2026-12-17","previous_end":"2026-12-18","current":[], "previous":[]}]}
        self.assertEqual(agent.harness.recent_evidence([current])[1]["empty"][0]["payments"],"no_records")
        self.assertEqual(agent.harness.prior_evidence([current],"observations")["entries"][0]["payments"],"no_records")
        for extra in ({"has_approval":True},{"tools_used":["store_customer"]},
                      {"read_views":[{"kind":"store_today_reservation_people"}]}):
            self.assertIsNone(agent.harness.recent_evidence([current,{**current,**extra}]))
        self.assertEqual(agent.model_read_facts("store_recorded_payments",{"status":"ok","current":[]})["payments"],"no_records")
        self.assertIsNone(agent.model_read_facts("store_recorded_payments",{"status":"ok","current":[{"paid_amount":0}]}))

    def test_decision_followup_retains_checked_basis_and_not_raw_review(self):
        view = {"kind":"decision_options","menu":"가상 메뉴","registered_price":15000,
                "catalog_reference":{"mean":10000,"own_to_mean":1.5,"stores":4,"test_stores":4,"match":"similar_name"},
                "reference_stress":{"baseline_units":12,"minimum_units":18},
                "selected_index":1,"options":[{"action":"구성 개선","cost_or_risk":"추가 비용",
                                              "measure":"판매 수량","stop_condition":"수량 감소"}]}
        prior = {"role":"assistant","content":"구성을 재검토하세요.","created_at":"2026-12-18T14:55:28+09:00",
                 "read_views":[view],"_slots":{"analysis_trace":{"economic_focus":["기회비용"],
                 "final_assessment":{"current_value":"overpriced","direction":"defer","driver":"never_send_this"},
                 "model_reported_review_use":"changes_conditions","specialist":{"raw":"never_send_this"}}}}
        req, = self.capture("이유를 다시 설명해 줘",history=[prior])
        content = req["input"][0]["content"]
        data = json.loads(content.split("[조회 근거] ")[1])
        self.assertIn("가상 표본",data["catalog_notes"][0])
        self.assertIn("1.5배",data["catalog_notes"][0])
        self.assertIn("scenario", {group["classification"] for group in data["metrics"]})
        self.assertEqual(data["selected_action"],"구성 개선")
        self.assertEqual(data["prior_price_advice"],{"current_value":"overpriced","direction":"defer"})
        self.assertIn("보류와 전제 조건",req["instructions"])
        self.assertEqual(data["trial_conditions"]["stop_condition"],"수량 감소")
        self.assertEqual(data["economic_focus"],["기회비용"])
        self.assertEqual(data["model_reported_review_use"],"changes_conditions")
        self.assertNotIn("never_send_this",content)

    def test_dashboard_and_prior_reads_are_not_instructions(self):
        prior = [{"role":"user","content":"매장 현황"},
                 {"role":"assistant","content":"운영 현황입니다.","read_views":[{"kind":"store_today_operations"}]}]
        for question in ("di", "야", "어이!", "잠깐만요"):
            with patch.object(agent.harness,"dispatch") as dispatch:
                first, = self.capture(question, history=prior, context=agent.harness.ScreenContext(page="dashboard"))
                self.assertEqual(first["input"][-1]["content"],question)
                self.assertEqual(first["tools"],[])
                self.assertEqual(first["tool_choice"],"none")
                self.assertEqual(first["text"]["format"]["name"],"merchant_turn")
                dispatch.assert_not_called()
        for quote in ("매장 현황", "", " "):
            with self.assertRaises(ValueError):
                routing.unpack_turn(json.dumps({"answer":"","request_quote":quote,"areas":["operations"]}),"야")

    def test_unscoped_plan_cannot_unlock_full_registry_or_execute(self):
        for areas in (["other"], ["operations","other"], ["store_today_operations"], []):
            with self.assertRaises(ValueError):
                routing.unpack_turn(json.dumps({"answer":"","request_quote":"다시","areas":areas}),"다시")
        with patch.object(agent.harness, "dispatch") as dispatch:
            first, second = self.capture("그때는?", expand={"areas":["booking"]},
                                         history=[{"role":"user","content":"예약 현황"}])
            self.assertEqual(first["tools"], [])
            names = {tool["name"] for tool in second["tools"]}
            self.assertIn("store_reservations", names)
            self.assertTrue(names.isdisjoint({"store_staff_summary", "prepare_write_preview", routing.EXPAND}))
            dispatch.assert_not_called()

    @shadow_shortlist
    def test_model_can_replace_mistaken_shortlist_without_granting_access(self):
        q = "예약 현황 보여줘"
        first, second = self.capture(q,expand={"mode":"replace","areas":["sales"]})
        self.assertIn("store_reservations",{t["name"] for t in first["tools"]})
        tools = {t["name"] for t in second["tools"]}
        self.assertIn("store_recorded_payments",tools)
        self.assertFalse(tools & {"store_reservations","prepare_write_preview",routing.EXPAND})
        self.assertIn(second.get("tool_choice"),(None,"auto"))
        _, added = self.capture(q,expand={"mode":"add","areas":["sales"]})
        self.assertTrue({"store_recorded_payments","store_reservations"} <= {t["name"] for t in added["tools"]})
        self.assertIsNone(routing.expansion('{"mode":"force","areas":["sales"]}'))
        self.assertIsNone(routing.expansion('{"mode":"replace","areas":["sales"],"store_id":1}'))

    def test_one_pass_greeting_and_no_auto_rewrite(self):
        for mode in ("auto", "creative", "strategy", "analysis"):
            request, = self.capture("안녕하세요!", mode=mode)
            self.assertEqual(request["tools"], [])
            self.assertLess(len(request["instructions"]), 900)
        self.assertEqual(len(self.capture("고마워요")), 1)
        first, = self.capture("운영 방법 알려줘", mode="creative")
        self.assertEqual(first["tools"], [])
        self.assertEqual(first["temperature"], 0.9)

    def test_natural_prompts_all_modes(self):
        for mode in ("auto","analysis","strategy","creative"):
            for q in ("고마워요", "안녕 반가워"):
                request, = self.capture(q, mode=mode)
                self.assertFalse(request["tools"])
            for q in ("메뉴 가격이 적당한지 알려줘", "지난달 매출이 왜 떨어졌는지 알려줘",
                      "매출을 25% 늘리려면 어떻게 해야 해?", "장비 렌탈이 경제적일까?"):
                plan, request = self.capture(q, mode=mode, expand={"areas":["decision"]})
                self.assertFalse(plan["tools"])
                names = {t["name"] for t in request["tools"]}
                self.assertTrue({"evaluate_business_decision", "store_recorded_payments",
                                 "external_public_search", "store_menu_settings"} <= names, q)
                self.assertEqual(request["temperature"], 0.2)
            for q in ("비가 올 때 쓸 환영 문구를 써줘", "직원 간 의사소통 개선 방법 알려줘"):
                request, = self.capture(q, mode=mode)
                self.assertEqual(request["tools"], [])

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

    @shadow_shortlist
    def test_advice_uses_aggregates_without_order_or_visitor_details(self):
        first, second = self.capture("메뉴 가격이 합리적인지 분석해줘", {"areas":["visits","pos"]})
        names = {t["name"] for t in first["tools"]}
        self.assertTrue({"store_visit_comparison","store_pos_report","store_recorded_payments"} <= names)
        detail = {"store_visit_orders","store_order_detail"}
        self.assertFalse(names & detail)
        self.assertTrue(detail <= {t["name"] for t in second["tools"]})

    @shadow_shortlist
    def test_expansion_for_partial_coverage_keeps_private_detail_out(self):
        first, second = self.capture("예약 현황 보여줘", {"areas":["decision"]})
        self.assertIn(routing.EXPAND, {t["name"] for t in first["tools"]})
        names = {t["name"] for t in second["tools"]}
        self.assertTrue({"store_reservations","store_recorded_payments",routing.business_decision.TOOL} <= names)
        self.assertTrue({"store_daily_report","store_sales_summary","store_visit_comparison"} <= names)
        self.assertIn("Do not allocate refunds to menu items",second["instructions"])
        self.assertFalse(names & {"store_current_visitor_people","store_visit_orders","store_order_detail",
                                  "prepare_write_preview",routing.EXPAND})

    def test_compound_request_can_plan_without_assuming_advice(self):
        plan = routing.route("매출과 후기 현황 알려줘", [], "auto")
        self.assertTrue({"store_recorded_payments","store_reviews",routing.business_decision.TOOL} <= plan.names)
        self.assertNotIn("store_current_visitor_people",plan.names)
        self.assertFalse(plan.sales_window)
        self.assertNotIsInstance(self.capture("주중 손님 유치에 전체 할인은 어떨까?")[0].get("tool_choice"), dict)
        wire = self.capture("주중 할인과 직원 채용 중 어떤 선택이 유리할까?",expand={"areas":["decision"]})[1]
        self.assertIn(routing.business_decision.TOOL,{tool["name"] for tool in wire["tools"]})
        self.assertNotIsInstance(wire.get("tool_choice"),dict)

    def test_planned_search_cannot_displace_internal_read(self):
        from types import SimpleNamespace
        from eatlog_api.domains.ai import external_search
        read = "store_today_operations"
        search = external_search.TOOL
        decision = SimpleNamespace(reads=lambda available: [read] if read in available else [], revisions=0)
        payload = dict(tools=[{"name":n} for n in (read,search,"prepare_write_preview")])
        budget = routing.harness.Budget()
        agent._plan_evidence(payload,decision,False,True,0,4,budget)
        self.assertEqual(payload["tool_choice"],"auto")
        self.assertEqual([t["name"] for t in payload["tools"]],[read,search])
        self.assertEqual(decision.revisions, 0)
        agent._plan_evidence(payload,decision,True,True,1,4,budget)
        self.assertEqual(payload["tool_choice"],"auto")
        self.assertEqual(payload["tools"],[{"name":read}])
        decision.revisions = 2
        payload = dict(tools=[{"name":read},{"name":search}])
        agent._plan_evidence(payload,decision,False,True,2,4,budget)
        self.assertEqual(payload["tools"],[{"name":search}])
        self.assertEqual(payload["tool_choice"], "auto")

    def test_remaining_evidence_choice_is_limited_to_outstanding_reads(self):
        from types import SimpleNamespace
        pending = ["store_today_operations","store_current_seats"]
        decision = SimpleNamespace(reads=lambda available:[n for n in pending if n in available],
                                   needs_market=lambda:False, revisions=0)
        payload = dict(tools=[{"name":n} for n in [*pending,"store_customer","prepare_write_preview"]])
        budget = routing.harness.Budget()
        agent._plan_evidence(payload,decision,False,False,0,4,budget)
        self.assertEqual(payload["tool_choice"],"auto")
        self.assertEqual([t["name"] for t in agent._decision_tools(payload)],pending)
        decision.revisions = 1
        pending.pop()
        agent._plan_evidence(payload,decision,False,False,1,4,budget)
        self.assertEqual(payload["tool_choice"],"auto")
        self.assertEqual(payload["tools"],[{"name":pending[0]}])
        decision.revisions = 2
        agent._plan_evidence(payload,decision,False,False,2,4,budget)
        self.assertEqual(payload["tool_choice"],"none")

    @openai_areas("decision")
    def test_batched_evidence_reaches_final_request_without_another_selection(self):
        self._growth_turn(False)

    @openai_areas("decision")
    def test_model_writes_advice_using_verified_store_fields(self):
        self._growth_turn(True)

    @openai_areas("decision")
    def test_advice_and_card_anonymous_roles_in_final_turn(self):
        self._growth_turn(True, roles=True)

    def _growth_turn(self, bound, roles=False):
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
                if roles:
                    plan["alternatives"] = [BASE, dict(PILOT,action="특정 시간대에 직원 배치")]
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
                    if roles:
                        self.assertNotIn("generic_roles",schema["properties"])
                        answer.update(answer="시범 운영으로 직원 부담을 확인하세요. 목표까지 {{store.difference}} 남았습니다.",
                                      public_claims=[])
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
        if roles:
            self.assertEqual(response["answer"],"시범 운영으로 직원 부담을 확인하세요. 목표까지 4,000원 남았습니다.")
            self.assertEqual(response["read_views"][0]["options"][1]["action"], "특정 시간대에 직원 배치")
            self.assertNotIn("generic_roles",str(final["input"]))
        elif bound:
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
        self.assertIn("초과",facts["growth_goal"]["execution"]["order_target_relation"])
        exact = goal(orders_by_status={"paid":10})["execution"]
        self.assertEqual(exact["extra_orders_if_net_per_order_fixed"],3)
        self.assertEqual(exact["order_target_relation"],"목표와 일치")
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

    def test_plan_repair_can_ask_for_missing_fact_without_executing(self):
        from test_ai_jev import result
        requests = []
        question = "비교할 두 기간은 언제인가요?"
        def respond(request):
            requests.append(json.loads(request.content))
            if len(requests) == 1:
                item = dict(type="function_call", name=routing.business_decision.TOOL, call_id="plan",
                            arguments=json.dumps(dict(goal="매출 비교", proposal="추이", period_days=31)))
            else:
                item = dict(type="message", content=[dict(type="output_text",text=json.dumps(dict(question=question)))])
            return httpx.Response(200,json=dict(status="completed",output=[item]))

        client = httpx.Client
        with (
            patch.dict(os.environ, OPENAI_API_KEY="mock", EATLOG_OPENAI_MODEL="gpt-6-luna",
                       JEV_MODE="active", OPENCODE_API_KEY="dummy", DEEPSEEK_ENABLED="false"),
            patch.object(httpx.AsyncClient, "post", return_value=httpx.Response(200,json=result("analysis","sales"))),
            patch.object(agent.auth, "connection") as db,
            patch.object(agent.write_preview, "current_scope", return_value=None),
            patch.object(agent.harness, "dispatch") as dispatch,
            patch.object(httpx, "Client", side_effect=lambda **kw:client(transport=httpx.MockTransport(respond))),
        ):
            db.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = None
            reply = agent.respond("두 기간 매출을 비교 분석해 줘", [], "merchant", uuid4(),uuid4())
        self.assertEqual(len(requests),2)
        self.assertEqual(requests[1]["tool_choice"],"auto")
        self.assertEqual(requests[1]["text"]["format"]["name"],"clarify_task")
        self.assertEqual(reply["answer"],question)
        self.assertTrue(reply["_slots"]["jev_clarify"])
        self.assertFalse(reply["tools_used"])
        dispatch.assert_not_called()

    @shadow_shortlist
    def test_invalid_plan_correction_never_dispatches_invalid_inputs(self):
        from eatlog_api.domains.ai import audit
        from scripts import dev_langfuse
        from test_ai_decision_support import BASE, PILOT
        from unittest.mock import MagicMock
        from eatlog_api.domains.ai import harness
        from fastapi import HTTPException
        requests=[]
        def respond(req):
            wire=json.loads(req.content)
            requests.append(wire)
            if expand and len(requests)==1:
                item = dict(type="function_call",name=routing.EXPAND,call_id="more",
                            arguments=json.dumps({"areas":["decision"]}))
            elif len(requests)-expand<=2:
                plan=dict(goal="운영",proposal="판매 개선",alternatives=[BASE,PILOT])
                if len(requests)-expand==1 or invalid_again:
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
        for expand, invalid_again in ((False,False),(False,True),(True,False),(True,True)):
            requests.clear()
            traces = []
            with patch.dict(os.environ,dict(OPENAI_API_KEY="mock",EATLOG_OPENAI_MODEL="gpt-6-luna",DEEPSEEK_ENABLED="false")), \
                    patch.object(agent.auth,"connection",return_value=db), \
                    patch.object(agent.write_preview,"current_scope",return_value=None), \
                    patch.object(harness,"dispatch") as dispatch, self.assertLogs("uvicorn.error") as logs, \
                    patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(respond))):
                def ask():
                    with patch.object(audit,"ExecutionAudit"), dev_langfuse.instrument(None, lambda _, b: traces.extend(b)):
                        return audit.run(agent.respond,"매출 개선 전략",[],"merchant",uuid4(),uuid4())
                if invalid_again:
                    with self.assertRaises(HTTPException) as err:
                        ask()
                    self.assertEqual(err.exception.detail["code"],"AI_DECISION_PLAN_INVALID")
                else:
                    self.assertTrue(ask()["answer"])
                self.assertEqual(len(requests),expand+(2 if invalid_again else 3))
                self.assertEqual([t["name"] for t in requests[1+expand]["tools"]],["evaluate_business_decision"])
                self.assertEqual(sum(attr["value"] == {"boolValue":True} for span in traces
                                     for attr in span["attributes"] if attr["key"].endswith(".plan_correction")),1)
                self.assertNotIn("PRIVATE_SENTINEL",str(traces))
                self.assertIn("period_days",str(logs.output))
                self.assertNotIn("PRIVATE_SENTINEL",str(logs.output)+str(requests[1+expand:]))
                dispatch.assert_not_called()

    @shadow_shortlist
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

    @shadow_shortlist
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
        self.assertEqual(routing.report_args("store_pos_report",{"period_days":30},span),{"period_days":30})
        self.assertEqual(routing.report_args("store_visit_comparison",{},span),{})
        self.assertFalse(routing.reporting_dates("지난달과 이번달 매출 비교",None,today))

    def test_wrong_period_or_mixed_request_keeps_options(self):
        from datetime import date
        for question in ("오늘 매출 알려줘", "오늘 매출과 환불 추이 분석해줘", "오늘 매출 확인하고 PDF 저장"):
            plan = routing.route(question, [], "auto")
            self.assertFalse(plan.covers_sales("store_recorded_payments", {}, {
                "status":"ok","current":[],"period":{"start_date":"2026-06-01","end_date":"2026-06-07"}
            }, date(2026,6,7)))
            if question != "오늘 매출 알려줘":
                self.assertFalse(plan.sales_window)

    @shadow_shortlist
    def test_simple_read_keeps_model_and_excludes_unrelated_domains(self):
        request = self.capture("오늘 매출 얼마야?")[0]
        names = {t["name"] for t in request["tools"]}
        self.assertIn("store_recorded_payments", names)
        self.assertIn(routing.EXPAND, names)
        self.assertTrue(names.isdisjoint({"store_reviews","external_public_search","prepare_write_preview"}))
        self.assertNotIn("store_customer_booking_analysis", request["instructions"])

    def test_all_merchant_reads_still_have_an_area(self):
        self.assertFalse(set(routing.harness.tools.MERCHANT_SPECS) - routing.capabilities(set(routing.GROUPS), True))

    def test_explicit_window_survives_route_hint(self):
        dates = dict(start_date="2026-11-01",end_date="2026-11-30")
        chosen = dict(start_date="2026-12-01",end_date="2026-12-16")
        self.assertEqual(routing.report_args("store_recorded_payments",chosen,dates),chosen)

    @shadow_shortlist
    def test_expansion_restores_only_authorized_tools(self):
        first, second = self.capture("오늘 매출 얼마야?", {"areas":["feedback"],"mode":"add"})
        names = {t["name"] for t in second["tools"]}
        self.assertGreater(len(names), len(first["tools"]))
        self.assertIn("store_reviews", names)
        self.assertNotIn("store_staff_summary", names)
        self.assertIsNone(routing.expansion("{}"))
        self.assertIsNone(routing.expansion('{"areas":["other"]}'))
        self.assertNotIn(routing.EXPAND, names)
        self.assertNotIn("prepare_write_preview", names)
        self.assertEqual(second["input"][-1]["call_id"], "more")

    @openai_areas("booking", "queue", "decision")
    def test_booking_queue_and_price_advice(self):
        request = self.capture("예약과 웨이팅 현황 알려줘")[0]
        names = {t["name"] for t in request["tools"]}
        self.assertTrue({"store_current_waiting","store_reservations"} <= names)
        request = self.capture("디저트 가격 인상은 어떨까?")[0]
        names = {t["name"] for t in request["tools"]}
        self.assertTrue({"store_menu_settings","evaluate_business_decision","external_public_search"} <= names)

    def test_greeting_and_unrecognized_followup(self):
        self.assertFalse(self.capture("안녕")[0]["tools"])
        first = self.capture("그건?",history=[{"role":"assistant","content":"다시 확인할까요?"}])[0]
        self.assertEqual(first["tools"], [])
        self.assertNotIsInstance(first.get("tool_choice"), dict)

    @shadow_shortlist
    def test_shortlist_never_forces_a_first_read(self):
        for q, name, limit in (("오늘 예약 몇 건이야?", "store_reservations", 20),
                               ("오늘 매출 얼마야?", "store_recorded_payments", 13),
                               ("지금 웨이팅 몇 팀이야?", "store_current_waiting", 17),
                               ("미결제 주문 보여줘", "store_unsettled_orders", 26)):
            first, = self.capture(q)
            self.assertIn(first.get("tool_choice"), (None, "auto"))
            self.assertLessEqual(len(first["tools"]), limit)
            self.assertTrue({name,routing.EXPAND} <= {t["name"] for t in first["tools"]})

    def test_incomplete_task_retains_full_context(self):
        history = [{"role":"assistant","content":"필수 정보가 필요합니다.",
                    "_slots":{"missing":["date"],"tool":"store_reservations"}}]
        request = self.capture("오늘 매출 얼마야?", history=history)[0]
        names = {t["name"] for t in request["tools"]}
        self.assertTrue({"store_reservations","store_recorded_payments"} <= names)
        self.assertNotIn(routing.EXPAND, names)
        self.assertIn("Previous scoped fields", request["instructions"])

    def test_preview_schema_and_final_turn_budget(self):
        plan = routing.route("전화 예약을 등록해줘", [], "prepare")
        preview = {"name":"prepare_write_preview","parameters":{"required":["request"]}}
        payload = {"tools":[preview, {"name":"store_reviews"}]}
        self.assertEqual(plan.select(payload, can_expand=False), [preview])
        self.assertEqual(plan.select(dict(payload, tool_choice="none"), can_expand=True), [])

    @openai_areas("sales", "report")
    def test_new_period_analysis_is_not_saved_as_previous_report(self):
        """M16 저장 버그 재현: 저장 기록이 있는 대화에서 '지난주 매출 분석해서 PDF로 저장해줘'를 보내면
        모델이 조회 없이 저장 도구만 불러도 이전 기간(11/17~12/16) 분석이 2차판으로 저장되면 안 된다."""
        from fastapi import HTTPException
        from eatlog_api.domains.ai import report_commands
        history = [
            {"role":"user","content":"우리 매장 매출 분석해서 PDF로 저장해줘"},
            {"role":"assistant","content":"11월 17일~12월 16일 기록 결제 순액은 240,000원입니다.","read_views":[],
             "report_context":{"kind":"saved","formats":["pdf"]}},
        ]
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            if len(requests) == 1:
                # 실제 장애에서 모델이 한 선택: 지난주 조회 없이 저장 도구만 호출
                output = {"type":"function_call","name":report_commands.TOOL,"call_id":"save",
                          "arguments":json.dumps({"target":"current_analysis","selection":"explicit","formats":["pdf"]})}
            else:
                output = {"type":"message","content":[{"type":"output_text","text":"확인했습니다."}]}
            return httpx.Response(200, json={"status":"completed","output":[output]})

        client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY":"offline","EATLOG_OPENAI_MODEL":"gpt-6-luna"}), \
                patch.object(agent.write_preview, "current_scope", return_value=None), \
                patch.object(httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(handler))):
            try:
                result = agent.respond("지난주 매출 분석해서 PDF로 저장해줘", [], "merchant", uuid4(), uuid4(),
                                       trusted_history=history)
            except HTTPException as exc:
                # 저장을 거부하는 것도 허용한다(이전 분석을 새 기간 분석으로 저장하지 않으면 된다).
                self.assertEqual(exc.status_code, 409)
                return
        self.assertIn(report_commands.TOOL, {t["name"] for t in requests[0]["tools"]})
        self.assertNotIn("report_request", result, "조회 없이 이전 분석을 새 기간 보고서로 저장하려 했다")
        self.assertNotIn("report_command", result, "조회 없이 이전 분석을 새 기간 보고서로 저장하려 했다")
        # 서버가 저장 대신 '먼저 조회'로 돌려보냈는지: 두 번째 요청에는 저장 도구가 없고 매출 조회 도구가 있어야 한다.
        retry = requests[1]
        names = {t["name"] for t in retry["tools"]}
        self.assertNotIn(report_commands.TOOL, names)
        self.assertIn("store_recorded_payments", names)
        self.assertEqual(retry["tool_choice"], "required")
        # 가짜 모델이 끝내 조회하지 않았으므로 파일은 저장되지 않았다고 안내한다.
        self.assertIn("보고서를 저장하지 못했습니다", result["answer"])

    @openai_areas("report")
    def test_saving_existing_analysis_still_skips_new_read(self):
        """반대 경우: '아까 분석한 거 저장'은 새 조회 없이 기존 분석 저장 요청으로 그대로 처리한다."""
        from eatlog_api.domains.ai import report_commands
        history = [
            {"role":"user","content":"우리 매장 매출 분석해줘"},
            {"role":"assistant","content":"11월 17일~12월 16일 기록 결제 순액은 240,000원입니다.","read_views":[],
             "report_context":{"kind":"saved","formats":["pdf"]}},
        ]

        needs = {}
        def handler(request):
            output = {"type":"function_call","name":report_commands.TOOL,"call_id":"save",
                      "arguments":json.dumps({**needs,"target":"current_analysis","selection":"explicit","formats":["docx"]})}
            return httpx.Response(200, json={"status":"completed","output":[output]})

        client = httpx.Client
        with patch.dict(os.environ, {"OPENAI_API_KEY":"offline","EATLOG_OPENAI_MODEL":"gpt-6-luna"}), \
                patch.object(agent.write_preview, "current_scope", return_value=None), \
                patch.object(httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(handler))):
            result = agent.respond("아까 분석한 거 워드로도 저장해줘", [], "merchant", uuid4(), uuid4(), trusted_history=history)
            needs["needs_analysis"] = False
            with patch.object(agent, "requests_fresh_analysis", side_effect=AssertionError("reclassified")):
                second = agent.respond("매출 요약을 워드로 내보내 줘", [], "merchant", uuid4(), uuid4(), trusted_history=history)
        self.assertEqual(result["report_request"]["formats"], ["docx"])
        self.assertEqual(second["report_request"], result["report_request"])
        self.assertNotIn("needs_analysis", second["report_request"])

    def test_requests_fresh_analysis_separates_new_analysis_from_saving_existing(self):
        fresh = ("지난주 매출 분석해서 PDF로 저장해줘", "이번 달 예약 현황 분석하고 워드로 저장해 줘",
                 "12월 환불 내역 정리해서 보고서로 만들어줘", "매출 늘리는 방법 분석해서 PDF로 저장해줘")
        existing = ("아까 분석한 거 PDF로 저장해줘", "지금까지 분석한 내용을 PDF로 저장해 줘.",
                    "방금 매출 분석 결과 워드로 저장해줘", "이 내용 PDF로 저장해줘", "그거 JSON으로도 저장해",
                    "PDF로 저장해줘", "보고서 저장해줘", "위 분석 결과 PDF로 만들어줘", "조언해 준 내용 저장해줘")
        for message in fresh:
            self.assertTrue(agent.requests_fresh_analysis(message), message)
        for message in existing:
            self.assertFalse(agent.requests_fresh_analysis(message), message)

    def test_report_kept_with_limit_when_only_search_fails(self):
        """버그 #6 경로 C(2026-12-17): 외부 검색만 실패하고 매장 자료가 있으면 한계를 적고 저장한다."""
        search = "external_public_search"
        self.assertTrue(agent.keeps_report_with_limit([{"kind":"store_menu_settings"}], {search}))
        self.assertTrue(agent.keeps_report_with_limit([{"kind":"store_menu_settings"},{"kind":"external_references"}], set()))
        # 매장 자료가 없으면(빈 보고서) 저장하지 않는다.
        self.assertFalse(agent.keeps_report_with_limit([{"kind":"external_references"}], {search}))
        # 매장 자료 조회도 실패했으면 저장하지 않는다.
        self.assertFalse(agent.keeps_report_with_limit([{"kind":"store_menu_settings"}], {search, "store_sales_summary"}))
        # 서버가 저장하는데 모델이 '저장 기능이 없다'고 쓴 문장은 지운다.
        text = ("우리 순대국은 13,000원입니다.\n현재는 워드 파일로 저장할 수 있는 기능도 제공되지 않아, "
                "저장 대신 보고서용 내용을 답변으로 드릴 수 있습니다.")
        cleaned = agent.SAVE_DENIAL.sub("", text)
        self.assertIn("13,000원", cleaned)
        self.assertNotIn("기능", cleaned)

    def test_report_capability_filter_preserves_analysis_and_quoted_examples(self):
        for line in ("마진을 우선하세요! PDF로 저장할 수 없습니다.",
                     "원본 파일을 저장할 수 없습니다. 원가를 확인하세요.",
                     "보고서를 저장할 수 없습니다만 분석은 유효합니다."):
            self.assertEqual(agent.SAVE_DENIAL.sub("",line),line)
        self.assertFalse(agent.explicit_save_request("‘PDF로 저장해줘’라는 요청을 분석해 주세요."))
        message = "매출 분석해서 PDF 말고 워드로 저장해줘"
        self.assertFalse(agent.explicit_save_request(message))
        plan = dict(target="current_analysis", selection="explicit", formats=["docx"])
        self.assertEqual(agent.fresh_report_args(plan, message), plan)

    def test_server_schedules_explicit_save_request(self):
        """앱 재현(12-17 10:29): 모델이 저장 도구를 부르지 않고 '워드 파일은 저장할 수 없습니다'라고 답했다."""
        self.assertTrue(agent.explicit_save_request("순대국 가격이 적당한지 주변이랑 비교해서 워드로 저장해줘"))
        for message in ("워드로 저장하는 방법 알려줘", "PDF로 저장하지 마", "지난주 매출 분석해줘"):
            self.assertFalse(agent.explicit_save_request(message), message)
        text = "주변 가격입니다.\n워드 파일은 이 대화에서 저장할 수 없습니다.\n매장은 13,000원입니다."
        cleaned = agent.SAVE_DENIAL.sub("", text)
        self.assertNotIn("저장할 수 없습니다", cleaned)
        self.assertIn("13,000원", cleaned)

    def test_fresh_analysis_corrects_previous_report_target(self):
        """앱 재현(17:47~17:58): 저장된 보고서가 있는 대화에서 새 분석+워드 저장을 요청하면 모델이
        target=previous_report로 부르거나 selection과 formats를 어긋나게 보내 422가 났다."""
        from eatlog_api.domains.ai import harness
        message = "홍수 파스타 가격이 적당한지 주변이랑 비교해서 워드로 저장해줘"
        cases = [("previous_report","missing",[]), ("previous_report","explicit",["docx"]),
                 ("current_analysis","explicit",[]), ("current_analysis","missing",["docx"]),
                 ("current_analysis","all",["docx"]), ("current_analysis","choose",["docx","docx"])]
        for target, selection, formats in cases:
            args = agent.fresh_report_args({"target":target,"selection":selection,"formats":formats}, message)
            # 메시지에 적힌 형식(워드)이 우선한다.
            self.assertEqual((args["target"],args["selection"],args["formats"]),
                             ("current_analysis","explicit",["docx"]), (target,selection,formats))
            harness.dispatch(harness.PLAN_REPORT, args, uuid4(), "merchant", uuid4(), report_format="plan")
        # 형식이 적혀 있지 않으면 모델 값을 살리되 검증을 통과하게 맞춘다.
        plain = "메뉴 가격 비교해서 저장해줘"
        for (selection, formats), expected in ((("missing",[]),("choose",[])), (("explicit",[]),("choose",[])),
                                               (("all",["pdf"]),("all",[])), (("explicit",["pdf"]),("explicit",["pdf"]))):
            args = agent.fresh_report_args({"target":"previous_report","selection":selection,"formats":formats}, plain)
            self.assertEqual((args["selection"],args["formats"]), expected)
            harness.dispatch(harness.PLAN_REPORT, args, uuid4(), "merchant", uuid4(), report_format="plan")
