"""Store and account isolation for CRM AI conversation categories."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from eatlog_api import auth
from eatlog_api.main import app


class CrmAiConversationCategoriesTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
        if not self.dsn or not psycopg.conninfo.conninfo_to_dict(self.dsn).get("dbname", "").endswith("_test"):
            self.skipTest("Dedicated *_test database required")
        self.owner, self.other = uuid4(), uuid4()
        self.store, self.other_store = uuid4(), uuid4()
        self.tokens = {self.owner: uuid4().hex, self.other: uuid4().hex}
        with psycopg.connect(self.dsn) as conn:
            for account_id, token in self.tokens.items():
                conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','AI folder test')", (account_id,))
                conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
                             (auth.digest(token), account_id, datetime.now(UTC) + timedelta(hours=1)))
            for store_id, owner in ((self.store, self.owner), (self.other_store, self.other)):
                conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'AI folder store','Test','Asia/Seoul','active')", (store_id,))
                conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
                             (uuid4(), store_id, owner))
            conn.execute("""INSERT INTO store_staff(id,store_id,account_id,role_code,status,permissions)
                            VALUES (%s,%s,%s,'manager','active','{"reports.read":true}')""",
                         (uuid4(), self.store, self.other))

    def client(self, account_id):
        client = TestClient(app)
        client.cookies.set(auth.COOKIE, self.tokens[account_id])
        return client

    def test_expired_conversation_has_card_without_readable_messages(self):
        session_id, turn_id = uuid4(), uuid4()
        created = datetime.now(UTC) - timedelta(days=31)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""INSERT INTO ai_sessions(id,account_id,request_key,mode,store_id,created_at,expires_at)
                            VALUES (%s,%s,%s,'merchant',%s,%s,%s)""",
                         (session_id, self.owner, uuid4(), self.store, created, created + timedelta(days=30)))
            conn.execute("""INSERT INTO ai_turns(id,session_id,request_key,request_digest,status,response_json,completed_at)
                            VALUES (%s,%s,%s,%s,'completed','{}',now())""",
                         (turn_id, session_id, uuid4(), "b" * 64))
            conn.execute("""INSERT INTO ai_messages(id,session_id,turn_id,sequence,role,content)
                            VALUES (%s,%s,%s,1,'user','이전 매출 질문')""",
                         (uuid4(), session_id, turn_id))
        owner = self.client(self.owner)
        base = f"/stores/{self.store}/crm/ai-conversations"
        rows = owner.get(f"{base}/records").json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], str(session_id))
        self.assertFalse(rows[0]["conversation_available"])
        self.assertNotIn("이전 매출 질문", str(rows))
        self.assertEqual(owner.get(f"/ai/sessions/{session_id}/messages").status_code, 404)

    def test_store_owner_creates_categories_and_members_file_own_conversations(self):
        owner, other = self.client(self.owner), self.client(self.other)
        made = owner.post("/ai/sessions", json={"request_key": str(uuid4()), "mode": "merchant", "store_id": str(self.store)})
        self.assertEqual(made.status_code, 201, made.text)
        session_id = made.json()["id"]
        with psycopg.connect(self.dsn) as conn:
            turn_id = uuid4()
            conn.execute("""INSERT INTO ai_turns(id,session_id,request_key,request_digest,status,response_json,completed_at)
                            VALUES (%s,%s,%s,%s,'completed','{}',now())""",
                         (turn_id, session_id, uuid4(), "a" * 64))
            conn.execute("""INSERT INTO ai_messages(id,session_id,turn_id,sequence,role,content)
                            VALUES (%s,%s,%s,1,'user','매출 분석을 해줘')""",
                         (uuid4(), session_id, turn_id))
        base = f"/stores/{self.store}/crm/ai-conversations"
        route = f"{base}/{session_id}/category"
        self.assertEqual(owner.get(f"{base}/categories").json(), [])
        self.assertEqual(owner.get(f"{base}/folders").json(), [])
        first = owner.post(f"{base}/folders", json={"name": " 매출 분석 "})
        self.assertEqual(first.status_code, 201, first.text)
        folder_id = first.json()["id"]
        self.assertEqual(first.json()["name"], "매출 분석")
        self.assertEqual(owner.post(f"{base}/folders", json={"name": "매출 분석"}).status_code, 409)
        self.assertEqual(owner.post(f"{base}/folders", json={"name": "  "}).status_code, 422)
        self.assertEqual(other.post(f"{base}/folders", json={"name": "직원 임의"}).status_code, 403)
        renamed = owner.patch(f"{base}/folders/{folder_id}", json={"name": "점심 매출"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["name"], "점심 매출")
        second = owner.post(f"{base}/folders", json={"name": "고객 응대"})
        second_id = second.json()["id"]
        self.assertEqual(owner.patch(f"{base}/folders/{folder_id}", json={"name": "고객 응대"}).status_code, 409)
        self.assertEqual(owner.put(route, json={"category_id": folder_id}).json()["category_id"], folder_id)
        self.assertEqual(owner.put(route, json={"category_id": second_id}).json()["category_id"], second_id)
        self.assertEqual(owner.get(f"{base}/categories").json()[0]["session_id"], session_id)
        self.assertEqual(other.get(f"{base}/categories").json(), [])
        self.assertEqual(other.get(f"{base}/folders").json()[0]["id"] in (folder_id, second_id), True)
        self.assertEqual(other.put(route, json={"category_id": folder_id}).status_code, 404)
        self.assertEqual(other.put(f"/stores/{self.other_store}/crm/ai-conversations/{session_id}/category",
                                   json={"category_id": folder_id}).status_code, 404)
        other_folder = other.post(f"/stores/{self.other_store}/crm/ai-conversations/folders", json={"name": "타 매장 폴더"})
        self.assertEqual(other_folder.status_code, 201, other_folder.text)
        self.assertEqual(owner.put(route, json={"category_id": other_folder.json()["id"]}).status_code, 404)
        self.assertEqual(owner.put(route, json={"category_id": str(uuid4())}).status_code, 404)
        self.assertEqual(owner.delete(route).status_code, 204)
        self.assertEqual(owner.get(f"{base}/categories").json(), [])
        self.assertEqual(owner.put(route, json={"category_id": second_id}).status_code, 200)
        self.assertEqual(owner.delete(f"{base}/folders/{second_id}").status_code, 204)
        self.assertEqual(owner.get(f"{base}/categories").json(), [])
        self.assertEqual(owner.get(f"/ai/sessions/{session_id}/messages").status_code, 200)
        self.assertEqual(owner.put(route, json={"category_id": folder_id}).status_code, 200)
        self.assertEqual(owner.delete(f"/ai/sessions/{session_id}").status_code, 204)
        self.assertEqual(owner.get(f"{base}/categories").json()[0]["category_id"], folder_id)
        self.assertEqual(owner.get(f"{base}/folders").json()[0]["id"], folder_id)
        record = owner.get(f"{base}/records").json()[0]
        self.assertEqual(record["id"], session_id)
        self.assertFalse(record["conversation_available"])
        self.assertEqual(record["category_id"], folder_id)
        self.assertEqual(other.get(f"{base}/records").json(), [])
        self.assertEqual(owner.patch(f"{base}/records/{session_id}/title", json={"title": "매출 분석"}).json()["title"], "매출 분석")
        self.assertEqual(other.patch(f"{base}/records/{session_id}/title", json={"title": "침범"}).status_code, 404)
        self.assertEqual(owner.delete(route).status_code, 204)
        self.assertEqual(owner.get(f"{base}/records").json()[0]["category_id"], None)


if __name__ == "__main__":
    unittest.main()
