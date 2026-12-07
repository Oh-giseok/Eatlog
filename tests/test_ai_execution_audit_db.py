"""Metadata-only AI execution audit on the dedicated test database."""

import os
import unittest
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from fastapi import HTTPException

from eatlog_api.domains.ai import audit, harness


class AIExecutionAuditDBTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ.get('EATLOG_TEST_DATABASE_URL', '')
        if not self.dsn or not psycopg.conninfo.conninfo_to_dict(self.dsn).get('dbname', '').endswith('_test'):
            self.skipTest('Dedicated *_test database required')
        self.account = uuid4()
        self.store = uuid4()
        self.other_store = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Audit test')",
                         (self.account,))
            for store in (self.store, self.other_store):
                conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'AI tool test','Test','Asia/Seoul','active')",
                             (store,))

    def tearDown(self):
        if not getattr(self, 'dsn', None): return
        with psycopg.connect(self.dsn) as conn:
            conn.execute('DELETE FROM ai_execution_runs WHERE account_id=%s', (self.account,))
            conn.execute('DELETE FROM store_staff WHERE account_id=%s', (self.account,))
            conn.execute('DELETE FROM stores WHERE id IN (%s,%s)', (self.store, self.other_store))
            conn.execute('DELETE FROM accounts WHERE id=%s', (self.account,))

    def test_merchant_read_rechecks_membership_and_store(self):
        with self.assertRaises(HTTPException) as denied:
            harness.dispatch('store_customer_overview', {}, self.account, 'merchant', self.store)
        self.assertEqual(denied.exception.status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) "
                         "VALUES (%s,%s,%s,'owner','active')", (uuid4(), self.store, self.account))
        self.assertEqual(harness.dispatch('store_customer_overview', {}, self.account,
                                          'merchant', self.store)['customer_count'], 0)
        with self.assertRaises(HTTPException) as other:
            harness.dispatch('store_customer_overview', {}, self.account, 'merchant', self.other_store)
        self.assertEqual(other.exception.status_code, 403)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("UPDATE store_staff SET status='inactive' WHERE store_id=%s", (self.store,))
        with self.assertRaises(HTTPException) as revoked:
            harness.dispatch('store_customer_overview', {}, self.account, 'merchant', self.store)
        self.assertEqual(revoked.exception.status_code, 403)

    def test_records_only_metadata_and_failure_code(self):
        def answer(*args, **kwargs):
            active = audit.current()
            active.model_attempt()
            active.model({'usage': {'input_tokens': 17, 'output_tokens': 5}, 'secret': 'PRIVATE_CONTENT'})
            active.tool('my_visits', 'completed', datetime.now(timezone.utc))
            return {'answer': 'PRIVATE_CONTENT'}

        result = audit.run(answer, 'PRIVATE_PROMPT', [], 'customer', self.account)
        self.assertEqual(result['answer'], 'PRIVATE_CONTENT')
        with self.assertRaises(HTTPException):
            audit.run(lambda *a, **k: (_ for _ in ()).throw(
                HTTPException(504, detail={'code': 'AI_TIMEOUT', 'secret': 'PRIVATE_CONTENT'})),
                'PRIVATE_PROMPT', [], 'customer', self.account)
        with psycopg.connect(self.dsn) as conn:
            rows = conn.execute(
                'SELECT status,model_calls,input_tokens,output_tokens,error_code,expires_at-started_at AS retention '
                'FROM ai_execution_runs WHERE account_id=%s ORDER BY started_at', (self.account,),
            ).fetchall()
            events = conn.execute(
                'SELECT e.tool_name,e.status,e.error_code FROM ai_tool_events e JOIN ai_execution_runs r ON r.id=e.run_id '
                'WHERE r.account_id=%s', (self.account,),
            ).fetchall()
            fields = [row[0] for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='ai_tool_events'").fetchall()]
        self.assertEqual([row[0] for row in rows], ['completed', 'failed'])
        self.assertEqual(rows[0][1:4], (1, 17, 5))
        self.assertEqual(rows[1][4], 'AI_TIMEOUT')
        self.assertLessEqual(rows[0][5].total_seconds(), 30 * 86400)
        self.assertEqual(events, [('my_visits', 'completed', None)])
        self.assertFalse({'arguments', 'result', 'body', 'prompt'} & set(fields))
