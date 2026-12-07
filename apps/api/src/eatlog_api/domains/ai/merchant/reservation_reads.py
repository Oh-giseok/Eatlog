"""Store reservation list using the shared reservations.manage service."""

from uuid import UUID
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
