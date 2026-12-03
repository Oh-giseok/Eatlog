"""Read-only local schema smoke checks; never creates, updates or deletes rows."""
import os
import unittest
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict


class LocalStoreDbReadOnlyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            raise unittest.SkipTest("DATABASE_URL is not set")
        params = conninfo_to_dict(dsn)
        if params.get("host") not in {"localhost", "127.0.0.1", "::1"} or not params.get("dbname"):
            raise unittest.SkipTest("DATABASE_URL must explicitly identify a loopback host and database")
        cls.conn = psycopg.connect(dsn, connect_timeout=5)
        cls.conn.execute("SET TRANSACTION READ ONLY")

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        cls.conn.close()

    def test_migration_ledger_has_all_repository_migrations(self):
        root = Path(__file__).resolve().parents[1]
        expected = {p.name for p in (root / "database" / "migrations").glob("[0-9]*.sql")}
        actual = {row[0] for row in self.conn.execute("SELECT version FROM schema_migrations")}
        self.assertTrue(expected <= actual, f"missing: {sorted(expected - actual)}")

    def test_shared_tables_and_deduplication_indexes_exist(self):
        tables = ("reservations", "waitlist_entries", "visits", "seat_allocations", "sales_orders", "payments")
        for table in tables:
            with self.subTest(table=table):
                self.assertIsNotNone(self.conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0])
        for index in ("sales_orders_source_key_uq", "payments_source_key_uq", "waitlist_one_active_account_per_store_uq"):
            with self.subTest(index=index):
                self.assertIsNotNone(self.conn.execute("SELECT to_regclass(%s)", (f"public.{index}",)).fetchone()[0])


if __name__ == "__main__":
    unittest.main()
