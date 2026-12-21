import json
import os
import time
import unittest
from unittest.mock import patch

import httpx

from eatlog_api.domains.ai import jev, merchant_routing as routing


def result(task="read", primary="queue", secondary="none", review="main"):
    return {"model":"jev-1.13-free","answers":{
        k: {"type":"choice", "confidence":0.94, "choice":v}
        for k,v in zip(("task","primary","secondary","review"),(task,primary,secondary,review))
    }}


@patch.dict(os.environ, JEV_MODE="active", OPENCODE_API_KEY="dummy", EATLOG_MERCHANT_ROUTING="A")
class JevTests(unittest.TestCase):
    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="D")
    def test_d_direct_scopes_and_preview_boundaries(self):
        for task,primary in (("chat","none"),("read","booking"),("analysis","menu"),("write","settings")):
            with self.subTest(task=task), patch.object(jev,"_request",return_value=httpx.Response(
                    200,json=result(task,primary))) as req:
                hint=self.classify("질문")
                self.assertTrue(hint.guided)
                self.assertIs(req.await_args.args[-1],jev.QUESTIONS)
                req.assert_awaited_once()
                plan=hint.apply()
                self.assertEqual(routing.write_preview.TOOL_NAME in plan.names,task=="write")
                self.assertEqual(routing.business_decision.TOOL in plan.names,task=="analysis")
                if task=="chat":
                    self.assertFalse(plan.names)
                    self.assertFalse(hint.can_clarify)
                if task=="read":
                    self.assertIn("store_today_operations",plan.names)
                    self.assertNotIn("store_recorded_payments",plan.names)

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="D")
    def test_d_reverse_goal_retains_secondary_and_review(self):
        reverse={"answers":{k:dict(type="choice",choice=v,confidence=.91) for k,v in
                 dict(goal="document",focus="sales",secondary="visits",review="critique").items()}}
        with patch.object(jev,"_request",side_effect=[httpx.Response(200,json=result("unclear")),
                        httpx.Response(200,json=reverse)]) as req:
            hint=self.classify("매출과 방문을 분석해 보고서로 작성해줘")
        self.assertEqual(req.await_count,2)
        self.assertIs(req.await_args.args[-1],jev.OUTCOME_QUESTIONS)
        self.assertEqual(hint.topics,{"sales","visits","report"})
        self.assertEqual(hint.review,"report")
        self.assertEqual(hint.goal,"document")
        self.assertFalse(hint.apply().clarify)
        self.assertIn(routing.harness.PLAN_REPORT,hint.apply().names)

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="D")
    def test_d_uncertainty_is_not_authorization(self):
        with patch.object(jev,"_request",side_effect=[httpx.Response(200,json=result("unclear")),TimeoutError()]):
            hint=self.classify("지난달 얼마야?")
        plan=hint.apply()
        self.assertTrue(hint.can_clarify)
        self.assertFalse(plan.clarify)
        self.assertNotIn(routing.write_preview.TOOL_NAME,plan.names)
        self.assertNotIn(routing.external_search.TOOL,plan.names)
        self.assertIn("store_recorded_payments",plan.names)

    def test_b_goal_working_backwards(self):
        def reply(key,choice,score,focus):
            return httpx.Response(200,json={"answers":{
                key:dict(type="choice",choice=choice,confidence=score),
                "focus":dict(type="choice",choice=focus,confidence=.9)}})
        for score, expected in ((.749,2),(.75,1)):
            with self.subTest(score=score),patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="B"),patch.object(
                    jev,"_request",side_effect=[reply("purpose","read",score,"sales"),
                                               reply("goal","document",.88,"booking")]) as req:
                hint=self.classify("매출과 예약을 분석해 보고서로 작성해줘")
                self.assertEqual(req.await_count,expected)
                self.assertEqual(set(req.await_args_list[0].args[-1]),{"purpose","focus"})
                self.assertTrue(hint.direct)
                self.assertFalse(hint.apply().clarify)
                if expected==2:
                    self.assertEqual(set(req.await_args.args[-1]),{"goal","focus"})
                    self.assertEqual(hint.goal,"document")
                    self.assertEqual(hint.topics,{"booking"})
                self.assertNotIn(routing.write_preview.TOOL_NAME,hint.apply().names)

    def test_b_uncertainty_is_not_user_ambiguity(self):
        low=httpx.Response(200,json={"answers":{"purpose":dict(type="choice",choice="unclear",confidence=.9)}})
        with patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="B"),patch.object(
                jev,"_request",side_effect=[low,TimeoutError()]):
            plan=self.classify("지난주 매출은?").apply()
            self.assertFalse(plan.clarify)
            self.assertIn("store_recorded_payments",plan.names)

    def test_c_skips_classifier(self):
        with patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="C",OPENCODE_API_KEY=""),patch.object(
                jev,"_request",side_effect=AssertionError) as req:
            hint=self.classify()
            self.assertTrue(hint.direct)
            self.assertFalse(hint.apply().clarify)
            req.assert_not_called()

    def multi(self, **overrides):
        values = dict.fromkeys(jev.MULTI_QUESTIONS,"no")
        values.update(intent="analysis",action="none",output="file",need="ready",review="critique",
                      d_sales="yes",d_pos="yes",d_visits="yes",d_booking="yes",d_queue="yes")
        values.update(overrides)
        return {"answers":{k:dict(type="choice",confidence=.93,choice=v) for k,v in values.items()}}

    def test_independent_domains_preserve_report_topics(self):
        hint=jev.parse(self.multi())
        self.assertEqual((hint.intent,hint.output,hint.action),("analysis","file","none"))
        self.assertEqual(hint.topics,{"sales","pos","visits","booking","queue","report"})
        self.assertNotIn(routing.write_preview.TOOL_NAME,hint.apply().names)
        data=self.multi()
        data["answers"]["d_sales"]["confidence"]=.749
        self.assertIsNone(jev.parse(data))
        data["answers"]["d_sales"]["confidence"]=.75
        self.assertIsNotNone(jev.parse(data))

    def test_low_domain_requests_tool_free_review(self):
        data=self.multi()
        data["answers"]["d_booking"]["confidence"]=.5
        with patch.object(jev,"_request",return_value=httpx.Response(200,json=data)) as req:
            hint=self.classify("매출과 예약을 보고서로 작성해줘")
            self.assertTrue(hint.verify)
            self.assertFalse(hint.apply().names)
            req.assert_awaited_once()

    def test_weak_intent_rechecked_once_and_no_implicit_report(self):
        data=self.multi()
        data["answers"]["intent"]["confidence"]=.61
        with patch.object(jev,"_request",side_effect=[httpx.Response(200,json=data),httpx.Response(200,json=self.multi())]) as req:
            hint=self.classify("매출이 왜 줄었지?")
            self.assertTrue(hint.verify)
            self.assertEqual(req.await_count,2)

    def test_resolve_distinguishes_data_from_missing_inputs(self):
        from eatlog_api.domains.ai import merchant_resolution as mr
        def resolve(**kw):
            row=dict(state="ready",intent="analysis",output="chat",domains=["crm","visits","benefit"],
                     action="preview",missing_fields=[],review="main")
            row.update(kw)
            items=[dict(type="message",content=[dict(type="output_text",text=json.dumps(row))])]
            return mr.resolve(items,"회원 방문 이력으로 쿠폰을 추천해줘. 발급은 하지 마.")
        advice,choices=resolve()
        self.assertFalse(choices)
        self.assertEqual(advice.task,"analysis")
        self.assertNotIn(routing.write_preview.TOOL_NAME,advice.apply().names)
        self.assertNotIn(routing.FORM,advice.apply().names)
        self.assertEqual(resolve(output="file"),(None,{}))
        self.assertEqual(resolve(domains=["unsafe"]),(None,{}))
        self.assertEqual(resolve(state="ready",missing_fields=["target"]),(None,{}))
        h,choices=resolve(state="missing",missing_fields=["target"])
        self.assertIsNone(h)
        self.assertEqual(len(choices),1)
        self.assertEqual(next(iter(choices.values()))["fields"],["대상"])
        self.assertEqual(resolve(state="ambiguous",domains=[]),(None,{}))

    def classify(self, text="대기 고객 목록", seconds=45):
        return jev.classify(text, time.monotonic()+seconds, routing.route(text, [], "auto"))

    def test_opt_in_and_budget(self):
        with patch.object(jev, "_request") as request:
            for env in ({"JEV_MODE":"off"},{"JEV_MODE":"unknown"},{"OPENCODE_API_KEY":""}):
                with patch.dict(os.environ, env):
                    self.assertIsNone(self.classify())
            self.assertIsNone(self.classify(seconds=9))
            for text in ("010-1234-5678", "test@example.org","인물_bad", "a"*2001):
                self.assertIsNone(self.classify(text))
            request.assert_not_called()

    def test_shadow_sees_no_private_refs(self):
        with patch.dict(os.environ, JEV_MODE="shadow"), patch.object(httpx.AsyncClient,"post",
                return_value=httpx.Response(200,json=result())) as post:
            self.assertIsNone(self.classify("인물_abcdef123456 고객"))
            post.assert_awaited_once()
            body = post.call_args.kwargs["json"]
            self.assertEqual(body["model"], "jev-1.13-free")
            self.assertEqual(body["state"], "[익명] 고객")
            self.assertEqual(set(body), {"model","state","questions"})
            self.assertEqual(post.call_args.args[0], "https://opencode.ai/inference/systemone/v1/systemone")

    def test_invalid_and_failure_no_retry(self):
        low = result()
        low["answers"]["task"]["confidence"] = 0.3
        for response in (httpx.Response(429),httpx.Response(503),httpx.Response(200,text="broken"),
                         httpx.Response(200,json=low),httpx.Response(200,json=result(primary="arbitrary_tool")),
                         httpx.Response(200,json=result("unclear")),httpx.Response(200,json=result("chat","sales")),
                         TimeoutError(),httpx.ConnectError("offline")):
            with patch.object(jev,"_request",side_effect=[response, response]) as req:
                hint = self.classify()
                if isinstance(response, httpx.Response) and response.status_code == 200 and response.text != "broken":
                    self.assertEqual(hint.task, "unclear")
                    self.assertTrue(hint.apply().clarify)
                    self.assertFalse(hint.apply().names)
                else:
                    self.assertIsNone(hint)
                    req.assert_awaited_once()
                    continue
                if response.json()["answers"]["task"]["choice"] == "unclear" or response.json()["answers"]["primary"]["choice"] == "arbitrary_tool":
                    req.assert_awaited_once()
                else:
                    self.assertEqual(req.await_count, 2)
                    self.assertIs(req.await_args.args[-1], jev.REVERSE_QUESTIONS)

    def test_reverse_outage_preserves_abstention(self):
        for failure in (httpx.Response(429), httpx.Response(503), TimeoutError()):
            with patch.object(jev, "_request", side_effect=[
                    httpx.Response(200, json=result("chat","sales")), failure]) as req:
                self.assertTrue(self.classify().apply().clarify)
                self.assertEqual(req.await_count, 2)
                self.assertLessEqual(req.await_args.args[2], req.await_args_list[0].args[2])

    def test_secondary_and_review_cannot_override_primary(self):
        data = result("analysis", "staff", "sales", "critique")
        data["answers"]["secondary"]["confidence"] = 0.64
        del data["answers"]["review"]
        hint = jev.parse(data)
        self.assertEqual(hint.topics, {"staff"})
        self.assertIsNone(hint.review)
        self.assertIsNone(jev.parse(result("read", "none", "crm")))
        self.assertIsNone(jev.parse(result("write", "none", "booking")))
        self.assertIsNone(jev.parse(result("chat", "none", "queue")))

    def test_all_domains_and_expansion(self):
        self.assertEqual(set(jev.DOMAINS)-{"none"},set(routing.GROUPS))
        for group in routing.GROUPS:
            base = routing.route("야", [], "auto")
            plan = jev.parse(result(primary=group)).apply(base)
            self.assertIn(group,plan.topics)
            self.assertNotIn(routing.write_preview.TOOL_NAME,plan.names)
            self.assertFalse(plan.expanded)
            self.assertIn("sales",plan.extend({"sales"}).topics)
        write = jev.parse(result("write","booking")).apply(base)
        self.assertIn(routing.write_preview.TOOL_NAME,write.names)

    def test_analysis_report_does_not_create_file_or_payment(self):
        h = jev.parse(result("analysis_report","menu","sales","critique"))
        self.assertEqual(h.review,"report")
        scope = h.apply(routing.route("안녕", [], "auto"))
        self.assertEqual(scope.topics,{"menu","sales","report"})
        self.assertTrue({routing.harness.PLAN_REPORT, routing.business_decision.TOOL} <= scope.names)
        self.assertNotIn(routing.write_preview.TOOL_NAME,scope.names)
        self.assertIsNone(jev.parse(result("read","menu","none","critique")).review)
        self.assertEqual(jev.parse(result("analysis","menu","none","critique")).review,"economics")

    def test_secondary_preservation_requires_full_agreement(self):
        def ballot(task="analysis", primary="benefit", secondary="sales", score=.83):
            data = result(task,primary,secondary)
            data["answers"]["secondary"]["confidence"] = score
            return jev._ballot(data)

        for task in ("read","analysis","write","report","analysis_report"):
            first = ballot(task,score=.75)
            reverse = ballot(task,score=.51)
            hint = jev._resolve(reverse,first)
            expected = task in ("read","analysis")
            self.assertEqual("sales" in hint.topics,expected)
            self.assertEqual(hint.secondary,"sales" if expected else "none")
            self.assertEqual(hint.secondary_reason,"preserved_initial" if expected else "below_threshold")
            self.assertEqual(reverse["secondary"].confidence,.51)
        for first in (ballot("read"),ballot(primary="booking"),ballot(secondary="visits"),
                      ballot(score=.749),ballot(secondary="none"),None):
            self.assertEqual(jev._resolve(ballot(score=.51),first).secondary,"none")
        for second in (ballot(score=0),ballot(secondary="none"),ballot(primary="none",score=.51)):
            self.assertEqual(jev._resolve(second,ballot()).secondary,"none")
        self.assertEqual(jev._resolve(ballot(primary="none",score=.51),ballot(primary="none")).secondary,"none")
        self.assertEqual(jev._resolve(ballot(primary="none"),ballot()).secondary_reason,"current")
        first = ballot()
        for key in ("secondary","primary","task"):
            self.assertEqual(jev._resolve(ballot(score=.51),{k:v for k,v in first.items() if k!=key}).secondary,"none")
        changed = jev._resolve(ballot(secondary="visits"),first)
        self.assertEqual(changed.topics,{"benefit","visits"})
        for score in (.42,.99):
            dup = jev._resolve(ballot(secondary="benefit",score=score),first)
            self.assertEqual((dup.secondary,dup.secondary_reason),("none","duplicate_primary"))
            self.assertEqual(dup.topics,{"benefit"})

    def test_secondary_is_independent_and_keeps_domain_contract(self):
        for questions in (jev.QUESTIONS, jev.REVERSE_QUESTIONS):
            primary = questions["primary"]["criteria"]
            secondary = questions["secondary"]["criteria"]
            self.assertEqual(set(primary), set(secondary))
            self.assertNotEqual(primary["sales"], secondary["sales"])
        for domain, confidence, topics in [
                ("sales", .99, {"sales"}), ("visits", .97, {"sales","visits"}),
                ("visits", .74, {"sales"}), ("none", .90, {"sales"})]:
            data = result("read","sales",domain)
            data["answers"]["secondary"]["confidence"] = confidence
            self.assertEqual(jev.parse(data).topics,topics)

    def test_sales_agreement_still_requires_task_threshold(self):
        for score, expected in ((.74, "unclear"), (.75, "read")):
            replies = []
            for task_score, domain_score in ((.67, .98), (score, .96)):
                data = result("read", "sales", "sales")
                data["answers"]["task"]["confidence"] = task_score
                data["answers"]["primary"]["confidence"] = domain_score
                replies.append(httpx.Response(200, json=data))
            with self.subTest(score=score), patch.object(jev, "_request", side_effect=replies) as request:
                hint = self.classify("최근 30일 매출과 이전 30일 매출을 비교해줘")
                self.assertEqual(hint.task, expected)
                self.assertEqual(request.await_count, 2)
                initial, retry = request.await_args_list
                self.assertEqual(initial.args[-1]["intent"]["criteria"], jev.INTENTS)
                self.assertEqual(retry.args[-1]["task"]["criteria"], jev.TASKS)

    def test_independent_intent_threshold_on_reverse(self):
        for score, expected in ((.74,"unclear"),(.75,"read")):
            replies=[]
            for value in (.67,score):
                data=self.multi(intent="read",output="chat",review="main",d_booking="no",d_visits="no",d_pos="no",d_queue="no")
                data["answers"]["intent"]["confidence"]=value
                replies.append(httpx.Response(200,json=data))
            with self.subTest(score=score), patch.object(jev,"_request",side_effect=replies) as request:
                hint=self.classify("최근 30일 매출과 이전 30일 매출을 비교해줘")
                self.assertEqual(hint.task,expected)
                self.assertEqual(request.await_count,2)
                self.assertIs(request.await_args_list[1].args[-1],jev.MULTI_REVERSE)

    def test_live_analysis_preview_conflicts_are_read_only(self):
        from eatlog_api.domains.ai import merchant_resolution as mr
        for domains in (["feedback","sales","visits"],["sales"],["crm","visits","benefit"]):
            row=dict(state="ready",intent="analysis",output="chat",action="preview",domains=domains,
                     missing_fields=[],review="main")
            items=[dict(type="message",content=[dict(type="output_text",text=json.dumps(row))])]
            hint,choices=mr.resolve(items,"개선안을 추천해줘")
            self.assertFalse(choices)
            self.assertEqual((hint.task,hint.action,hint.topics),("analysis","none",set(domains)))
            self.assertFalse({routing.FORM,routing.write_preview.TOOL_NAME} & hint.apply().names)

    def test_confidence_boundary_first_and_reverse(self):
        for field in ("task", "primary"):
            for score, expected_calls in ((.749, 2), (.75, 1), (.80, 1)):
                first = result("read", "sales")
                first["answers"][field]["confidence"] = score
                reverse = result("read", "sales")
                for key in ("task", "primary"):
                    reverse["answers"][key]["confidence"] = .75
                with self.subTest(field=field, score=score), patch.object(
                        jev, "_request", side_effect=[httpx.Response(200, json=x)
                                                     for x in (first, reverse)]) as request:
                    hint = self.classify("최근 30일 매출과 이전 30일 매출을 비교해줘")
                    self.assertEqual(request.await_count, expected_calls)
                    self.assertEqual(hint.task, "read")
                    self.assertIn("store_recorded_payments", hint.apply().names)
                    self.assertNotIn(routing.write_preview.TOOL_NAME, hint.apply().names)

    def test_secondary_and_independent_review_boundary(self):
        for score, topics, review in ((.749, {"sales"}, None), (.75, {"sales", "menu"}, "economics")):
            data = result("analysis", "sales", "menu", "critique")
            for key in ("secondary", "review"):
                data["answers"][key]["confidence"] = score
            hint = jev.parse(data)
            self.assertEqual(hint.topics, topics)
            self.assertEqual(hint.review, review)

    def test_write_at_threshold_only_offers_preview(self):
        data = result("write", "booking")
        for key in ("task", "primary"):
            data["answers"][key]["confidence"] = .75
        plan = jev.parse(data).apply()
        self.assertEqual(plan.names - routing.capabilities({"booking"}, False),
                         {routing.write_preview.TOOL_NAME})
        data["answers"]["task"]["confidence"] = .749
        self.assertIsNone(jev.parse(data))

    def test_reverse_consensus_only_shortlists_tools(self):
        for task, area, score, expected in (
                ("chat", "none", .71, "chat"), ("read", "sales", .93, "read"),
                ("analysis", "none", .96, "analysis"), ("write", "booking", .94, "unclear"),
                ("report", "report", .92, "unclear"), ("read", "sales", .32, "unclear")):
            data = result(task, area, "operations", "critique")
            for row, confidence in zip(data["answers"].values(), (score,.64,.24,.63)):
                row["confidence"] = confidence
            with self.subTest(task=task, score=score), patch.object(
                    jev, "_request", return_value=httpx.Response(200, json=data)) as request:
                hint = self.classify()
                self.assertEqual(request.await_count, 2)
                self.assertEqual(hint.task, expected)
                self.assertEqual(hint.review, "economics" if task == "analysis" else None)
                self.assertNotIn("operations", hint.topics)
                self.assertNotIn(routing.write_preview.TOOL_NAME, hint.apply().names)
                if task == "read" and expected == "read":
                    self.assertIn("store_recorded_payments", hint.apply().names)
                if expected in ("chat","unclear"):
                    self.assertFalse(hint.apply().names)

    def test_bad_scores_and_divergent_low_domains_do_not_gain_authority(self):
        for value in (True, "1", -1, 1.01, float("nan"), float("inf")):
            data = result()
            data["answers"]["task"]["confidence"] = value
            self.assertIsNone(jev.parse(data))
        responses = []
        for area in ("crm","sales"):
            data = result(primary=area)
            data["answers"]["primary"]["confidence"] = .74
            responses.append(httpx.Response(200,json=data))
        with patch.object(jev, "_request", side_effect=responses):
            self.assertTrue(self.classify().apply().clarify)

    def test_followup_only_carries_server_marked_clarifications(self):
        marker = {"jev_clarify":True}
        history = [{"role":"user","content":"이전 별개 요청"},
                   {"role":"assistant","content":"별개 답변"},
                   {"role":"user","content":"지난달이랑 비교해줘"},
                   {"role":"assistant","content":"어떤 지표인가요?", "_slots":marker},
                   {"role":"user","content":"매출"},
                   {"role":"assistant","content":"비교 기간은요?", "_slots":marker}]
        safe = [{k:v for k,v in item.items() if k!="_slots"} for item in history]
        text = jev.continuation("이번 달",safe,marker,trusted_history=history)
        self.assertIsInstance(text,jev.ClarifiedRequest)
        self.assertEqual(json.loads(text),dict(original_request="지난달이랑 비교해줘",
            question="비교 기간은요?", current_request="이번 달",
            clarifications=[dict(question="어떤 지표인가요?",reply="매출")]))
        self.assertEqual(jev.continuation("이번 달",safe,{}),"이번 달")
