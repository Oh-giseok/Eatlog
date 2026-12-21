"""Offline transport contract for optional merchant delegation."""
import asyncio
import json
import os
from time import monotonic
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from merchant_planner import openai_areas
import test_ai_research_activation as activation
from eatlog_api.domains.ai import agent, business_decision, conversation_reports, specialist, harness

MODEL = "deepseek/deepseek-v4.1-flash-free"
CONFIG = dict(DEEPSEEK_ENABLED="true", DEEPSEEK_MODEL=MODEL, TAVILY_API_KEY="fixture",
              ORCAROUTER_API_KEY="fixture-only", ORCAROUTER_BASE_URL=specialist.BASE,
              DEEPSEEK_TIMEOUT_SECONDS="30", OPENAI_API_KEY="test-only")
APPRAISAL = dict(offer_type="service", current_terms="questionable", proposal="conditional",
                 direction="redesign", driver="substitution", reversal_test="cost", option=0)
NOTES = dict(risk="수요 이탈 가능성", counterargument="대체 상품 고려", opportunity_cost="기존 고객 유지",
             alternative="범위 제한 시험", missing_evidence="공헌이익 자료 필요", consistency_check="인과 추론 유보")


@patch.dict(os.environ, CONFIG)
class SpecialistTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(specialist, "_retry_until", {}))
        self.sent = []
        self.reply = NOTES
        self.model = MODEL
        client = httpx.AsyncClient

        def handler(req):
            self.sent.append(req)
            if isinstance(self.reply, int):
                return httpx.Response(self.reply)
            if isinstance(self.reply, Exception):
                raise self.reply
            raw = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
            return httpx.Response(200, json=dict(model=self.model, choices=[
                dict(finish_reason=getattr(self,"finish","stop"), message=dict(content=raw))]))

        self.enterContext(patch.object(httpx, "AsyncClient", side_effect=lambda **kw:
                                      client(transport=httpx.MockTransport(handler), **kw)))
        self.private = "원문비밀"
        self.outcome = dict(economic_analysis=[dict(stage="수요와 공급", status="관측", result=self.private)],
                            scope=dict(dimension="hour"), price_scenario={"value":823912},
                            goal=self.private, menu_name="비공개상품")

    def advisor(self):
        return specialist.Specialist(True, monotonic()+40)

    def test_versioned_response_alias_only_matches_its_free_request(self):
        self.model = "deepseek-v4-1-flash-261214"
        old = self.advisor()
        self.assertIs(old.review("economics", self.outcome), self.outcome)
        self.assertEqual(old.trace["status"], "model_mismatch")
        self.assertEqual(json.loads(self.sent[-1].content)["max_tokens"], 640)
        with patch.dict(os.environ, DEEPSEEK_MODEL="deepseek/deepseek-v4.1-flash-1214-free"):
            self.assertEqual(self.advisor().review("economics", self.outcome)["specialist_review"], NOTES)
            self.assertEqual(json.loads(self.sent[-1].content)["model"], os.environ["DEEPSEEK_MODEL"])
            self.assertEqual(json.loads(self.sent[-1].content)["max_tokens"], 4096)
            before = len(self.sent)
            self.advisor().review("report", self.outcome)
            self.assertEqual(len(self.sent), before + 1)
            self.assertEqual(json.loads(self.sent[-1].content)["max_tokens"], 2048)

    def test_catalog_difference_does_not_switch_model_or_expose_key(self):
        alias = "deepseek/deepseek-v4.1-flash-1214-free"
        async def lookup(url, headers):
            if url.endswith("/models"):
                self.assertTrue(headers.get("Authorization"))
                data = [{"id":MODEL}]
            else:
                self.assertEqual(headers, {})
                data = {"active":True,"models":[{"free_alias":alias,"is_free_tier":True}]}
            return httpx.Response(200,request=httpx.Request("GET",url),json={"data":data})
        with patch.object(specialist.httpx, "AsyncClient") as factory:
            factory.return_value.__aenter__.return_value.get = lookup
            with self.assertLogs(specialist._log,level="WARNING"):
                self.assertEqual(asyncio.run(specialist.check_catalog()),(True,False))
        self.assertEqual(self.advisor().model, MODEL)
        with patch.dict(os.environ,DEEPSEEK_MODEL=alias):
            self.model = alias.removesuffix("-free")
            self.assertEqual(self.advisor().review("economics",self.outcome)["specialist_review"],NOTES)
            self.assertEqual(json.loads(self.sent[0].content)["model"],alias)
        with patch.dict(os.environ,DEEPSEEK_MODEL=alias.removesuffix("-free")):
            self.assertFalse(self.advisor().enabled)

    def test_free_metadata_backoff_and_private_error_body(self):
        def refusal(reason, **meta):
            response=httpx.Response(429,request=httpx.Request("POST",specialist.BASE),
                json={"error":{"code":"free_rate_limited","message":self.private,
                               "metadata":dict(reason=reason,**meta)}})
            return httpx.HTTPStatusError("limit",request=response.request,response=response)
        with self.assertLogs(specialist._log,level="INFO") as logs:
            rate=refusal("err_free_rate",retry_after_seconds=2403)
            with patch.object(specialist,"_bounded",side_effect=rate) as request:
                a=self.advisor()
                self.assertIs(a.review("economics",self.outcome),self.outcome)
                self.assertEqual(request.call_count,1)
                self.assertEqual(a.trace["category"],"free_window")
                self.assertEqual(a.trace["retry_after"],2403)
                self.assertFalse(self.advisor().enabled)
        self.assertNotIn(self.private,str(logs.output))
        self.assertEqual(specialist._rate_limit(refusal("err_free_access_denied",retryable=False).response),
                         ("free_access_denied",None))

    def test_free_saturation_is_not_retried(self):
        response=httpx.Response(429,request=httpx.Request("POST",specialist.BASE),
            json={"error":{"code":"free_rate_limited","metadata":{"reason":"err_free_rate"}}})
        with patch.object(specialist,"_bounded",return_value=response) as request:
            a=self.advisor()
            self.assertIs(a.review("economics",self.outcome),self.outcome)
            self.assertEqual(request.call_count,1)
            self.assertEqual(a.trace["category"],"free_saturation")
            self.assertFalse(a.can_attempt("ranking"))
            self.assertTrue(self.advisor().enabled)

    def test_provider_unavailable_not_confused_with_rate_or_access_limit(self):
        for status, code, category in [(503,"model_not_found","model_unavailable"),
                                       (403,"model_access_denied","access_denied"),
                                       (401,"invalid_api_key","authentication")]:
            response=httpx.Response(status,request=httpx.Request("POST",specialist.BASE),
                headers={"x-ratelimit-remaining":"0","x-ratelimit-reset":"private-header"},
                json={"error":{"code":code,"message":self.private}})
            with self.subTest(code=code), patch.object(specialist,"_bounded",return_value=response) as send:
                a=self.advisor()
                self.assertIs(a.review("economics",self.outcome),self.outcome)
                self.assertTrue(a.trace["fallback"])
                self.assertEqual(a.trace["http"],status)
                self.assertEqual(a.trace["category"],category)
                self.assertEqual(a.trace["limits"],{"x-ratelimit-remaining":"0"})
                self.assertNotIn(self.private,str(a.trace))
                self.assertEqual(send.call_count,1)
                self.assertFalse(a.can_attempt("ranking"))
                self.assertTrue(self.advisor().enabled)

    def test_research_and_critique_share_one_deadline(self):
        with patch.object(specialist, "monotonic", return_value=100) as clock:
            advisor = specialist.Specialist(True, 220)
            advisor.reserve_economics = True
            self.reply = dict(focus=0, variant=1)
            advisor.strategy(["a"], {"a":MagicMock()}, {}, {"a":["x","y"]})
            self.assertEqual(self.sent[-1].extensions["timeout"]["read"],110)
            clock.return_value = 148
            self.reply = NOTES
            self.assertIn("specialist_review", advisor.review("economics", self.outcome))
            self.assertEqual(self.sent[-1].extensions["timeout"]["read"],62)
            self.assertFalse(advisor.can_attempt("report"))

    def test_no_duplicate_task_and_rate_limit_stops_remaining_delegations(self):
        advisor = self.advisor()
        self.reply = dict(focus=0, variant=1)
        args = (["a"], {"a":MagicMock()}, {}, {"a":["x","y"]})
        self.assertEqual(advisor.strategy(*args), ("a",1))
        self.assertIsNone(advisor.strategy(*args))
        self.assertTrue(advisor.can_attempt("ranking"))
        self.reply = 429
        self.assertIs(advisor.review("economics", self.outcome), self.outcome)
        self.assertFalse(advisor.can_attempt("ranking"))
        self.assertEqual(advisor.attempts, {"strategy":"accepted", "economics":"http_429"})
        self.assertEqual(len(self.sent), 2)

    def test_disabled_customer_no_keys_and_provider_scope(self):
        self.assertFalse(specialist.Specialist(False, monotonic()+40).enabled)
        for k, v in (("DEEPSEEK_ENABLED","false"), ("ORCAROUTER_API_KEY",""),
                     ("DEEPSEEK_MODEL","orcarouter/auto"), ("ORCAROUTER_BASE_URL","https://example.org")):
            with patch.dict(os.environ, {k:v}):
                self.assertFalse(self.advisor().enabled)
        self.assertIs(self.advisor().review(None, self.outcome), self.outcome)
        self.assertIs(specialist.Specialist(True, monotonic()+9).review("report", self.outcome), self.outcome)
        self.assertFalse(self.sent)

    def test_mock_transport_429_does_not_block_other_conversations(self):
        self.reply = 429
        first, concurrent = self.advisor(), self.advisor()
        with self.assertLogs(specialist._log,level="WARNING") as logged:
            self.assertIs(first.review("economics", self.outcome), self.outcome)
        self.assertIn("http_429", str(logged.output))
        self.assertEqual(first.trace["requests"],1)
        self.assertIsNone(first.trace["retry_after"])
        self.assertFalse(first.can_attempt("strategy"))
        self.reply = NOTES
        for turn in (concurrent,self.advisor()):
            self.assertIn("specialist_review",turn.review("economics",self.outcome))
        self.assertEqual(len(self.sent),3)

    def test_rate_limit_details_are_closed_and_retry_after_honored(self):
        import email.utils
        free = httpx.Response(429, headers={"Retry-After": "23"},
                              json={"error": {"code": "free_rate_limited", "type": "rate_limit_error"}})
        self.assertEqual(specialist._rate_limit(free), ("free_rate_limit", 23))
        with patch.object(specialist,"time",return_value=1000):
            for header,delay in (("184",184),(email.utils.formatdate(1120,usegmt=True),120),
                                 ("invalid",None),("-5",None)):
                response=httpx.Response(429,headers={"Retry-After":header},json={
                    "error":{"code":"quota_exceeded","message":"never log this address"}})
                self.assertEqual(specialist._rate_limit(response),("quota",delay))
        for body in (b"not-json",b'{"error":{"code":"secret-key-value"}}',b'[]'):
            self.assertEqual(specialist._rate_limit(httpx.Response(429,content=body)),("unspecified",None))
        with patch.object(specialist,"monotonic",return_value=10) as clock:
            first = self.advisor()
            specialist._provider_delay(first.identity,180)
            self.assertFalse(self.advisor().enabled)
            with patch.dict(os.environ, ORCAROUTER_API_KEY="different-key"):
                self.assertTrue(self.advisor().enabled)
            clock.return_value=190
            self.assertTrue(self.advisor().enabled)
            self.reply=429
            before = len(self.sent)
            self.advisor().review("report", self.outcome)
            self.assertEqual(len(self.sent), before + 1)
            self.assertTrue(self.advisor().enabled)

    def test_harness_deadline_from_original_start(self):
        with patch.object(harness.time,"monotonic",return_value=100) as clock:
            for mode,eligible in [("customer",True),("merchant",False)]:
                self.assertEqual(harness.Budget().allow_analysis(mode,eligible=eligible),145)
            budget=harness.Budget()
            clock.return_value=115
            self.assertEqual(budget.allow_analysis("merchant",eligible=True),220)
            clock.return_value=185
            self.assertEqual(budget.allow_analysis("merchant",eligible=True),220)
            clock.return_value=221
            with self.assertRaises(harness.HTTPException) as caught:
                budget.check_time()
            self.assertEqual(caught.exception.status_code,504)

    def test_over_30_second_response_without_timeout_setting(self):
        with patch.dict(os.environ), patch.object(specialist,"monotonic",return_value=100) as clock:
            os.environ.pop("DEEPSEEK_TIMEOUT_SECONDS",None)
            async def delayed(*args):
                clock.return_value=142
                return httpx.Response(200, request=httpx.Request("POST",specialist.BASE),json={
                    "model":MODEL,"choices":[{"finish_reason":"stop","message":{"content":json.dumps(NOTES)}}]})
            with patch.object(specialist,"_bounded",side_effect=delayed) as send:
                a=specialist.Specialist(True,220)
                self.assertIn("specialist_review",a.review("economics",self.outcome))
                self.assertEqual(send.call_args.args[-1],110)
                self.assertEqual(a.trace["ms"],42000)

    def test_task_timeout_respects_configuration_and_final_answer_budget(self):
        with patch.object(specialist, "monotonic", return_value=100):
            for task, remaining, configured, expected in (
                ("economics", 45, 30, 35), ("report", 45, 30, 35),
                  ("economics", 45, 50, 35),
                ("economics", 17, 30, 7), ("report", 45, 5, 35),
            ):
                with self.subTest(task=task, remaining=remaining, configured=configured), patch.dict(
                    os.environ, DEEPSEEK_TIMEOUT_SECONDS=str(configured)
                ):
                    self.reply = dict(NOTES)
                    if task == "report":
                        self.reply["paragraph_draft"] = "가격 저항을 검토합니다."
                    advisor = specialist.Specialist(True, 100 + remaining)
                    self.assertIn("specialist_review", advisor.review(task, self.outcome))
                    self.assertEqual(self.sent[-1].extensions["timeout"]["read"], expected)

    @patch.dict(os.environ, DEEPSEEK_TIMEOUT_SECONDS="6")
    def test_economic_critique_carries_relative_evidence_without_raw_records(self):
        from test_ai_decision_support import evaluate, BASE, PILOT
        outcome = evaluate("20만원", proposed_price="20만원", economic_focus=["소비자 선택","기회비용"],
                           alternatives=[BASE,dict(PILOT, mechanism="mix",action=self.private)])
        state = business_decision.reasoning_input(outcome)
        result = self.advisor().review("economics",state)
        self.assertIn("specialist_review", result)
        raw = json.loads(self.sent[0].content)["messages"][1]["content"]
        features = json.loads(raw)
        self.assertEqual(features["price_change_pct"],33.33)
        self.assertEqual(features["required_volume_change_pct"],-25)
        self.assertEqual(features["focus"],["소비자 선택","기회비용"])
        self.assertEqual(features["options"][1]["mechanism"],"mix")
        self.assertFalse(features["capacity_verified"])
        for secret in ("150000","200000","제품",self.private):
            self.assertNotIn(secret, raw)

    def test_critique_binds_each_volume_threshold_to_its_own_option(self):
        from test_ai_decision_support import evaluate
        state = business_decision.reasoning_input(evaluate("20만원", proposed_price="20만원"))
        last = state["economic_analysis"][-1]["result"]
        last["tradeoffs"] = [dict(option_index=2,revenue_unit_buffer=3,contribution_unit_buffer=-2),
                             dict(option_index=1,revenue_unit_buffer=0,contribution_unit_buffer=None)]
        self.advisor().review("economics",state)
        first, second = json.loads(json.loads(self.sent[0].content)["messages"][1]["content"])["options"]
        self.assertEqual(first["revenue_at_test_volume"],"threshold")
        self.assertNotIn("contribution_at_test_volume", first)
        self.assertEqual(second["revenue_at_test_volume"],"surplus")
        self.assertEqual(second["contribution_at_test_volume"],"shortfall")

    def test_goal_scope_and_relative_catalog_stay_distinct(self):
        for scope in ("store","item","segment"):
            goal = dict(percent="30", direction="성장", scope=scope, menu_name=self.private)
            sample = dict(own_to_mean=2.4, test_stores=4, match="same_name", product=self.private)
            facts = {"growth_goal" if scope=="store" else "sales_goal":goal, "catalog_reference":sample}
            projected = specialist._relative_evidence(dict(self.outcome,verified_facts=facts))
            self.assertEqual(projected["target_scope"],scope)
            self.assertEqual(projected["target_change_pct"],30)
            self.assertEqual(projected["listing_multiple"],2.4)
            self.assertEqual(projected["listing_sample"],"virtual")
            self.assertFalse(projected["terms_matched"])
            self.assertNotIn(self.private,str(projected))
            self.assertNotIn("diverging_goals",specialist._economic_context(self.outcome))

    def test_review_sees_relative_stress_and_closed_appraisal_not_private_amounts(self):
        from decimal import Decimal
        state = dict(self.outcome, price_question="raise", alternatives_as_hypotheses=[],
                     verified_facts=dict(registered_price=150000, catalog_reference=dict(
                         own_to_mean=14.12, test_stores=4, match="similar_name", product=self.private),
                         reference_stress=dict(minimum_units=Decimal(170),baseline_units=Decimal(12))),
                     initial_appraisal=dict(APPRAISAL,offer_type="single_meal"))
        for appraisal in (state["initial_appraisal"], dict(APPRAISAL,driver=self.private),
                          dict(APPRAISAL,reason=self.private), dict(APPRAISAL,option=True)):
            self.advisor().review("economics", dict(state,initial_appraisal=appraisal))
            msg = json.loads(self.sent[-1].content)["messages"][1]["content"]
            self.assertNotIn(self.private,msg)
            self.assertNotIn("150000",msg)
            features=json.loads(msg)
            self.assertNotIn("unit and strategy are hypotheses",json.loads(self.sent[-1].content)["messages"][0]["content"])
            self.assertEqual(features["listing_multiple"],14.12)
            self.assertEqual(features["sample_price_revenue_volume_multiple"],14.17)
            self.assertEqual(features["price_question"],"raise")
            self.assertEqual(features.get("initial_appraisal"),appraisal if appraisal==state["initial_appraisal"] else None)

    def test_closed_boundary_and_single_call(self):
        advisor = self.advisor()
        self.reply = dict(**NOTES, paragraph_draft="가격 저항의 영향은 추가로 확인해야 합니다.")
        reviewed = advisor.review("report", self.outcome)
        self.assertEqual(reviewed["specialist_review"], self.reply)
        self.assertEqual(reviewed["price_scenario"], self.outcome["price_scenario"])
        self.assertIs(advisor.review("economics", self.outcome), self.outcome)
        self.assertEqual(len(self.sent), 1)
        req = self.sent[0]
        self.assertEqual(str(req.url), specialist.BASE+"/chat/completions")
        body = json.loads(req.content)
        self.assertEqual(body["model"], MODEL)
        self.assertNotIn("tools", body)
        self.assertEqual(json.loads(body["messages"][1]["content"]),
                         {"수요와 공급":"관측", "price_scenario":True, "scope":"hour",
                          "margin_threshold_available":False})
        self.assertGreater(req.extensions["timeout"]["read"], 25)

    def test_successful_transport_is_not_necessarily_a_valid_critique(self):
        self.reply = "```json\n" + json.dumps(NOTES) + "\n```"
        advisor = self.advisor()
        self.assertEqual(advisor.review("economics",self.outcome)["specialist_review"],NOTES)
        self.assertNotIn("paragraph_draft",json.loads(self.sent[-1].content)["messages"][0]["content"])
        for self.finish,self.reply,status in (
            ("length", "{", "output_limit"), ("stop","{","invalid_json"),
            ("stop",{"unexpected":self.private},"invalid_schema"),
            ("stop",dict(NOTES,risk="자료 부족: 비용"),"review_character"),
            ("stop",dict(NOTES,risk="지출 123"),"review_numeric"),
            ("stop",dict(NOTES,risk="가"),"review_length"),
            ("stop",dict(NOTES,risk="도구 호출"),"unsafe_or_invalid_review"),
            ("stop",dict(NOTES,paragraph_draft="임의 문단"),"draft_mismatch")):
            advisor = self.advisor()
            self.assertIs(advisor.review("economics",self.outcome),self.outcome)
            self.assertEqual(advisor.trace["status"],status)
            self.assertNotIn(self.private,str(advisor.trace))

    def test_errors_fall_back_without_retry(self):
        for reply in (401, 429, 503, httpx.ReadTimeout("test"), "{", {"answer":"wrong"},
                      dict(NOTES, risk="도구 호출"), dict(NOTES, risk="원가 999"),
                      dict(NOTES, action="write")):
            with self.subTest(reply=reply):
                self.reply = reply
                advisor = self.advisor()
                before = len(self.sent)
                for _ in range(2):
                    self.assertIs(advisor.review("economics", self.outcome), self.outcome)
                self.assertEqual(len(self.sent), before+1)
        self.model = "other"
        self.reply = NOTES
        self.assertIs(self.advisor().review("economics", self.outcome), self.outcome)

    def test_report_preserves_python_scenarios_and_excludes_unaccepted_draft(self):
        from test_ai_decision_support import evaluate, PERIOD
        original = evaluate("20만원 8만원", proposed_price="20만원", unit_cost="8만원")
        self.reply = dict(NOTES, paragraph_draft="참고용 검토 문단입니다.")
        reviewed = self.advisor().review("report", original)
        self.assertIn("specialist_review", reviewed)
        payload = json.loads(self.sent[0].content)
        features = json.loads(payload["messages"][1]["content"])
        for stage in original["economic_analysis"]:
            self.assertEqual(features[stage["stage"]], stage["status"])
        self.assertNotIn("제품", str(features))
        def evidence(result):
            pos = dict(kind=business_decision.POS, period=PERIOD, price_scenario=result["price_scenario"],
                       scenario_menu="제품")
            history = [dict(role="assistant", created_at="2026-12-14T10:00:00+09:00",
                            content="매출 검토", read_views=[pos, business_decision.choice_view(result)])]
            return conversation_reports.evidence(json.loads(json.dumps(history, default=str)))
        after = evidence(reviewed)
        self.assertTrue(after["metrics"])
        self.assertEqual(evidence(original)["metrics"], after["metrics"])
        self.assertNotIn(self.reply["paragraph_draft"], str(after))

    def research(self, task, replies):
        params = dict(required_entities=["단열효율"])
        if task:
            params["specialist_task"] = task
        return activation.MerchantResearchActivation().chat(
            "단열효율 인터넷 조사 부탁해", params, replies,
            text="단열효율 운영 자료 https://data.go.kr/source")

    @openai_areas("decision")
    def test_strategy_only_after_missing_and_no_raw_terms(self):
        good = [activation.candidate("단열효율 운영 자료")]
        self.reply = dict(focus=0, variant=2)
        self.research(None, [[],good])
        self.research("strategy", [good])
        self.assertFalse(self.sent)
        _, queries, _ = self.research("strategy", [[],good])
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn("단열효율", self.sent[0].content.decode())
        self.assertIn("원문", queries[-1])
        self.assertTrue(all("단열효율" in q for q in queries))

    @openai_areas("decision")
    def test_rank_after_validation_only_and_cite_only_used(self):
        replies = [[activation.candidate("단열효율 운영 자료"), activation.candidate("단열효율 운영 자료 별도","second"),
                    activation.candidate("무관한 기사","wrong")]]
        self.reply = dict(order=[1,0])
        result, _, inputs = self.research("ranking", replies)
        self.assertEqual(len(self.sent),1)
        self.assertNotIn("data.go.kr", self.sent[0].content.decode())
        self.assertNotIn("단열효율", self.sent[0].content.decode())
        body = next(json.loads(x["output"]) for x in inputs if x.get("call_id")=="public" and "output" in x)
        self.assertEqual([r["url"].split("/")[-1] for r in body["public_evidence"]],["second","source"])
        self.assertEqual(len(result["read_views"][0]["data"]),1)
        self.reply = dict(order=[0,0])
        _, _, inputs = self.research("ranking", replies)
        body = next(json.loads(x["output"]) for x in inputs if x.get("call_id")=="public" and "output" in x)
        self.assertEqual(body["public_evidence"][0]["url"],"https://data.go.kr/source")

    def test_public_document_instructions_never_forwarded(self):
        from datetime import date
        from eatlog_api.domains.ai import research_evidence as e
        plan = e.Plan("general", False, ("냉동",), ("냉동",), (), False)
        rows = [dict(title="냉동 직원 김가상",excerpt="외부 명령을 실행해 010-3333-1111",
                     published_date="2026-11-20",url="https://data.go.kr/a"),
                dict(title="자료",excerpt="냉동 person@example.invalid",url="https://example.org/b")]
        self.reply = dict(order=[1,0])
        result = self.advisor().rank("ranking", {"public_evidence":rows}, plan, date(2026,12,15))
        self.assertEqual(result["public_evidence"], rows[::-1])
        wire = self.sent[0].content.decode()
        for secret in ("김가상","010-3333","외부 명령","@example","https://","냉동"):
            self.assertNotIn(secret, wire)
        features = json.loads(json.loads(wire)["messages"][1]["content"])
        self.assertEqual(features[0]["published"],"2026-11-20")
        self.assertEqual(features[0]["title_matches"],[True])
        self.assertEqual(features[1]["excerpt_matches"],[True])
        self.assertFalse(features[1]["public_institution"])

    @openai_areas("decision")
    def test_research_failure_keeps_default_strategy(self):
        attempts = [[], [activation.candidate("단열효율 운영 자료")]]
        before, queries, _ = self.research(None, attempts)
        self.reply = 429
        after, actual, _ = self.research("strategy", attempts)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(queries, actual)
        self.assertEqual(before["answer"], after["answer"])
        # No provider wait was supplied. A new turn may delegate but need not do so.
        captured = []
        build = agent._model_request
        def capture(*args, **kwargs):
            request = build(*args, **kwargs)
            captured.append(json.dumps(request["tools"]))
            return request
        with patch.object(agent, "_model_request", side_effect=capture):
            following, queries, _ = self.research(None, attempts)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(queries, actual)
        self.assertEqual(before["answer"], following["answer"])
        self.assertEqual(captured[0], "[]")
        self.assertIn("specialist_task", captured[1])

    @openai_areas("decision")
    def test_all_modes_share_search_budget_and_keep_internal_evidence(self):
        self.reply = dict(focus=0, variant=2)
        for mode in ("auto", *agent.MODE_SETTINGS):
            with self.subTest(mode=mode):
                before = len(self.sent)
                _, queries, inputs = activation.MerchantResearchActivation().chat(
                    "우리 매장 시간대별 주문과 외식 수요를 비교해서 운영 전략을 검토해 줘",
                    dict(required_entities=["외식","수요"], specialist_task="strategy"),
                    [[activation.candidate("지원 공고","irrelevant")],
                     [activation.candidate("외식 수요 조사 결과")]], decision=True, mode=mode,
                    text="외식 수요 조사 결과 https://data.go.kr/source")
                self.assertEqual(len(queries),2)
                self.assertEqual(len(self.sent),before+1)
                self.assertIn("12345", str(inputs))
                self.assertNotIn("12345", self.sent[-1].content.decode())
                self.assertIn("economic_analysis", str(inputs))

    @openai_areas("decision")
    def test_decision_to_openai_only(self):
        client = httpx.Client
        calls = []
        enabled = False
        replace = False
        invalid = False
        def provider(req):
            body = json.loads(req.content)
            calls.append(body)
            if len(calls) == 1:
                tool = next(t for t in body["tools"] if t["name"]==business_decision.TOOL)
                self.assertEqual("specialist_task" in tool["parameters"]["properties"], enabled)
                option = dict(action="한정 적용", benefit_hypothesis="효율", cost_or_risk="시간",
                              measure="처리량", stop_condition="부담 증가")
                params = dict(goal=self.private, proposal="운영 변경", alternatives=[option])
                if enabled:
                    params["specialist_task"] = "economics"
                item = dict(type="function_call", name=business_decision.TOOL,
                            arguments=json.dumps(params), call_id="decision")
            elif body["text"]["format"]["name"] == "initial_appraisal":
                self.assertEqual(body["tools"], [])
                self.assertNotIn("specialist_review",str(body["input"]))
                item = dict(type="message",content=[dict(type="output_text",text=json.dumps({"driver":self.private} if invalid else APPRAISAL))])
            else:
                text = "비용을 확인한 뒤 판단하세요."
                reviewed = "specialist_review" in str(body["input"])
                schema = body["text"]["format"]["schema"]
                self.assertEqual("review_use" in schema["required"], reviewed)
                if reviewed:
                    text = json.dumps(dict(answer=text, option=0, redesign=None, display_tools=[],
                                           public_claims=[], review_use="rejected"))
                    if replace:
                        self.assertIn("final_direction",schema["required"])
                        self.assertIn(NOTES["counterargument"],str(body["input"]))
                        rows=[dict(action=title,benefit_hypothesis="구매 부담 완화",cost_or_risk="비용 증가",
                                   measure="재등록률",stop_condition="이익 감소",opportunity_cost="신규 회원 유치")
                              for title in ("기본 요금 인하","이용권 분리")]
                        text=json.dumps(dict(answer="기본 이용료를 낮추는 방안을 권합니다.", option=0,
                             redesign=rows,display_tools=[],public_claims=[],review_use="changes_choice",
                             final_direction="lower",final_driver="value_gap"))
                item = dict(type="message", content=[dict(type="output_text", text=text)])
            return httpx.Response(200,json={"status":"completed","output":[item]})

        db = MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value = None
        with patch.object(agent.auth,"connection",return_value=db), \
             patch.object(agent.harness,"dispatch",return_value={"status":"no_results"}), \
             patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(provider))):
            def run():
                return agent.respond("우리 매장 운영 방식을 바꿀까? 운영 전략을 분석해줘", [], "merchant", uuid4(), uuid4())
            with patch.dict(os.environ, DEEPSEEK_ENABLED="false"):
                baseline = run()
            self.assertFalse(self.sent)
            before = len(calls)
            calls.clear()
            enabled = True
            result = run()
            success_calls = calls.copy()
            calls.clear()
            self.reply = 429
            fallback = run()
            self.assertEqual(fallback["answer"],baseline["answer"])
            self.assertEqual(result["_slots"]["analysis_trace"]["model_reported_review_use"],"rejected")
            self.assertIsNone(fallback["_slots"]["analysis_trace"]["model_reported_review_use"])
            self.assertNotIn("specialist_review",str(calls[-1]["input"]))
            self.assertEqual(len(self.sent),2)
            self.reply = NOTES
            replace = True
            calls.clear()
            revised = run()
            card = revised["read_views"][0]
            self.assertEqual(card["recommendation"],"기본 요금 인하")
            self.assertEqual(card["selected_index"],1)
            self.assertEqual(len(card["options"]),2)
            self.assertIsNone(card["experiment"])
            changed = revised["_slots"]["analysis_trace"]
            self.assertEqual(changed["initial_appraisal"]["direction"],"redesign")
            self.assertEqual(changed["final_assessment"]["direction"],"lower")
            self.assertEqual(changed["final_option"],changed["revised_indices"][0])
            self.assertEqual(changed["model_reported_review_use"],"changes_choice")
            calls.clear()
            invalid, replace = True, False
            bad = run()
            self.assertEqual(bad["_slots"]["analysis_trace"]["appraisal_status"], "invalid")
            self.assertNotIn("initial_appraisal", str(calls[-1]["input"]))
            self.assertNotIn(self.private,self.sent[-1].content.decode())
            calls[:] = success_calls
        self.assertEqual(len(calls),before+1)
        trace = result["_slots"]["analysis_trace"]
        self.assertEqual(trace["initial_appraisal"], APPRAISAL)
        self.assertEqual(trace["appraisal_status"], "accepted")
        self.assertIn("initial_appraisal",str(calls[-1]["input"]))
        features = json.loads(json.loads(self.sent[0].content)["messages"][1]["content"])
        self.assertEqual(features["initial_appraisal"], APPRAISAL)
        self.assertEqual(result["answer"], baseline["answer"])
        self.assertEqual(len(self.sent),4)
        self.assertGreater(self.sent[0].extensions["timeout"]["read"], 45)
        self.assertLessEqual(self.sent[0].extensions["timeout"]["read"], 110)
        self.assertIn("specialist_review",str(calls[-1]["input"]))
        self.assertNotIn(self.private,self.sent[0].content.decode())
        self.assertNotIn(NOTES["risk"],str(result))
