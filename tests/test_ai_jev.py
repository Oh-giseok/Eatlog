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


@patch.dict(os.environ, JEV_MODE="active", OPENCODE_API_KEY="dummy")
class JevTests(unittest.TestCase):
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
        data["answers"]["secondary"]["confidence"] = 0.74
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

    def test_reverse_consensus_only_shortlists_tools(self):
        for task, area, score, expected in (
                ("chat", "none", .71, "chat"), ("read", "sales", .93, "read"),
                ("analysis", "none", .96, "analysis"), ("write", "booking", .94, "unclear"),
                ("report", "report", .92, "unclear"), ("read", "sales", .32, "unclear")):
            data = result(task, area, "operations", "critique")
            for row, confidence in zip(data["answers"].values(), (score,.65,.24,.66)):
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
            data["answers"]["primary"]["confidence"] = .68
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
