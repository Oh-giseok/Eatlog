"""The editable folder migration preserves labels from the fixed design."""

import os
import unittest
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]


class CrmAiCategoryMigrationTests(unittest.TestCase):
    def test_existing_assignment_is_preserved_and_folder_survives_conversation_delete(self):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
        if not dsn or not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
            self.skipTest("Dedicated *_test database required")
        account_id, store_id, session_id = uuid4(), uuid4(), uuid4()
        with psycopg.connect(dsn) as conn:
            schema = "ai_folder_migration_" + uuid4().hex
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            conn.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
            for migration in sorted((ROOT / "database" / "migrations").glob("[0-9]*.sql")):
                if migration.name.startswith("0030_"):
                    break
                conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Folder test')", (account_id,))
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Folder test','Test','Asia/Seoul','active')", (store_id,))
            conn.execute("INSERT INTO ai_sessions(id,account_id,request_key,mode,store_id) VALUES (%s,%s,%s,'merchant',%s)",
                         (session_id, account_id, uuid4(), store_id))
            conn.execute("""INSERT INTO crm_ai_conversation_categories(session_id,account_id,store_id,category_code)
                            VALUES (%s,%s,%s,'booking_waitlist')""", (session_id, account_id, store_id))
            conn.execute((ROOT / "database" / "migrations" / "0030_crm_ai_custom_categories.sql").read_text(encoding="utf-8"))
            row = conn.execute("""SELECT category.name FROM crm_ai_conversation_categories assignment
                                  JOIN crm_ai_categories category ON category.id=assignment.category_id
                                  WHERE assignment.session_id=%s""", (session_id,)).fetchone()
            self.assertEqual(row[0], "예약·웨이팅")
            conn.execute((ROOT / "database" / "migrations" / "0031_crm_ai_conversation_records.sql").read_text(encoding="utf-8"))
            conn.execute("DELETE FROM ai_sessions WHERE id=%s", (session_id,))
            self.assertEqual(conn.execute("SELECT count(*) FROM crm_ai_conversation_categories").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM crm_ai_categories WHERE store_id=%s", (store_id,)).fetchone()[0], 1)
            persisted = conn.execute("""SELECT category_id,source_session_id,title
                                        FROM crm_ai_conversation_records WHERE id=%s""", (session_id,)).fetchone()
            self.assertIsNotNone(persisted[0])
            self.assertIsNone(persisted[1])
            self.assertIsNone(persisted[2])
            conn.rollback()


if __name__ == "__main__":
    unittest.main()
