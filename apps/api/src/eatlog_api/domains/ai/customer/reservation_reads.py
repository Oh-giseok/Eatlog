"""Bounded customer booking reads through the shared ownership-scoped service."""

from uuid import UUID

from fastapi import HTTPException

from ...booking import reservation_reads as shared

MAX_RESULTS = 20
MAX_TABLES = 30


def _summary(row):
    return {"reservation_id": str(row.id), "store_id": str(row.store_id),
            "store_name": row.store_name, "scheduled_start": row.scheduled_start.isoformat(),
            "scheduled_end": row.scheduled_end.isoformat(), "party_size": row.party_size,
            "status": row.status}


def my_reservations(account_id: UUID):
    rows = shared.list_customer_reservations(account_id)
    return {"status": "ok" if rows else "no_results", "source": "customer_reservations",
            "reservations": [_summary(row) for row in rows[:MAX_RESULTS]],
            "more_results": len(rows) > MAX_RESULTS, "shown": min(len(rows), MAX_RESULTS)}


def my_reservation(account_id: UUID, reservation_id: UUID):
    try:
        row = shared.get_own_reservation(reservation_id, account_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"status": "not_found", "source": "customer_reservations"}
        raise
    return {"status": "ok", "source": "customer_reservations", "reservation": _summary(row)}


def reservation_floor_plan(store_id: UUID, scheduled_start, party_size: int):
    row = shared.load_reservation_floor_plan(store_id, scheduled_start, party_size)
    if row is None:
        return {"status": "not_found", "source": "customer_reservation_floor_plan"}
    return {"status": "ok", "source": "customer_reservation_floor_plan",
            "store_id": str(row.store_id), "scheduled_start": scheduled_start.isoformat(),
            "party_size": party_size, "availability_is_snapshot": True,
            "tables": [{"table_id": str(table.table_id), "label": table.label,
                        "max_capacity": table.max_capacity, "is_available": table.is_available}
                       for table in row.tables[:MAX_TABLES]],
            "more_results": len(row.tables) > MAX_TABLES}
