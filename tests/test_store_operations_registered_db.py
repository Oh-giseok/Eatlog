import json
import os
import unittest
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from eatlog_api.auth import current_account
from eatlog_api.main import app


class RegisteredStoreOperationsDBTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
        if not self.dsn or conninfo_to_dict(self.dsn).get("dbname") != "eatlog_ai4_test":
            self.skipTest("eatlog_ai4_test required")
        self.account, self.store, self.other_store, self.policy, self.reservation, self.waiting = (uuid4() for _ in range(6))
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Operations test')", (self.account,))
            for store in (self.store, self.other_store):
                conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Operations test','Test','Asia/Seoul','active')", (store,))
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')", (uuid4(), self.store, self.account))
            conn.execute("INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,effective_from) VALUES (%s,%s,1,true,true,'instant','table',now())", (self.policy, self.store))
            conn.execute("INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status) VALUES (%s,%s,%s,2,now(),now()+interval '1 hour','confirmed')", (self.reservation, self.store, self.policy))
            conn.execute("INSERT INTO waitlist_entries(id,store_id,policy_id,service_date,queue_number,party_size,status,registered_at) VALUES (%s,%s,%s,current_date,1,2,'waiting',now())", (self.waiting, self.store, self.policy))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        app.dependency_overrides[current_account] = lambda: {"id": self.account}
        self.addCleanup(app.dependency_overrides.clear)
        self.addCleanup(self._remove_fixtures)

    def _remove_fixtures(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute("DELETE FROM waitlist_entries WHERE id=%s", (self.waiting,))
            conn.execute("DELETE FROM reservations WHERE id=%s", (self.reservation,))
            conn.execute("DELETE FROM operating_policies WHERE id=%s", (self.policy,))
            conn.execute("DELETE FROM store_staff WHERE account_id=%s AND store_id=%s", (self.account, self.store))
            conn.execute("DELETE FROM stores WHERE id IN (%s,%s)", (self.store, self.other_store))
            conn.execute("DELETE FROM accounts WHERE id=%s", (self.account,))

    def get(self, kind, record, store=None):
        return self.client.get(f"/stores/{store or self.store}/{kind}/{record}")

    def test_actual_reads_and_store_isolation(self):
        self.assertEqual(self.get("reservations", self.reservation).status_code, 200)
        self.assertEqual(self.get("waitlist", self.waiting).status_code, 200)
        self.assertEqual(self.get("reservations", self.reservation, self.other_store).status_code, 403)
        self.assertEqual(self.get("waitlist", uuid4()).status_code, 404)

    def test_staff_permission_and_revocation(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET role_code='hall',permissions=%s::jsonb WHERE account_id=%s AND store_id=%s",
                         (json.dumps({"reservations.manage": True}), self.account, self.store))
        self.assertEqual(self.get("reservations", self.reservation).status_code, 200)
        self.assertEqual(self.get("waitlist", self.waiting).status_code, 200)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET permissions='{}'::jsonb WHERE account_id=%s AND store_id=%s", (self.account, self.store))
        self.assertEqual(self.get("reservations", self.reservation).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET role_code='unknown',permissions=%s::jsonb WHERE account_id=%s AND store_id=%s",
                         (json.dumps({"reservations.manage": True}), self.account, self.store))
        self.assertEqual(self.get("reservations", self.reservation).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET status='inactive' WHERE account_id=%s AND store_id=%s", (self.account, self.store))
        self.assertEqual(self.get("reservations", self.reservation).status_code, 403)

    def test_inactive_account_and_store(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE accounts SET status='disabled' WHERE id=%s", (self.account,))
        self.assertEqual(self.get("reservations", self.reservation).status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE accounts SET status='active' WHERE id=%s", (self.account,))
            conn.execute("UPDATE stores SET status='inactive' WHERE id=%s", (self.store,))
        self.assertEqual(self.get("waitlist", self.waiting).status_code, 403)


if __name__ == "__main__":
    unittest.main()
