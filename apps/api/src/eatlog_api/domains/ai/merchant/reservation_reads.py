"""Store reservation list using the shared reservations.manage service."""

from uuid import UUID
from zoneinfo import ZoneInfo
from fastapi import HTTPException

from ... import store_reservation_writes as shared
from ... import store_operations

MAX_RESULTS = 20


def store_reservations(account_id: UUID, store_id: UUID):
    # The common GET applies active staff/role checks and a seven-day/200-row
    # source window. It is not a full historical aggregate.
    rows = shared.list_store_reservations(store_id, {"id": account_id})
    return {"status": "ok" if rows else "no_results", "source": "store_reservations",
            "scope": "scheduled_start_from_last_seven_days", "source_limit": 200,
            "source_may_be_truncated": len(rows) == 200,
            "reservations": [
                {"reservation_id": str(row["reservation_id"]), "status": row["status"],
                 "customer_label": row["account_name"] or row["contact_name_snapshot"] or "익명 고객",
                 "party_size": row["party_size"],
                 "scheduled_start": row["scheduled_start"].isoformat(),
                 "scheduled_end": row["scheduled_end"].isoformat(),
                 "table_label": row["table_label"]}
                for row in rows[:MAX_RESULTS]],
            "shown": min(len(rows), MAX_RESULTS), "more_results": len(rows) > MAX_RESULTS}


def store_reservation(account_id: UUID, store_id: UUID, record_id: UUID) -> dict:
    try:
        row = store_operations.read_booking_record(store_id, record_id, account_id, "reservations")
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        return {"status": "not_found", "source": "store_reservation"}
    return {"status": "ok", "source": "store_reservation",
            "reservation": {"reservation_id": str(row["id"]), "status": row["status"],
                            "party_size": row["party_size"],
                            "scheduled_start": row["scheduled_start"].isoformat(),
                            "scheduled_end": row["scheduled_end"].isoformat()}}


def today_reservation_people(account_id: UUID, store_id: UUID, scope: str, offset: int = 0):
    """Store-local today list; full count and bounded named UI records."""
    if scope not in ("all", "not_admitted", "cancelled", "no_show"):
        raise HTTPException(422, detail={"code": "INVALID_RESERVATION_SCOPE"})
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    with shared.transaction(store_id, account_id) as (conn, now):
        store = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
        today = now.astimezone(ZoneInfo(store["timezone"])).date()
        from .report_reads import _window
        _, start, end = _window(conn, store_id, today, today)
        status = {"all": None, "not_admitted": None, "cancelled": "cancelled", "no_show": "no_show"}[scope]
        count = conn.execute("""SELECT count(*) AS count FROM reservations r
            WHERE r.store_id=%s AND r.scheduled_start >= %s AND r.scheduled_start < %s
              AND (%s::varchar IS NULL OR r.status=%s)
              AND (%s <> 'not_admitted' OR r.status IN ('confirmed','called'))
              AND (%s <> 'not_admitted' OR NOT EXISTS
                (SELECT 1 FROM visits v WHERE v.store_id=r.store_id AND v.reservation_id=r.id))""",
            (store_id, start, end, status, status, scope, scope)).fetchone()["count"]
        rows = conn.execute("""SELECT r.id,r.status,r.party_size,r.scheduled_start,
                coalesce(a.display_name,r.contact_name_snapshot) AS customer_label
            FROM reservations r LEFT JOIN accounts a ON a.id=r.booked_by_account_id
            WHERE r.store_id=%s AND r.scheduled_start >= %s AND r.scheduled_start < %s
              AND (%s::varchar IS NULL OR r.status=%s)
              AND (%s <> 'not_admitted' OR r.status IN ('confirmed','called'))
              AND (%s <> 'not_admitted' OR NOT EXISTS
                (SELECT 1 FROM visits v WHERE v.store_id=r.store_id AND v.reservation_id=r.id))
            ORDER BY r.scheduled_start,r.id LIMIT 21 OFFSET %s""",
            (store_id, start, end, status, status, scope, scope, offset)).fetchall()
    return {"status": "ok" if count else "no_results", "scope": scope,
            "date": today.isoformat(), "timezone": store["timezone"],
            "total": int(count), "offset": offset,
            "more_results": count > offset + 20,
            "reservations": [{"reservation_id": str(row["id"]), "status": row["status"],
                              "customer_label": row["customer_label"] or "익명 고객",
                              "party_size": row["party_size"],
                              "scheduled_start": row["scheduled_start"].astimezone(ZoneInfo(store["timezone"])).isoformat()}
                             for row in rows[:20]]}
