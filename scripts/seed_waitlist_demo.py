"""Add repeatable fictional waitlist load to a disposable *_test database.

Usage: EATLOG_TEST_DATABASE_URL=... python scripts/seed_waitlist_demo.py STORE_UUID KEY
The same key is idempotent; use a new key for another demonstration.
"""

import os
import sys
from datetime import datetime
from uuid import UUID, NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg
from psycopg.conninfo import conninfo_to_dict


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: seed_waitlist_demo.py STORE_UUID SCENARIO_KEY")
    store_id, scenario = UUID(sys.argv[1]), sys.argv[2]
    if not scenario or len(scenario) > 80:
        raise SystemExit("SCENARIO_KEY must contain 1-80 characters")
    dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
    if not dsn or not conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
        raise SystemExit("Only a dedicated *_test database is allowed")
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        store = conn.execute("SELECT timezone FROM stores WHERE id=%s AND status='active'",
                             (store_id,)).fetchone()
        if not store:
            raise SystemExit("Active demo store not found")
        now = datetime.now(ZoneInfo(store[0]))
        policy = conn.execute(
            """SELECT id FROM operating_policies WHERE store_id=%s AND waitlist_enabled
               AND effective_from<=now() AND (effective_to IS NULL OR effective_to>now())
               ORDER BY version DESC LIMIT 1""", (store_id,),
        ).fetchone()
        if not policy:
            raise SystemExit("Active waiting policy not found")
        seeded = 0
        for index, party_size in enumerate((2, 3, 4), start=1):
            entry_id = uuid5(NAMESPACE_URL, f"eatlog:demo-wait:{store_id}:{now.date()}:{scenario}:{index}")
            if conn.execute("SELECT 1 FROM waitlist_entries WHERE id=%s", (entry_id,)).fetchone():
                continue
            queue = conn.execute(
                """SELECT COALESCE(MAX(queue_number),0)+1 FROM waitlist_entries
                   WHERE store_id=%s AND service_date=%s""", (store_id, now.date()),
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO waitlist_entries
                   (id,store_id,policy_id,service_date,queue_number,party_size,
                    status,is_active,registered_at)
                   VALUES (%s,%s,%s,%s,%s,%s,'waiting',true,now())""",
                (entry_id, store_id, policy[0], now.date(), queue, party_size),
            )
            conn.execute(
                """INSERT INTO waitlist_events(id,waitlist_entry_id,event_type,to_status,occurred_at)
                   VALUES (%s,%s,'registered','waiting',now())""",
                (uuid5(NAMESPACE_URL, f"{entry_id}:registered"), entry_id),
            )
            seeded += 1
    print(f"demo entries inserted: {seeded}; existing entries left unchanged")


if __name__ == "__main__":
    main()
