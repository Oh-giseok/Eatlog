"""Offline graph contracts. No provider keys, DB, or live HTTP."""
import asyncio
import unittest
from unittest.mock import Mock

from fastapi import HTTPException

from eatlog_api.domains.ai import role_agents, turn_graph


class GraphContracts(unittest.TestCase):
    def test_correction_cannot_target_a_different_tool_even_if_offered(self):
        send = Mock()
        body = {"model": "mock", "input": [], "tools": [{"name": "write"}]}
        with self.assertRaises(role_agents.UnexpectedTool):
            asyncio.run(role_agents.request("plan", body, send, Mock(), correction="write"))
        send.assert_not_called()

    def test_correction_is_only_one_requested_planning_call(self):
        tool = "evaluate_business_decision"
        body = {"model":"mock","input":[],"tools":[{"name":tool}]}
        plan = {"type":"function_call","name":tool}
        for calls in ([], [plan, plan], [plan, {"type":"message"}], [plan, {"type":"web_search_call"}],
                      [plan, dict(plan, name="write")], [dict(plan, name="read")]):
            send = Mock(return_value={"status":"completed","output":calls})
            validate = Mock()
            with self.assertRaises(role_agents.UnexpectedTool):
                asyncio.run(role_agents.request("plan",body,send,validate,correction=tool))
            validate.assert_not_called()
            send.assert_called_once()

    def test_correction_question_cannot_be_mixed_with_an_action(self):
        from eatlog_api.domains.ai.business_decision import TOOL
        payload = {"model":"mock", "input":[], "tools":[{"name":TOOL}, {"name":"write"}]}
        message = {"type":"message","content":[{"type":"output_text","text":'{"question":"어느 기간인가요?"}'}]}
        for allow, output in [(False, [message]), (True, [message, message]),
                              (True, [message, {"type":"function_call","name":TOOL}]),
                              (True, [{"type":"function_call","name":"write"}])]:
            body = role_agents.correction_request(payload, "", allow_question=allow)
            self.assertEqual(body["tools"], [{"name":TOOL}])
            send = Mock(return_value={"status":"completed","output":output})
            with self.assertRaises(role_agents.UnexpectedTool):
                asyncio.run(role_agents.request("plan", body, send, Mock(), correction=TOOL))

    def test_schema_correction_leaves_a_final_round_and_time(self):
        from pydantic import ValidationError
        from eatlog_api.domains.ai.business_decision import DecisionPlan
        with self.assertRaises(ValidationError) as error:
            DecisionPlan.model_validate({})
        limits = dict(iteration=0, rounds=3, batch_size=1, remaining_tools=2,
                      remaining_seconds=12, reserve=10)
        self.assertTrue(role_agents.can_correct_plan(error.exception, **limits))
        after_expansion = dict(limits, iteration=1, rounds=4)
        self.assertTrue(role_agents.can_correct_plan(error.exception, **after_expansion))
        self.assertFalse(role_agents.can_correct_plan(error.exception, **after_expansion, correcting=True))
        for key, value in (("iteration",1),("rounds",2),("batch_size",2),
                           ("remaining_tools",1),("remaining_seconds",11)):
            self.assertFalse(role_agents.can_correct_plan(error.exception, **{**limits,key:value}))
        self.assertFalse(role_agents.can_correct_plan(ValueError(), **limits))

    def test_invalid_economic_envelope_cannot_seed_alternatives(self):
        import json
        from eatlog_api.domains.ai import agent, business_decision
        snapshot = {"alternatives_as_hypotheses":[]}
        empty = {key: values[0] for key, values in business_decision.APPRAISAL.items()}
        for raw in (dict(empty,option=0,alternatives=[]),
                    {"option":1,"alternatives":[{}]}, {"option":True,"alternatives":[{}]},
                    {"option":2,"alternatives":[{}]}, {"option":0,"alternatives":"invalid"}):
            output = [{"type":"message","content":[{"type":"output_text","text":json.dumps(raw)}]}]
            self.assertIsNone(agent._read_appraisal(output,snapshot))

    def test_analysis_critique_once_then_publish(self):
        steps = []
        def follow(name, *targets):
            choices = iter(targets)
            def run(*args):
                steps.append(name)
                return next(choices)
            return run

        async def model(role):
            steps.append(role)
            return "prepare" if role == "economics" else "validate"

        result = turn_graph.run(
            3, classify=follow("classify", "prepare"),
            prepare=follow("prepare", "compose", "compose", "critique"),
            compose=follow("compose", "plan", "economics", "synthesize"),
            plan=model, economics=model, synthesize=model,
            validate=follow("validate", "authorize", "publish"),
            authorize=follow("authorize", "analysis_plan"),
            analysis_plan=follow("analysis_plan", "research"),
            research=follow("research", "prepare"),
            critique=follow("critique", "compose"),
            publish=follow("publish", {"answer": "ok"}),
        )
        self.assertEqual(result, {"answer": "ok"})
        self.assertEqual(steps, ["classify", "prepare", "compose", "plan", "validate",
                                 "authorize", "analysis_plan", "research", "prepare", "compose",
                                 "economics", "prepare", "critique", "compose", "synthesize",
                                 "validate", "publish"])

    def test_budget_exhaustion_stops_before_next_attempt(self):
        prepare = Mock(return_value="compose")
        with self.assertRaises(HTTPException) as exc:
            turn_graph.run(1, classify=lambda: "prepare", prepare=prepare, compose=lambda: "prepare")
        self.assertEqual(exc.exception.detail["code"], "AI_TOOL_LIMIT")
        prepare.assert_called_once_with(0)

    def test_agent_cannot_issue_actions_outside_planning(self):
        for role in ("economics", "synthesize", "report", "report_title"):
            with self.subTest(role=role):
                response = {"status":"completed","output":[{"type":"function_call","name":"write"}]}
                send = Mock(return_value=response)
                validate = Mock()
                body = {"model":"mock","input":[]}
                with self.assertRaises(ValueError):
                    asyncio.run(role_agents.request(role, body, send, validate))
                send.assert_called_once_with(body)
                validate.assert_not_called()
                with self.assertRaises(ValueError):
                    asyncio.run(role_agents.request(role, {**body, "tools":[{"name":"write"}]}, send, validate))
                self.assertEqual(send.call_count, 1)

    def test_mixed_tools_are_consumed_by_the_assigned_role_only(self):
        batch = turn_graph.ToolBatch("search", "preview", frozenset({"save"}))
        calls = [{"name": name, "call_id": str(i)}
                 for i, name in enumerate(["sales", "search", "preview"])]
        batch.register(calls)
        self.assertEqual(batch.route(calls), "reads")
        with self.assertRaises(ValueError):
            batch.take("preview")
        for role, call in zip(("reads", "research", "preview"), calls):
            self.assertEqual(batch.next_role(), role)
            self.assertEqual(batch.take(role), call)
        self.assertEqual(batch.next_role(), "prepare")
        with self.assertRaises(ValueError):
            batch.register(calls)

    def test_graph_stops_a_stuck_tool_loop(self):
        reads = Mock(return_value="reads")
        async def model(role):
            return "validate"
        with self.assertRaises(HTTPException):
            turn_graph.run(2, classify=lambda: "prepare", prepare=lambda i: "compose",
                           compose=lambda: "plan", plan=model, validate=lambda: "authorize",
                           authorize=lambda: "reads", reads=reads)
        self.assertEqual(reads.call_count, 4)

    def test_planner_preserves_minimized_request_and_fails_without_retry(self):
        body = {"model": "mock", "input": [{"role":"user","content":"문의"}],
                "instructions":"읽기 전용", "tools":[{"name":"sales"}]}
        send = Mock(return_value={"status":"incomplete"})
        with self.assertRaises(ValueError):
            asyncio.run(role_agents.request("plan", body, send, Mock()))
        send.assert_called_once_with(body)
