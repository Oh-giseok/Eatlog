"""Bounded customer booking reads through the shared ownership-scoped service."""

from uuid import UUID

from fastapi import HTTPException

from ...booking import reservation_reads as shared
from ...booking.booking_schedule import NoPublishedFloorPlan

MAX_RESULTS = 20


def _summary(row):
    return {"reservation_id": str(row.id), "store_id": str(row.store_id),
            "store_name": row.store_name, "scheduled_start": row.scheduled_start.isoformat(),
            "scheduled_end": row.scheduled_end.isoformat(), "party_size": row.party_size,
            "status": row.status}


def my_reservations(account_id: UUID, day=None, date_basis='scheduled', status=None):
    rows = shared.list_customer_reservations(account_id)
    if day is not None:
        from eatlog_api import auth
        column = 'created_at' if date_basis == 'created' else 'scheduled_start'
        with auth.connection() as conn:
            matching = conn.execute(
                f"""SELECT r.id FROM reservations r JOIN stores s ON s.id=r.store_id
                    WHERE r.booked_by_account_id=%s AND (r.{column} AT TIME ZONE s.timezone)::date=%s""",
                (account_id, day)).fetchall()
        ids = {item['id'] for item in matching}
        rows = [row for row in rows if row.id in ids]
    if status:
        rows = [row for row in rows if row.status == status]
    return {"status": "ok" if rows else "no_results", "source": "customer_reservations",
            "day": day.isoformat() if day else None, "date_basis": date_basis, "status_filter": status,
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
    try:
        row = shared.load_reservation_floor_plan(store_id, scheduled_start, party_size)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        return {"status": "unavailable", "source": "customer_reservation_floor_plan",
                "store_id": str(store_id), "scheduled_start": scheduled_start.isoformat(), "party_size": party_size,
                "plan_state": "not_published" if isinstance(exc, NoPublishedFloorPlan) else "unavailable"}

    if row is None:
        return {"status": "not_found", "source": "customer_reservation_floor_plan"}
    return {"status": "ok", "source": "customer_reservation_floor_plan",
            "store_id": str(row.store_id), "scheduled_start": scheduled_start.isoformat(),
            "party_size": party_size, "availability_is_snapshot": True,
            "canvas_width": row.canvas_width, "canvas_height": row.canvas_height,
            "tables": [table.model_dump(mode="json", exclude={"min_capacity"}) for table in row.tables],
            "more_results": False}
