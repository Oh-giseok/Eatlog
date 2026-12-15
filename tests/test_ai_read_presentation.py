import unittest

from eatlog_api.domains.ai import agent, presentation


class ReadPresentationTests(unittest.TestCase):
    def test_waitlist_answer_distinguishes_intake_from_execution(self):
        for source, expected in [
            ({"status": "ok", "intake_status": "available_now"}, "available_now"),
            ({"status": "ok", "intake_status": "unavailable_now"}, "unavailable_now"),
            ({"status": "ok", "intake_status": "unknown"}, "unknown"),
            ({"status": "ok", "intake_status": "unsupported"}, "unsupported"),
            ({"status": "unavailable"}, "unknown"),
            ({"status": "error"}, "lookup_failed"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(agent.model_read_facts("public_waitlist_policy", {**source, "party_size": 3}),
                                 {"party_size": 3, "intake_status": expected, "ai_can_submit": False})

    def test_walk_in_uses_confirmed_guidance_and_live_party_context(self):
        from uuid import uuid4
        store = str(uuid4())
        prior = agent.customer_read_context([{"role": "assistant", "read_views": [
            {"kind": "public_waitlist_policy", "store_id": store, "party_size": 2}]}])
        for message, target, size in [
            ("왜 불가능해?", store, 2), ("바로 입장할 수 있어?", store, 2),
            ("네 명은 가능해?", store, 4), ("왕큰순대국집 웨이팅", str(uuid4()), None),
            ("2명 아니면 4명", store, None),
        ]:
            with self.subTest(message=message):
                self.assertEqual(agent.waitlist_party_size(message, target, prior), size)
        facts = agent.model_read_facts("public_waitlist_policy", {
            "status": "ok", "party_size": 2, "intake_status": "walk_in_now",
            "guidance": "웨이팅 없이 바로 입장하실 수 있어요."})
        self.assertEqual(facts["intake_status"], "walk_in_now")
        self.assertIn("바로 입장", facts["guidance"])
        self.assertFalse(facts["ai_can_submit"])

    def test_background_store_lookup_preserved_only_for_session_context(self):
        eligibility = {"kind": "public_waitlist_policy", "party_size": 3, "eligible_now": True}
        stored = {"answer": "3명 접수가 가능합니다.", "read_views": [
            {"kind": "get_public_store_detail"}, eligibility, {"kind": "place_search"}],
            "store_cards": [{"name": "테스트"}], "_display_tools": ["public_waitlist_policy"]}
        visible = presentation.visible(stored)
        self.assertEqual(visible["read_views"], [])
        self.assertEqual(presentation.visible({"read_views": [eligibility]})["read_views"], [])
        self.assertEqual(visible["store_cards"], [])
        self.assertNotIn("_display_tools", visible)
        self.assertEqual(len(stored["read_views"]), 3)
        self.assertEqual(len(stored["store_cards"]), 1)

    def test_multiple_requested_reports_and_required_selection(self):
        views = [{"kind": "store_visit_comparison"}, {"kind": "store_daily_report"},
                 {"kind": "store_customer_name_candidates", "candidates": [{"customer_ref": "test"}]},
                 {"kind": "get_own_store_operations"}]
        self.assertEqual(presentation.visible({"read_views": views, "_display_tools": [
            "store_daily_report", "store_visit_comparison"]})["read_views"], views[:3])

    def test_older_turn_and_search_pagination_survive(self):
        stored = {"read_views": [{"kind": "place_search"}], "store_cards": [{"id": "test"}]}
        self.assertEqual(presentation.visible(stored), stored)
        self.assertEqual(presentation.visible({**stored, "_display_tools": ["discover_public_stores"]}), stored)
