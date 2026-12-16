"""Poll due booking deadlines without requiring a staff button or browser request."""

import asyncio

from .demo_visits import advance_demo, due_demo_reservations
import logging
import os
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
import psycopg
from psycopg.rows import dict_row

from eatlog_api.domains.store_reservation_writes import (
    expire_confirmed, lock_reservation, reservation_pos_call,
)
from eatlog_api.domains.store_waitlist_calls import expire_called_entry, lock_entry
from eatlog_api.domains.store_waitlist_calls import call_waiting_entry, require_waiting_turn
from eatlog_api.domains.booking import booking_schedule, booking_storage
from eatlog_api.domains.store_reservation_writes import admission_window_open


log = logging.getLogger(__name__)
BATCH_SIZE = 100


def background_connection():
    """Use an independent connection; request/test transaction overrides are unsafe here."""
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5)


def due_candidates(conn, kind: str) -> list[tuple[UUID, UUID]]:
    if kind == "reservation":
        rows = conn.execute(
            """SELECT r.store_id,r.id FROM reservations r
               JOIN operating_policies p ON (p.id,p.store_id)=(r.policy_id,r.store_id)
               WHERE NOT is_demo_store(r.store_id) AND r.status IN ('confirmed','called') AND p.no_show_grace_minutes IS NOT NULL
                 AND r.scheduled_start + p.no_show_grace_minutes * interval '1 minute' <= statement_timestamp()
                 AND NOT EXISTS (SELECT 1 FROM pos_arrivals a
                   WHERE a.store_id=r.store_id AND a.reservation_id=r.id
                     AND a.called_at IS NOT NULL AND a.cancelled_at IS NULL AND a.visit_id IS NULL)
               ORDER BY r.scheduled_start,r.id LIMIT %s""",
            (BATCH_SIZE,),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT w.store_id,w.id FROM waitlist_entries w
               JOIN operating_policies p ON (p.id,p.store_id)=(w.policy_id,w.store_id)
               WHERE w.status='called' AND w.called_at IS NOT NULL
                 AND p.waitlist_call_grace_minutes IS NOT NULL
                 AND w.called_at + p.waitlist_call_grace_minutes * interval '1 minute' <= statement_timestamp()
               ORDER BY w.called_at,w.id LIMIT %s""",
            (BATCH_SIZE,),
        ).fetchall()
    return [(row["store_id"], row["id"]) for row in rows]


def expire_one(kind: str, store_id: UUID, item_id: UUID) -> bool:
    # The same store advisory lock is used by staff writes. Recheck the row
    # after acquiring it so simultaneous admissions and repeated polls are safe.
    with background_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (store_id,))
        now = conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]
        if kind == "reservation":
            if conn.execute("SELECT is_demo_store(%s) AS demo", (store_id,)).fetchone()["demo"]:
                return False
            row = lock_reservation(conn, store_id, item_id)
            if (row["status"] not in ("confirmed", "called") or row["grace_deadline"] is None
                    or now < row["grace_deadline"] or reservation_pos_call(conn, store_id, item_id)):
                return False
            expire_confirmed(conn, row, None, now)
        else:
            row = lock_entry(conn, store_id, item_id)
            if (row["status"] != "called" or row["called_at"] is None
                    or row["waitlist_call_grace_minutes"] is None
                    or now < row["called_at"] + timedelta(minutes=row["waitlist_call_grace_minutes"])
                    or not row["is_active"]):
                return False
            expire_called_entry(conn, row, None, now)
        return True


def expire_due_batch() -> dict[str, int]:
    counts = {"reservation": 0, "waitlist": 0}
    with background_connection() as conn:
        candidates = {kind: due_candidates(conn, kind) for kind in counts}
    for kind, items in candidates.items():
        for store_id, item_id in items:
            try:
                counts[kind] += int(expire_one(kind, store_id, item_id))
            except HTTPException:
                # A concurrent operation may have changed the row after the scan.
                log.exception("Booking expiry failed: kind=%s id=%s", kind, item_id)
            except Exception:
                log.exception("Booking expiry failed: kind=%s id=%s", kind, item_id)
    return counts


def due_start_reminders(conn) -> list[tuple[UUID, UUID]]:
    rows = conn.execute(
        """SELECT r.store_id,r.id FROM reservations r
           JOIN operating_policies p ON (p.id,p.store_id)=(r.policy_id,r.store_id)
           WHERE NOT is_demo_store(r.store_id) AND r.status='confirmed'
             AND r.scheduled_start<=statement_timestamp()
             AND r.scheduled_start + p.no_show_grace_minutes * interval '1 minute' > statement_timestamp()
             AND NOT EXISTS (SELECT 1 FROM reservation_events e
                             WHERE e.reservation_id=r.id AND e.event_type='reservation_start_called')
           ORDER BY r.scheduled_start,r.id LIMIT %s""", (BATCH_SIZE,),
    ).fetchall()
    return [(row["store_id"], row["id"]) for row in rows]


def remind_reservation(store_id: UUID, reservation_id: UUID) -> bool:
    with background_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (store_id,))
        now = conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]
        row = conn.execute(
            """SELECT r.status,r.scheduled_start,p.no_show_grace_minutes
               FROM reservations r JOIN operating_policies p ON (p.id,p.store_id)=(r.policy_id,r.store_id)
               WHERE r.store_id=%s AND r.id=%s AND NOT is_demo_store(r.store_id) FOR UPDATE OF r""", (store_id, reservation_id),
        ).fetchone()
        if (row is None or row["status"] != "confirmed"
                or not row["scheduled_start"] <= now < row["scheduled_start"] + timedelta(minutes=row["no_show_grace_minutes"])):
            return False
        conn.execute("UPDATE reservations SET status='called' WHERE store_id=%s AND id=%s", (store_id, reservation_id))
        inserted = conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,event_type,from_status,to_status,occurred_at)
               VALUES (%s,%s,'reservation_start_called','confirmed','called',%s)
               ON CONFLICT (reservation_id) WHERE event_type='reservation_start_called' DO NOTHING
               RETURNING id""", (uuid4(), reservation_id, now),
        ).fetchone()
        return inserted is not None


