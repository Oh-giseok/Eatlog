import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from eatlog_api.domains.ai import agent, harness, workflow, write_preview
from eatlog_api.domains.ai.customer import routing


def route(message, last=None, previous=None):
    return routing.plan(message, last or {}, previous or {}, None, None, workflow.intent(message))


class CustomerRoutingTests(unittest.TestCase):
    def test_inventory_and_unknown(self):
        names = {t["name"] for t in harness.definitions("customer", include_navigation=False)}
        self.assertEqual(route("좀 더 자세히").tools(), names)
        self.assertFalse(route("취소해줘").actions)
        self.assertFalse(route("안녕하세요!").tools())
        self.assertFalse(route("내 예약 취소 방법 알려줘").actions)
        self.assertFalse(route("리뷰 작성하고 싶어").actions)

    def test_scope(self):
        for question, needed in [
            ("지난번 갔던 식당 예약하려고 해", {"my_visits", "reservation_available_times"}),
            ("예약 안 되면 대기 걸 수 있어?", {"reservation_available_times", "public_waitlist_policy"}),
            ("1만원 이하 내일 예약 가능한 곳", {"search_public_menus_by_price", "reservation_available_times"}),
            ("내가 쓴 리뷰를 보여줘", {"my_reviews"}),
            ("관심 매장 이벤트", {"my_store_campaigns"}),
            ("답변이 왔어?", {"my_complaint_detail", "my_reviews"}),
        ]:
            self.assertLessEqual(needed, route(question).tools(), question)
        last = {"read_views": [{"kind": "my_complaint_list"}]}
        self.assertIn("my_complaint_detail", route("매장에서 답변이 왔어?", last).tools())
        self.assertNotIn("my_reviews", route("매장에서 답변이 왔어?", last).tools())
        self.assertNotIn("my_complaint_detail", route("포인트 알려줘", last).tools())

    def test_scoped_preview_contract(self):
        for message, action in [
            ("웨이팅해줘", "submit_waitlist"), ("웨이팅하게", "submit_waitlist"),
            ("3명 웨이팅 신청해 줘", "submit_waitlist"),
            ("두 명 예약해 줘", "create_reservation"), ("예약 취소해줘", "cancel_reservation"),
            ("예약 변경해줘", "change_reservation"), ("대기 신청해줘", "submit_waitlist"),
            ("웨이팅 취소해 줘", "cancel_waitlist"), ("알림 읽음 처리해 줘", "read_notification"),
            ("문의하고 싶어", "submit_inquiry"), ("리뷰 수정해 줘", "edit_review"),
            ("리뷰 삭제해 줘", "delete_review"),
        ]:
            actions = route(message).actions
            self.assertEqual(actions, {action}, message)
            schema = write_preview.definition("customer", include_records=True, actions=actions)["parameters"]
            request = schema["properties"]["request"]
            self.assertEqual(list(request["discriminator"]["mapping"]), [action])
            self.assertEqual(len(request["oneOf"]), 1)
            import re
            self.assertEqual(set(re.findall(r"#/\$defs/([\w.-]+)", json.dumps(schema))), set(schema["$defs"]))
        self.assertEqual(route("별 세 개로", previous={"action":"edit_review", "missing":["rating"]}).actions,
                         {"edit_review"})

    def test_waitlist_information_does_not_request_submission(self):
        for text in ("웨이팅 가능해?", "3명", "웨이팅 방법 알려줘", "웨이팅하지 마", "웨이팅 현황 확인해줘"):
            self.assertNotIn("submit_waitlist", route(text).actions)

    def test_single_call_notification_total(self):
        account = uuid4()
        def model(*args, **kwargs):
            body = kwargs["json"]
            self.assertEqual([t["name"] for t in body["tools"]], ["my_notifications"])
            self.assertNotIn("create_campaign", body["instructions"])
            return httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
                                  json={"status":"completed", "output":[{"type":"function_call",
                                        "name":"my_notifications", "arguments":"{}", "call_id":"n"}]})
        with write_preview.preview_scope(uuid4(), account, "customer", None), \
                patch.object(agent, "config", return_value=("local", "gpt-6-luna")), \
                patch.object(agent.httpx, "Client") as client, \
                patch.object(harness, "dispatch", return_value={"status":"ok", "unread_count":7, "notifications":[]}):
            post = client.return_value.__enter__.return_value.post
            post.side_effect = model
            result = agent.respond("읽지 않은 알림 몇 개야?", [], "customer", account)
            self.assertIn("7건", result["answer"])
            self.assertEqual(post.call_count, 1)
            self.assertIsNone(route("알림").unread_answer("오늘 안 읽은 알림 몇 개야?", {}, {"status":"ok","unread_count":7}))

    def test_requested_preview_reaches_service_once(self):
        account = uuid4()
        request = {"action":"delete_review", "review_id":str(uuid4())}
        with write_preview.preview_scope(uuid4(), account, "customer", None), \
                patch.object(agent, "config", return_value=("local", "gpt-6-luna")), \
                patch.object(agent.httpx, "Client") as client, \
                patch.object(write_preview, "prepare_preview", return_value={"action":"delete_review"}) as preview:
            post = client.return_value.__enter__.return_value.post
            post.return_value = httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
                json={"status":"completed", "output":[{"type":"function_call","name":write_preview.TOOL_NAME,
                      "arguments":json.dumps({"request":request}), "call_id":"preview"}]})
            result = agent.respond("리뷰 삭제해 줘", [], "customer", account)
            self.assertEqual(result["confirmations"], [{"action":"delete_review"}])
            preview.assert_called_once_with(account, "customer", None, {"request":request})
            post.assert_called_once()

    def test_unoffered_calls_never_dispatch(self):
        account = uuid4()
        def response(item):
            return httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
                                  json={"status":"completed", "output":[item]})

        for message, name in [("내 쿠폰", "store_pos_report"), ("내 포인트", "unknown_tool"),
                              ("내 예약 몇 시야?", write_preview.TOOL_NAME),
                              ("내 리뷰를 삭제해 줘", write_preview.TOOL_NAME)]:
            with self.subTest(message=message), write_preview.preview_scope(uuid4(), account, "customer", None), \
                    patch.object(agent, "config", return_value=("local", "gpt-6-luna")), \
                    patch.object(agent.httpx, "Client") as client, patch.object(harness, "dispatch") as dispatch, \
                    patch.object(write_preview, "prepare_preview") as preview:
                post = client.return_value.__enter__.return_value.post
                post.side_effect = [
                    response({"type":"function_call", "name":name, "call_id":"blocked",
                              "arguments":json.dumps({"request":{"action":"cancel_reservation"}})}),
                    response({"type":"message","content":[{"type":"output_text","text":"대상을 확인해 주세요."}]}),
                ]
                result = agent.respond(message, [], "customer", account)
                self.assertFalse(result["confirmations"])
                dispatch.assert_not_called()
                preview.assert_not_called()
                output = post.call_args.kwargs["json"]["input"][-1]
                self.assertEqual(output["call_id"], "blocked")
                self.assertEqual(json.loads(output["output"])["status"], "error")
