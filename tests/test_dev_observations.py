"""No provider credentials or external network required."""
import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx

from eatlog_api.domains.ai import audit, privacy, report_files
from scripts import dev_langfuse as dev

PRIVATE = "sensitive-fixture@example.invalid"
CONNECTION = ("http://localhost/api/public/otel/v1/traces", ("pk", "sk"))


class SafeTrace(unittest.TestCase):
    def capture(self, fn):
        batches = []
        with patch.object(audit, "ExecutionAudit"), dev.instrument(None, lambda _, b: batches.append(b)):
            audit.run(fn, PRIVATE, [], "merchant", PRIVATE)
        self.assertEqual(len(batches), 1)
        dev.obs.inspect_batch(batches[0], dev._fields)
        return batches[0]

    def test_price_counts_only(self):
        from test_ai_price_context import run_case
        def simulate(*args):
            run_case()
            return {"answer":"synthetic","tools_used":[]}
        batch = self.capture(simulate)
        data = json.dumps(batch,ensure_ascii=False)
        for key in ("prices.screen","prices.benchmark","price_historical","price_duplicates","price_stores"):
            self.assertIn(key,data)
        for token in ("가람식당","example.org","라떼","4500원"):
            self.assertNotIn(token,data)

    def test_backward_goal_only_exports_closed_labels(self):
        from eatlog_api.domains.ai import jev
        import time
        def simulate(*args):
            def response(key,value):
                return httpx.Response(200,json={"answers":{key:dict(type="choice",choice=value,confidence=.96),
                       "focus":dict(type="choice",choice="sales",confidence=.94)}})
            with patch.dict(os.environ,JEV_MODE="active",EATLOG_MERCHANT_ROUTING="B",OPENCODE_API_KEY="dummy"), patch.object(
                    jev,"_request",side_effect=[response("purpose","unclear"),response("goal","facts")]):
                self.assertEqual(jev.classify("sample hidden prompt",time.monotonic()+30).goal,"facts")
            return {"answer":"synthetic","tools_used":[]}
        batch=self.capture(simulate)
        text=json.dumps(batch)
        self.assertIn("routing.reverse",text)
        self.assertIn("outcome_hint",text)
        self.assertIn("routing_variant",text)
        self.assertNotIn("sample hidden prompt",text)

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="A")  # legacy task/primary reverse ballot
    def test_preserved_sales_trace(self):
        from eatlog_api.domains.ai import jev
        import time
        def simulate(*args):
            def ballot(p,s):
                return httpx.Response(200,json={"answers":{
                    "task":dict(type="choice",choice="analysis",confidence=.97),
                    "primary":dict(type="choice",choice="benefit",confidence=p),
                    "secondary":dict(type="choice",choice="sales",confidence=s)}})
            with patch.dict(os.environ,JEV_MODE="active",OPENCODE_API_KEY="offline"), patch.object(
                    jev,"_request",side_effect=[ballot(.74,.83),ballot(.66,.51)]) as req:
                hint = jev.classify("compare",time.monotonic()+30)
            self.assertEqual(req.await_count,2)
            self.assertEqual(hint.topics,{"benefit","sales"})
            self.assertIn("store_recorded_payments",hint.apply().names)
            self.assertNotIn(jev.routing.write_preview.TOOL_NAME,hint.apply().names)
            return {"answer":"ok","tools_used":[]}
        spans = self.capture(simulate)
        reverse = next(s for s in spans if s["name"]=="routing.reverse")
        meta = {a["key"].split(".")[-1]:next(iter(a["value"].values())) for a in reverse["attributes"]}
        self.assertEqual(meta["secondary_confidence_bp"],"5100")
        self.assertEqual(meta["secondary_effective_bp"],"8300")
        self.assertEqual(meta["secondary_reason"],"preserved_initial")
        self.assertEqual(meta["final_secondary"],"sales")
        self.assertFalse(meta["secondary_disagreement"])
        self.assertNotIn(PRIVATE,json.dumps(spans))

    @patch.dict(os.environ,EATLOG_MERCHANT_ROUTING="A")  # legacy task/primary reverse ballot
    def test_routing_rejection_and_safe_candidates(self):
        from eatlog_api.domains.ai import jev, merchant_choices
        import time
        def simulate(*args):
            def ballot(task):
                return httpx.Response(200,json={"answers":{
                    "task":dict(type="choice",choice=task,confidence=.61),
                    "primary":dict(type="choice",choice="sales",confidence=.99),
                    "secondary":dict(type="choice",choice=PRIVATE,confidence=.99)}})
            with patch.dict(os.environ,JEV_MODE="active",OPENCODE_API_KEY="offline"), patch.object(
                    jev,"_request",side_effect=[ballot("read"),ballot("analysis")]):
                hint = jev.classify("compare",time.monotonic()+30)
            self.assertEqual(hint.task,"unclear")
            raw = json.dumps({"choices":[dict(task="read",topic="sales",fields=[]),
                                          dict(task=PRIVATE,topic=PRIVATE,fields=[])]})
            items = [{"type":"message","content":[dict(type="output_text", text=raw)]}]
            dev.obs.model_decision({"output":items},{"text":merchant_choices.FORMAT},dev.mark)
            merchant_choices.options(items,"compare")
            return {"answer":"ok","tools_used":[]}
        spans = self.capture(simulate)
        data = {s["name"]:{a["key"].split(".")[-1]:next(iter(a["value"].values()))
                           for a in s["attributes"]} for s in spans}
        self.assertFalse(data["routing.jev"]["jev_accepted"])
        self.assertEqual(data["routing.initial"]["task_confidence_bp"],"6100")
        self.assertEqual(data["routing.reverse"]["task"],"analysis")
        self.assertEqual(data["routing.candidates"]["clarification_reason"],"task_disagreement")
        self.assertEqual(data["eatlog.dev.merchant"]["candidate_1_topic"],"sales")
        self.assertNotIn(PRIVATE,json.dumps(spans))
        spans[0]["attributes"].append({"key":dev.obs.PREFIX+"openai_task","value":{"stringValue":PRIVATE}})
        with self.assertRaises(ValueError):
            dev.obs.inspect_batch(spans,dev._fields)

    def test_listing_groups_only_on_final_wire(self):
        def simulate(*args):
            groups=[dict(use=kind,median_krw=54321) for kind in ("hypothesis_only","conditional_check")]
            state=dict(economic_decision=dict(grade_b_signals=groups))
            with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200,json={}))) as client:
                client.post("https://api.openai.com/v1/responses",json={"input":[
                    dict(type="function_call_output",output=json.dumps(state))]})
            return {"answer": PRIVATE}
        spans=self.capture(simulate)
        dev.obs.inspect_batch(spans,dev._fields)
        attrs={a["key"]:a["value"] for span in spans for a in span["attributes"]}
        for kind in ("hypothesis","conditional"):
            self.assertEqual(attrs[dev.obs.PREFIX+"price_b_"+kind+"_groups"],{"intValue":"1"})
        self.assertNotIn("median_krw",str(spans))

    def test_final_wire_and_usage(self):
        def simulate(*args):
            def reply(req):
                return httpx.Response(200, json={"output": [PRIVATE], "usage": {
                    "input_tokens": 12, "output_tokens": 4, "input_tokens_details": {"cached_tokens": 3}}})
            with httpx.Client(transport=httpx.MockTransport(reply)) as client:
                client.post("https://api.openai.com/v1/responses",
                            json={"input": PRIVATE, "model": "gpt-4o-mini"})
            privacy.ModelBoundary().minimize_text(PRIVATE, query=True)
            report_files.render({"name": PRIVATE}, "json")
            return {"answer": PRIVATE}
        spans = self.capture(simulate)
        with patch.object(httpx, "post", return_value=httpx.Response(
                200, request=httpx.Request("POST", CONNECTION[0]))) as post:
            dev._send(CONNECTION, spans)
            body = json.dumps(post.call_args.kwargs["json"])
            self.assertNotIn(PRIVATE, body)
            for k in ("cached_tokens", "total_tokens", "privacy.input", "report.json", "gpt-4o-mini"):
                self.assertIn(k, body)
            self.assertEqual(body.count("openai.responses"), 1)
            spans[0]["attributes"].append({"key":dev.obs.PREFIX+"input_tokens","value":{"stringValue":PRIVATE}})
            with self.assertRaises((ValueError, KeyError)):
                dev._send(CONNECTION, spans)
            self.assertEqual(post.call_count, 1)

    def test_async_and_missing_usage(self):
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda r: httpx.Response(503, text=PRIVATE))) as client:
                for _ in range(2):
                    await client.post("https://api.orcarouter.ai/v1/chat/completions",
                                      json={"model": PRIVATE})
        body = json.dumps(self.capture(lambda *a: asyncio.run(run())))
        self.assertEqual(body.count("orcarouter.deepseek"), 2)
        self.assertIn("503", body)
        self.assertIn("retry_after_failure", body)
        for k in (PRIVATE, "total_tokens", "cost_microusd"):
            self.assertNotIn(k, body)

    def test_exception_and_export_failure_preserve_result(self):
        def chat(*a):
            def failed(r):
                raise httpx.ReadTimeout(PRIVATE)
            with httpx.Client(transport=httpx.MockTransport(failed)) as client:
                with self.assertRaises(httpx.ReadTimeout):
                    client.post("https://api.tavily.com/search")
            return {"answer": PRIVATE}
        spans = self.capture(chat)
        self.assertIn("timeout", json.dumps(spans))
        with dev.instrument(None, lambda *_: 1/0), patch.object(audit, "ExecutionAudit"):
            self.assertEqual(audit.run(chat, "", [], "merchant", None), {"answer": PRIVATE})

    def test_disabled_and_invalid(self):
        original = audit.run
        with patch.dict(os.environ, {}, clear=True):
            with dev.dev_server(dev._connection()):
                self.assertIs(audit.run, original)
            os.environ.update(LANGFUSE_PUBLIC_KEY="pk", LANGFUSE_SECRET_KEY="sk",
                              LANGFUSE_BASE_URL="http://example.org")
            self.assertIsNone(dev._connection())

    def test_nested_and_rejected_private_properties(self):
        from eatlog_api.domains.ai import conversation_reports, manus_report
        def simulate(*args):
            with patch.object(manus_report, "enabled", return_value=True):
                with self.assertRaises(Exception):
                    conversation_reports.compose({"conversation":[],"metrics":[],"sources":[]})
        # Never contact Manus. The transport raises before any request can leave.
        with patch.object(httpx.HTTPTransport, "handle_request", side_effect=httpx.ConnectError(PRIVATE)), \
             patch.dict(os.environ, MANUS_API_KEY="fixture"):
            spans = self.capture(simulate)
        ids = {s["spanId"] for s in spans[1:]}
        self.assertTrue(any(s.get("parentSpanId") in ids for s in spans))
        spans[-1]["debug"] = PRIVATE
        with self.assertRaises(ValueError):
            dev.obs.inspect_batch(spans, dev._fields)

    def test_one_merchant_http_request_one_root(self):
        from fastapi.testclient import TestClient
        from eatlog_api import auth
        from eatlog_api.domains.ai import router, contacts
        from eatlog_api.main import app
        from uuid import uuid4
        batches = []
        result = dict(answer=PRIVATE, tools_used=[], reservation_execution_available=False)
        account, store = uuid4(), uuid4()
        with patch.dict(app.dependency_overrides, {auth.current_account: lambda: {"id": account}}), \
             patch.object(auth, "store_access"), patch.object(auth, "connection"), \
             patch.object(router, "respond", return_value=result), patch.object(audit, "ExecutionAudit"), \
             patch.object(contacts, "prepare", return_value=contacts.Contacts()), \
             dev.instrument(None, lambda _, b: batches.append(b)):
            client = TestClient(app)
            response = client.post("/ai/chat", json={"mode":"merchant", "message":"hello", "store_id":str(store)})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["answer"], PRIVATE)
        self.assertEqual(len(batches), 1)
        dev.obs.inspect_batch(batches[0], dev._fields)
        body = json.dumps(batches)
        for secret in (PRIVATE, str(account), str(store)):
            self.assertNotIn(secret, body)
        self.assertEqual(body.count("privacy.scan"), 1)
        self.assertNotIn("openai.responses", body)

    def test_nested_activation_and_db_read(self):
        import psycopg
        dsn = os.getenv("EATLOG_TEST_DATABASE_URL")
        if not dsn or not psycopg.conninfo.conninfo_to_dict(dsn)["dbname"].endswith("_test"):
            self.skipTest("isolated DB only")
        batches = []
        def run(*args):
            with psycopg.connect(dsn) as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self.assertEqual(conn.execute("SELECT %s::text", (PRIVATE,)).fetchone()[0], PRIVATE)
            return {"answer": PRIVATE}
        with dev.instrument(None, lambda _, b: batches.append(b)):
            inner = self.capture(run)
        self.assertEqual(batches, [])
        self.assertEqual(json.dumps(inner).count("db.read"), 1)
        self.assertNotIn(PRIVATE, json.dumps(inner))
