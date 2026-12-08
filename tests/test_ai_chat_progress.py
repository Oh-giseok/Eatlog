import unittest
from unittest.mock import patch
from uuid import uuid4

from eatlog_api import auth
from eatlog_api.domains.ai import agent, progress, sessions
from eatlog_api.domains.ai.customer import store_reads as ai_store_reads
from eatlog_api.domains.discovery import store_reads as discovery


class ChatProgressTests(unittest.TestCase):
    def test_stream_reports_only_actual_tool_events_and_result(self):
        sid = uuid4()

        def send(_sid, _data, _account):
            progress.emit("my_reservations", "started")
            progress.emit("my_reservations", "completed")
            progress.emit("unknown_internal_tool", "started")
            return {"answer": "확인했습니다.", "session_id": str(sid), "store_cards": []}

        with patch.object(sessions, "send_message", side_effect=send), \
                patch.object(sessions, "StreamingResponse", side_effect=lambda stream, **kwargs: stream):
            text = ''.join(sessions.stream_message(sid, sessions.NewMessage(
                request_key=uuid4(), message="내 예약을 알려주세요"), {"id": uuid4()}))
        self.assertEqual(text.count("event: progress"), 2)
        self.assertIn("event: result", text)
        self.assertNotIn("unknown_internal_tool", text)

    def test_public_search_terms_use_address_and_menu_without_private_stores(self):
        class Connection:
            def execute(self, query, params):
                self.query = query
                self.params = params
                return self

            def fetchall(self):
                return [{"id": uuid4(), "name": "공개 매장", "address": "수원"}]

        class Context:
            def __init__(self, connection): self.connection = connection
            def __enter__(self): return self.connection
            def __exit__(self, *_): return False

        connection = Connection()
        with patch.object(auth, "connection", return_value=Context(connection)):
            found = discovery.search_stores_terms(["수원", "파스타"])
        self.assertEqual(len(found), 1)
        self.assertEqual(connection.params, (["수원", "파스타"],))
        self.assertIn("s.is_published", connection.query)
        self.assertIn("m.is_active", connection.query)

    def test_customer_combined_query_uses_all_terms(self):
        with patch.object(ai_store_reads.discovery, "search_stores_terms", return_value=[]) as lookup:
            result = ai_store_reads.search_public_stores("수원 파스타 맛집")
        lookup.assert_called_once_with(["수원", "파스타"])
        self.assertEqual(result["status"], "no_results")

    def test_store_card_uses_public_detail_without_making_up_photo(self):
        store_id = uuid4()
        with patch.object(agent.customer_store_reads, "get_public_store_detail", return_value={
            "status": "ok", "menu": [{"name": "파스타", "price": "12000", "currency": "KRW"}],
        }):
            cards = agent.store_cards_from_search({"stores": [{"id": str(store_id), "name": "매장", "address": "수원"}]})
        self.assertEqual(cards[0]["menu"][0]["name"], "파스타")
        self.assertIsNone(cards[0]["image_url"])


if __name__ == "__main__":
    unittest.main()
