import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx
from eatlog_api.domains.ai import audit, role_agents, turn_graph
from scripts import dev_langfuse as dev


class DevelopmentTracing(unittest.TestCase):
    def test_local_launcher_requires_explicit_opt_in(self):
        with patch.dict(os.environ, {}, clear=True), patch("sys.argv", ["dev_langfuse.py","--check"]), \
                patch("pathlib.Path.is_file",return_value=False), patch.object(dev,"_connection") as connect:
            with self.assertRaisesRegex(SystemExit, "disabled"):
                dev.main()
            connect.assert_not_called()

    def test_network_failure_is_not_a_validation_failure(self):
        batches = []
        def offline(_):
            raise httpx.ReadTimeout("private-timeout")

        def replay(*args):
            return asyncio.run(role_agents.request("synthesize", {"model": "mock", "input": []},
                                                   offline, lambda data: data))

        with patch.object(audit, "ExecutionAudit"), dev.instrument(None, lambda _, b: batches.append(b)):
            with self.assertRaises(httpx.ReadTimeout):
                audit.run(replay, "", [], "merchant", None)
        serialized = json.dumps(batches)
        self.assertIn("transport_failed", serialized)
        self.assertNotIn("envelope_valid", serialized)
        self.assertNotIn("private-timeout", serialized)

    def test_review_marker_requires_structured_economic_evidence(self):
        state = {"economic_analysis": {"steps": [1]}, "specialist_review": {"comment": "private"}}
        for data in (state, {"economic_decision": state}):
            self.assertTrue(dev._has_review([{"type": "function_call_output", "output": json.dumps(data)}]))
        self.assertFalse(dev._has_review([{"type": "message", "content": json.dumps(state)},
                                          {"type": "function_call_output", "output": "invalid"},
                                          {"type": "function_call_output", "output": '{"specialist_review":true}'}]))

    def test_synthetic_roundtrip(self):
        received = []

        def collect(url, **kwargs):
            self.assertEqual(url, "http://localhost/api/public/otel/v1/traces")
            received.extend(kwargs["json"]["resourceSpans"][0]["scopeSpans"][0]["spans"])
            return httpx.Response(200, request=httpx.Request("POST", url))

        def fetch(url, **kwargs):
            if received:
                self.assertEqual(url, "http://localhost/api/public/v2/observations")
                self.assertEqual(kwargs["params"]["traceId"], received[0]["traceId"])
            return httpx.Response(200, request=httpx.Request("GET", url),
                                  json={"data": [dict(id=s["spanId"], name=s["name"], traceId=s["traceId"])
                                                 for s in received]})

        with patch.object(httpx, "post", collect), patch.object(httpx, "get", fetch), patch("time.sleep"):
            dev._check(("http://localhost/api/public/otel/v1/traces", ("pk", "sk")))
        self.assertEqual(len(received), 7)
        self.assertIn("plan_correction", json.dumps(received))
        self.assertTrue(all(x["parentSpanId"] == received[0]["spanId"] for x in received[1:]))

    def test_correction_contract_with_and_without_active_trace(self):
        name = "evaluate_business_decision"
        body = {"model": "mock", "tools": [{"name": name}], "input": ["private-fixture"]}
        batches = []
        original = role_agents.request

        def replay(*args):
            def send(_):
                return {"status": "completed", "output": [{"type": "function_call", "name": tool}]}
            return asyncio.run(role_agents.request("plan", body, send, lambda _: {"ok": True},
                                                   correction=name))

        with patch.object(audit, "ExecutionAudit"), dev.instrument(None, lambda _, b: batches.append(b)):
            for mode in ("customer", "merchant"):
                tool = name
                self.assertTrue(audit.run(replay, "", [], mode, None)["ok"])
                tool = "unexpected_write"
                with self.assertRaises(role_agents.UnexpectedTool):
                    audit.run(replay, "", [], mode, None)
        self.assertIs(role_agents.request, original)
        self.assertEqual(len(batches), 2)
        self.assertIn({"key": "langfuse.observation.metadata.plan_correction",
                       "value": {"boolValue": True}}, batches[0][0]["attributes"])
        self.assertNotIn("private-fixture", json.dumps(batches))
        self.assertNotIn(name, json.dumps(batches))

    def test_content_excluded_and_hooks_restored(self):
        original = audit.run, turn_graph.run
        private = "private-fixture"
        result = {"answer": private, "_slots": {"analysis_trace": {
            "text_changed": True, "rejected_fields": [private], "final_option": private}}}
        batches = []
        with patch.object(audit, "ExecutionAudit"), dev.instrument(None, lambda _, b: batches.append(b)):
            for mode in ("customer", "merchant"):
                self.assertIs(audit.run(lambda *a: result, private, [], mode, private), result)
        self.assertEqual(original, (audit.run, turn_graph.run))
        self.assertEqual(len(batches), 1)
        self.assertNotIn(private, json.dumps(batches))
        self.assertIn("text_changed", json.dumps(batches))

    def test_insecure_remote_rejected(self):
        with patch.dict(os.environ, LANGFUSE_PUBLIC_KEY="pk", LANGFUSE_SECRET_KEY="sk",
                        LANGFUSE_BASE_URL="http://example.com"):
            self.assertIsNone(dev._connection())
