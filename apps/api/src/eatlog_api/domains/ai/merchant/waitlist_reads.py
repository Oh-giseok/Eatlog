"""Store queue list using the shared reservations.manage service."""

from uuid import UUID
from fastapi import HTTPException

from ... import store_waitlist_calls as shared
from ... import store_operations

MAX_RESULTS = 20


def store_waitlist(account_id: UUID, store_id: UUID):
    rows = shared.list_store_waitlist(store_id, {"id": account_id})
    return {"status": "ok" if rows else "no_results", "source": "store_waitlist",
            "scope": "service_date_from_server_yesterday", "source_limit": 200,
            "source_may_be_truncated": len(rows) == 200,
            "entries": [
                {"entry_id": str(row["entry_id"]), "status": row["status"],
                 "party_size": row["party_size"], "queue_number": row["queue_number"],
                 "service_date": row["service_date"].isoformat(),
                 "registered_at": row["registered_at"].isoformat(),
                 "called_at": row["called_at"].isoformat() if row["called_at"] else None,
                 "table_label": row["table_label"]}
                for row in rows[:MAX_RESULTS]],
            "shown": min(len(rows), MAX_RESULTS), "more_results": len(rows) > MAX_RESULTS}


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
