"""Store queue list using the shared reservations.manage service."""

from uuid import UUID
from datetime import datetime, timezone
from fastapi import HTTPException

from ... import store_waitlist_calls as shared
from ... import store_operations
from ...store_reservation_writes import transaction

MAX_RESULTS = 20


def recall_candidates(account_id: UUID, store_id: UUID):
    # A historical recovery record is not an eligible call target.
    with transaction(store_id, account_id):
        return {"status": "no_results", "entries": []}


def store_waitlist(account_id: UUID, store_id: UUID):
    rows = shared.list_store_waitlist(store_id, {"id": account_id})
    as_of = datetime.now(timezone.utc)
    return {"status": "ok" if rows else "no_results", "source": "store_waitlist",
            "as_of": as_of.isoformat(),
            "scope": "service_date_from_server_yesterday", "source_limit": 200,
            "source_may_be_truncated": len(rows) == 200,
            "entries": [
                {"entry_id": str(row["entry_id"]), "status": row["status"],
                 "customer_label": row["display_name"] or row["contact_snapshot"] or "익명 고객",
                 "party_size": row["party_size"], "queue_number": row["queue_number"],
                 "service_date": row["service_date"].isoformat(),
                 "registered_at": row["registered_at"].isoformat(),
                 "wait_minutes": max(0, int((as_of - row["registered_at"]).total_seconds() // 60)) if row["status"] in ("waiting", "called") else None,
                 "called_at": row["called_at"].isoformat() if row["called_at"] else None,
                 "table_label": row["table_label"]}
                for row in rows[:MAX_RESULTS]],
            "shown": min(len(rows), MAX_RESULTS), "more_results": len(rows) > MAX_RESULTS}


def active_waitlist(account_id: UUID, store_id: UUID, offset: int = 0):
    """Full active count, bounded cards and queue-order candidate; no call promise."""
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    with transaction(store_id, account_id) as (conn, now):
        store = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
        counts = conn.execute("""SELECT count(*) AS count,
                               count(*) FILTER (WHERE status='waiting') AS waiting,
                               count(*) FILTER (WHERE status='called') AS called
                               FROM waitlist_entries
                               WHERE store_id=%s AND is_active AND status IN ('waiting','called')""",
                             (store_id,)).fetchone()
        count = counts["count"]
        rows = conn.execute("""SELECT w.id AS entry_id,w.status,w.party_size,w.queue_number,
                                   w.service_date,w.registered_at,w.called_at,
                                   a.display_name,w.contact_snapshot,resource.label AS table_label
                              FROM waitlist_entries w
                              LEFT JOIN accounts a ON a.id=w.requested_by_account_id
                              LEFT JOIN LATERAL (
                                  SELECT resource_id FROM seat_allocations
                                  WHERE store_id=w.store_id AND waitlist_entry_id=w.id
                                  ORDER BY is_blocking DESC,starts_at DESC LIMIT 1
                              ) seat ON true
                              LEFT JOIN seating_resources resource ON resource.id=seat.resource_id
                              WHERE w.store_id=%s AND w.is_active
                                AND w.status IN ('waiting','called')
                              ORDER BY w.service_date,w.queue_number,w.id LIMIT 21 OFFSET %s""",
                           (store_id, offset)).fetchall()
    first_waiting = next((row for row in rows if row["status"] == "waiting"), None)
    return {"status": "ok" if count else "no_results", "as_of": now.isoformat(),
            "timezone": store["timezone"],
            "total_active": int(count), "waiting_teams": int(counts["waiting"]),
            "called_teams": int(counts["called"]), "offset": offset,
            "more_results": count > offset + MAX_RESULTS,
            "next_queue_candidate_ref": str(first_waiting["entry_id"]) if first_waiting else None,
            "call_execution_available": False,
            "entries": [{"entry_id": str(row["entry_id"]), "status": row["status"],
                         "customer_label": row["display_name"] or row["contact_snapshot"] or "익명 고객",
                         "party_size": row["party_size"], "queue_number": row["queue_number"],
                         "service_date": row["service_date"].isoformat(),
                         "registered_at": row["registered_at"].isoformat(),
                         "wait_minutes": max(0, int((now - row["registered_at"]).total_seconds() // 60)),
                         "called_at": row["called_at"].isoformat() if row["called_at"] else None,
                         "table_label": row["table_label"]} for row in rows[:MAX_RESULTS]]}


def store_waitlist_entry(account_id: UUID, store_id: UUID, record_id: UUID) -> dict:
    try:
        row = store_operations.read_booking_record(store_id, record_id, account_id, "waitlist")
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        return {"status": "not_found", "source": "store_waitlist_entry"}
    return {"status": "ok", "source": "store_waitlist_entry",
            "entry": {"entry_id": str(row["id"]), "status": row["status"],
                      "party_size": row["party_size"], "queue_number": row["queue_number"],
                      "service_date": row["service_date"].isoformat(),
                      "registered_at": row["registered_at"].isoformat(),
                      "called_at": row["called_at"].isoformat() if row["called_at"] else None,
                      "admitted_at": row["admitted_at"].isoformat() if row["admitted_at"] else None}}
