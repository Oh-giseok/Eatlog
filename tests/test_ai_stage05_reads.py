"""Stage 05 READ boundaries; shared services and ownership remain authoritative."""

import unittest
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException

from eatlog_api.domains.ai import agent, read_views, tools
from eatlog_api.domains.ai.customer import extra_reads
from eatlog_api.domains.ai.customer import store_reads as customer_store_reads
from eatlog_api.domains.ai.merchant import membership_reads
from eatlog_api.domains.ai.privacy import ModelBoundary


class CustomerExtraReadTests(unittest.TestCase):
    def test_slot_card_and_model_choose_same_available_alternative(self):
        result = {"status": "ok", "timezone": "Asia/Seoul", "slots": [
            {"scheduled_start": f"2026-12-09T{hour}:00+09:00", "available_table_count": available}
            for hour, available in (("18:00", 1), ("15:00", 0), ("15:06", 2))]}
        card = agent.attach_requested_slot(result, "오후 3시 2명", [])
        facts = agent.model_read_facts("reservation_available_times", card)
        self.assertEqual(card["requested_available_table_count"], 0)
        self.assertEqual(card["slots"][0]["scheduled_start"], "2026-12-09T15:06:00+09:00")
        self.assertEqual(facts["closest_available_slots"][0]["scheduled_start"], card["slots"][0]["scheduled_start"])

    def test_combined_search_excludes_unverified_price_and_local_only_requests(self):
        from eatlog_api.domains.ai import agent
        for message in ('등록된 매장만 보여줘', '1만원 이하 식당 추천', '메뉴 가격 알려줘'):
            self.assertFalse(agent.allow_place_suggestions(message))
        self.assertTrue(agent.allow_place_suggestions('수원 한식 맛집 추천해 줘'))
        self.assertTrue(agent.customer_explicit_external('다른 매장도 찾아줘'))

    def test_store_cards_prioritize_verified_booking_policy(self):
        from eatlog_api.domains.ai import agent
        from fastapi import HTTPException
        ids = [uuid4(), uuid4(), uuid4()]
        rows = [{'id': str(key), 'name': str(index), 'address': '테스트 주소'} for index, key in enumerate(ids)]
        with patch.object(agent, 'load_booking_policy', side_effect=[HTTPException(404), object(), object()]):
            cards = agent.store_cards_from_search({'stores': rows}, {key: {'status': 'ok'} for key in ids})
        self.assertEqual([item['id'] for item in cards], [str(ids[1]), str(ids[2]), str(ids[0])])
        self.assertEqual([item['booking_supported'] for item in cards], [True, True, False])
    def test_region_and_category_reuse_public_discovery_service(self):
        row = SimpleNamespace(model_dump=lambda **_: {"id": str(uuid4()), "name": "공개 식당", "address": "수원"})
        with patch.object(customer_store_reads.discovery, "discover_stores", return_value=[row] * 6) as shared:
            result = tools.execute("discover_public_stores", {"region": "수원", "category": "한식"}, uuid4())
        shared.assert_called_once()
        self.assertEqual(shared.call_args.args[0].region, "수원")
        self.assertEqual(shared.call_args.args[0].category, "한식")
        self.assertEqual(result["shown"], 5)
        self.assertTrue(result["more_results"])

    def test_slots_delegate_to_shared_booking_and_are_only_a_snapshot(self):
        store = uuid4()
        slot = SimpleNamespace(model_dump=lambda **_: {
            "store_id": str(store), "service_date": "2026-12-10", "timezone": "Asia/Seoul",
            "duration_minutes": 90, "slots": [{"scheduled_start": "2026-12-10T19:00:00+09:00", "available_table_count": 2}],
        }, slots=[1])
        with patch.object(extra_reads.reservation_slots, "list_reservation_slots", return_value=slot) as shared:
            result = extra_reads.available_times(store, date(2026, 12, 10), 4)
        shared.assert_called_once_with(store, date(2026, 12, 10), 4)
        self.assertTrue(result["availability_is_snapshot"])
        self.assertEqual(result["party_size"], 4)
        self.assertEqual(result["slots"][0]["available_table_count"], 2)

    def test_unavailable_slots_keep_requested_date_and_party_size(self):
        store = uuid4()
        with patch.object(extra_reads.reservation_slots, "list_reservation_slots", side_effect=HTTPException(409)):
            result = tools.execute("reservation_available_times", {
                "store_id": str(store), "service_date": "2026-12-10", "party_size": 2}, uuid4())
        view = read_views.project_customer("reservation_available_times", result)
        self.assertEqual((view["service_date"], view["party_size"]), ("2026-12-10", 2))

    def test_relative_date_and_prior_empty_slots_are_verified_before_lookup(self):
        store = uuid4()
        now = datetime.now(ZoneInfo("Asia/Seoul")).date()
        history = [{"role": "assistant", "content": "가능 시간 없음", "read_views": [{
            "kind": "reservation_available_times", "store_id": str(store),
            "service_date": (now + timedelta(days=1)).isoformat(), "party_size": 2,
            "slots": [], "status": "no_results"}]}]
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = {"timezone": "Asia/Seoul"}
        manager = MagicMock(); manager.__enter__.return_value = connection
        with patch.object(agent.auth, "connection", return_value=manager):
            wrong = agent.customer_booking_argument_error("reservation_available_times", {
                "store_id": str(store), "service_date": "2025-01-02", "party_size": 2},
                "내일 오후 7시 2명 예약 가능?", [])
            self.assertIn((now + timedelta(days=1)).isoformat(), wrong)
            self.assertIsNone(agent.customer_booking_argument_error("reservation_available_times", {
                "store_id": str(store), "service_date": (now + timedelta(days=1)).isoformat(), "party_size": 2},
                "그 시간 안 되면 다른 시간", history))
            self.assertIsNotNone(agent.customer_booking_argument_error("reservation_available_times", {
                "store_id": str(store), "service_date": (now + timedelta(days=1)).isoformat(), "party_size": 1},
                "그 시간 안 되면 다른 시간", history))
            self.assertIsNone(agent.customer_booking_argument_error("reservation_available_times", {
                "store_id": str(store), "service_date": "2025-01-02", "party_size": 2},
                "2025-01-02 기록을 조회해줘", []))
        next_friday = now - timedelta(days=now.weekday()) + timedelta(weeks=1, days=4)
        self.assertEqual(agent.customer_relative_date('다음 주 금요일', 'Asia/Seoul'), next_friday)
        self.assertIsNone(agent.customer_relative_date('다음 주', 'Asia/Seoul'))

    def test_price_tool_selection_and_inclusive_boundary_wording(self):
        self.assertTrue(agent.customer_search_card_requested("순대국집 찾아줘"))
        self.assertFalse(agent.customer_search_card_requested("순대국 매장 메뉴랑 가격 알려줘"))
        self.assertIsNone(agent.customer_price_argument_error("search_public_menus_by_price",
            {"max_price": 10000, "inclusive": True}, "1만원 이하 메뉴 있는 식당 찾아줘"))
        self.assertIsNotNone(agent.customer_price_argument_error("search_public_menus_by_price",
            {"max_price": 10000, "inclusive": False}, "1만원 이하 메뉴 있는 식당 찾아줘"))

    def test_changing_only_party_size_keeps_verified_store_date_and_requested_time(self):
        first, second = str(uuid4()), str(uuid4())
        now = datetime.now(ZoneInfo('Asia/Seoul')).date()
        day = now.isoformat()
        original = {'role': 'assistant', 'content': '가능 시간을 확인했습니다.', 'read_views': [{
            'kind': 'reservation_available_times', 'store_id': first,
            'service_date': day, 'party_size': 2, 'requested_time': '15:00'}]}
        changed_party = {'role': 'assistant', 'content': '4명 기준입니다.', 'read_views': [{
            'kind': 'reservation_available_times', 'store_id': first,
            'service_date': day, 'party_size': 4}]}
        history = [original, changed_party]
        self.assertEqual(agent.customer_read_context(history), {
            'store_id': first, 'service_date': day, 'party_size': 4, 'requested_time': '15:00'})
        conn = MagicMock(); conn.execute.return_value.fetchone.return_value = {'timezone': 'Asia/Seoul'}
        manager = MagicMock(); manager.__enter__.return_value = conn
        with patch.object(agent.auth, 'connection', return_value=manager):
            self.assertIsNone(agent.customer_booking_argument_error('reservation_available_times', {
                'store_id': first, 'service_date': day, 'party_size': 4}, '인원은 4명으로', history))
            self.assertIsNotNone(agent.customer_booking_argument_error('reservation_available_times', {
                'store_id': first, 'service_date': '2025-01-02', 'party_size': 4}, '인원은 4명으로', history))
        self.assertEqual(agent.attach_requested_slot({'status': 'ok', 'timezone': 'Asia/Seoul',
            'slots': [{'scheduled_start': f'{day}T15:00:00+09:00', 'available_table_count': 1}]},
            '인원은 4명으로', history)['requested_time'], '15:00')
        newer_store = {'role': 'assistant', 'content': '다른 매장', 'read_views': [{
            'kind': 'get_public_store_detail', 'store': {'id': second}}]}
        self.assertEqual(agent.customer_read_context([original, newer_store]), {'store_id': second})

    def test_requested_reservation_hour_uses_store_local_slot(self):
        self.assertEqual(agent.customer_requested_time('내일 오후 7시'), '19:00')
        self.assertEqual(agent.customer_requested_time('내일 19시 30분'), '19:30')
        result = agent.attach_requested_slot({"status": "ok", "timezone": "Asia/Seoul", "slots": [
            {"scheduled_start": "2026-12-10T10:00:00+00:00", "available_table_count": 2},
            {"scheduled_start": "2026-12-10T11:00:00+00:00", "available_table_count": 3},
        ]}, '내일 오후 7시 2명 예약 가능?', [])
        self.assertEqual((result['requested_time'], result['requested_available_table_count']), ('19:00', 2))
        self.assertEqual(agent.attach_requested_slot({"status": "no_results", "timezone": "Asia/Seoul", "slots": []},
            '내일 오후 7시', [])['requested_available_table_count'], 0)

    def test_public_policy_and_review_reads_preserve_store_reference(self):
        store = str(uuid4())
        for kind in ('public_booking_policy', 'public_waitlist_policy', 'public_store_reviews'):
            history = [{'role': 'assistant', 'content': '조회 결과', 'read_views': [
                {'kind': kind, 'store_id': store, 'status': 'no_results'}]}]
            self.assertEqual(agent.customer_read_context(history)['store_id'], store)

    def test_public_policy_is_read_from_existing_customer_service(self):
        store = uuid4()
        policy = SimpleNamespace(model_dump=lambda **_: {"reservation_duration_minutes": 90,
            "reservation_interval_minutes": 30, "reservation_grace_minutes": 10,
            "waitlist_call_grace_minutes": 5})
        with patch.object(extra_reads.reservation_reads, "load_booking_policy", return_value=policy) as shared:
            result = tools.execute("public_booking_policy", {"store_id": str(store)}, uuid4())
        shared.assert_called_once_with(store)
        self.assertEqual(result["reservation_duration_minutes"], 90)
        self.assertEqual(result["reservation_grace_minutes"], 10)
        self.assertNotIn("waitlist_call_grace_minutes", result)

    def test_waitlist_policy_uses_effective_shared_policy_without_invented_hours(self):
        store = uuid4(); policy = uuid4()
        conn = MagicMock()
        conn.execute.return_value.fetchone.side_effect = [{"name":"순대국"}, {
            "waitlist_enabled": True, "waitlist_call_grace_minutes": 5}]
        manager = MagicMock(); manager.__enter__.return_value = conn
        with patch.object(extra_reads.auth, "connection", return_value=manager), \
             patch.object(extra_reads.booking_schedule, "active_policy_id", return_value=policy) as shared:
            result = tools.execute("public_waitlist_policy", {"store_id": str(store)}, uuid4())
        shared.assert_called_once_with(conn, store)
        self.assertEqual(result["intake_status"], "unknown")
        self.assertNotIn("waitlist_enabled", result)
        self.assertNotIn("minutes_to_arrive_after_call", result)
        account = uuid4()
        with patch.object(extra_reads, "public_waitlist_policy", return_value={
            "status":"ok", "waitlist_enabled":True, "waitlist_call_grace_minutes":5
        }), patch.object(extra_reads.waitlist_eligibility, "get_waitlist_eligibility", return_value=SimpleNamespace(reason="AVAILABLE")) as eligibility:
            called = tools.execute("public_waitlist_policy", {"store_id": str(store), "party_size": 3, "after_call": True}, account)
            self.assertEqual(eligibility.call_args.args[:2], (store, 3))
            self.assertEqual(eligibility.call_args.args[3], {"id": account})
            eligibility.return_value = SimpleNamespace(reason="ALREADY_WAITING")
            duplicate = tools.execute("public_waitlist_policy", {"store_id": str(store), "party_size": 3}, account)
            self.assertTrue(duplicate["own_waitlist_already_active"])
            self.assertEqual(duplicate["intake_status"], "unavailable_now")
        self.assertEqual(called, {"status":"ok", "intake_status":"available_now", "party_size":3, "minutes_to_arrive_after_call":5})
        self.assertNotIn("reception_hours", result)

    def test_notification_uses_authenticated_account_and_exact_unread_count(self):
        account = uuid4()
        with patch.object(extra_reads.notifications, "list_notifications", return_value={
            "notifications": [{"id": uuid4(), "store_name": "식당", "source_id": uuid4(),
                               "event_type": "waitlist_called", "created_at": datetime.now(timezone.utc)}],
            "unread_count": 7,
        }) as shared:
            result = tools.execute("my_notifications", {}, account)
        shared.assert_called_once_with({"id": account}, limit=50)
        self.assertEqual(result["unread_count"], 7)
        self.assertNotIn("source_id", result["notifications"][0])

    def test_complaint_detail_does_not_turn_other_account_404_into_disclosure(self):
        account, record = uuid4(), uuid4()
        with patch.object(extra_reads.complaints, "get_my_complaint", side_effect=HTTPException(404)) as shared:
            result = tools.execute("my_complaint_detail", {"record_id": str(record)}, account)
        shared.assert_called_once_with(record, {"id": account})
        self.assertEqual(result["status"], "not_found")

    def test_public_reviews_keep_model_body_minimized_but_ui_projection(self):
        store = uuid4()
        with patch.object(extra_reads.reviews, "public_reviews", return_value=[{
            "id": uuid4(), "rating": 5, "body": "공개 리뷰", "store_reply": {"body": "공개 답변"},
        }]):
            result = tools.execute("public_store_reviews", {"store_id": str(store)}, uuid4())
        view = read_views.project_customer("public_store_reviews", result)
        self.assertEqual(view["reviews"][0]["body"], "공개 리뷰")
        minimized = ModelBoundary().minimize(result)
        self.assertNotIn("body", minimized["reviews"][0])
        self.assertNotIn("body", minimized["reviews"][0]["store_reply"])

    def test_external_places_cannot_be_presented_as_eatlog_bookable(self):
        place = SimpleNamespace(model_dump=lambda **_: {"source": "kakao", "id": "x", "name": "외부 식당"})
        with patch.object(extra_reads.kakao_places, "search_kakao_places", return_value=([place], False)):
            result = tools.execute("search_external_places", {"query": "수원 국밥"}, uuid4())
        self.assertFalse(result["eatlog_booking_available"])
        self.assertEqual(result["places"][0]["source"], "kakao")


class MerchantMembershipReadTests(unittest.TestCase):
    def test_member_must_be_explicitly_linked_and_authorized(self):
        account, store, customer = uuid4(), uuid4(), uuid4()
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = None
        manager = MagicMock()
        manager.__enter__.return_value = connection
        manager.__exit__.return_value = False
        connection.transaction.return_value = manager
        with patch.object(membership_reads.auth, "connection", return_value=manager), \
             patch.object(membership_reads, "authorize") as authorize, \
             patch.object(membership_reads.store_memberships, "public_member") as detail:
            result = membership_reads.selected_customer_membership(account, store, customer)
        authorize.assert_called_once_with(connection, account, store, "crm.customers.read")
        self.assertEqual(result["status"], "not_found")
        detail.assert_not_called()

    def test_membership_tool_requires_selected_customer_and_store_scope(self):
        self.assertEqual(tools.MERCHANT_SPECS["store_selected_customer_membership"]["permissions"],
                         ("crm.customers.read",))
        self.assertEqual(read_views.project("store_selected_customer_membership", {"status": "not_found"}),
                         {"kind": "store_selected_customer_membership", "status": "not_found"})


if __name__ == "__main__":
    unittest.main()