def waiting_stores(conn) -> list[UUID]:
    rows = conn.execute(
        """SELECT DISTINCT w.store_id FROM waitlist_entries w
           JOIN stores s ON s.id=w.store_id
           WHERE w.status='waiting' AND w.is_active
             AND w.service_date=(statement_timestamp() AT TIME ZONE s.timezone)::date
             AND s.status='active' ORDER BY w.store_id LIMIT %s""", (BATCH_SIZE,),
    ).fetchall()
    return [row["store_id"] for row in rows]


def call_waiting_at_store(store_id: UUID) -> int:
    """Auto-hold an available table for the next app or on-site waiting party."""
    with background_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (store_id,))
        now = conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]
        rows = conn.execute(
            """SELECT w.id FROM waitlist_entries w
               JOIN stores s ON s.id=w.store_id
               WHERE w.store_id=%s AND w.status='waiting' AND w.is_active
                 AND w.service_date=(%s AT TIME ZONE s.timezone)::date
               ORDER BY w.registered_at,w.queue_number,w.id LIMIT %s""", (store_id, now, BATCH_SIZE),
        ).fetchall()
        if not rows:
            return 0
        try:
            plan_id = booking_schedule.published_plan_id(conn, store_id, now)
        except HTTPException:
            return 0
        count = 0
        for item in rows:
            row = lock_entry(conn, store_id, item["id"])
            if row["status"] != "waiting" or not row["is_active"]:
                continue
            grace, occupancy = row["waitlist_call_grace_minutes"], row["occupancy_minutes"]
            if grace is None or occupancy is None or occupancy <= 0:
                continue
            end = now + timedelta(minutes=max(grace, occupancy))
            if not admission_window_open(conn, store_id, now, end):
                continue
            plan = booking_storage.load_registered_floor_plan(
                conn, store_id=store_id, floor_plan_id=plan_id, starts_at=now,
                ends_at=end, party_size=row["party_size"],
            )
            if plan is None:
                continue
            for table in plan.tables:
                if not table.is_available:
                    continue
                resource = conn.execute(
                    "SELECT min_capacity FROM seating_resources WHERE id=%s AND store_id=%s",
                    (table.table_id, store_id),
                ).fetchone()
                try:
                    require_waiting_turn(conn, row, table.table_id, resource["min_capacity"], table.max_capacity)
                except HTTPException:
                    continue
                if booking_storage.reservation_setup_reached(
                    conn, store_id=store_id, table_id=table.table_id, now=now, expected_end=end,
                ):
                    continue
                call_waiting_entry(conn, row, table.table_id, now, None)
                count += 1
                break
        return count


def call_due_batch() -> dict[str, int]:
    counts = {"reservation": 0, "waitlist": 0}
    with background_connection() as conn:
        reservations, stores = due_start_reminders(conn), waiting_stores(conn)
    for store_id, reservation_id in reservations:
        try:
            counts["reservation"] += int(remind_reservation(store_id, reservation_id))
        except Exception:
            log.exception("Reservation start reminder failed: id=%s", reservation_id)
    for store_id in stores:
        try:
            counts["waitlist"] += call_waiting_at_store(store_id)
        except Exception:
            log.exception("Automatic waitlist call failed: store=%s", store_id)
    return counts


def process_demo_batch():
    with background_connection() as conn:
        rows = due_demo_reservations(conn, BATCH_SIZE)
        conn.commit()
        for row in rows:
            try:
                advance_demo(conn, row["store_id"], row["id"])
            except Exception:
                log.exception("Demo visit failed: id=%s", row["id"])


async def poll_expiry() -> None:
    try:
        interval = max(1, int(os.environ.get("EATLOG_EXPIRY_POLL_SECONDS", "10")))
    except ValueError:
        interval = 10
    while True:
        try:
            calls = await asyncio.to_thread(call_due_batch)
            counts = await asyncio.to_thread(expire_due_batch)
            await asyncio.to_thread(process_demo_batch)
            if any(calls.values()):
                log.info("Booking calls: %s", calls)
            if any(counts.values()):
                log.info("Booking expiry: %s", counts)
        except Exception:
            log.exception("Booking expiry polling failed; retrying")
        await asyncio.sleep(interval)


@asynccontextmanager
async def booking_expiry_lifespan(_app):
    if not os.environ.get("DATABASE_URL"):
        yield
        return
    task = asyncio.create_task(poll_expiry())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
