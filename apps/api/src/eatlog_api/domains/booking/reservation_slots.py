"""Customer-visible reservation times derived from the store's saved settings."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, PositiveInt

from ... import auth
from . import booking_schedule as schedule
from .booking_storage import load_registered_floor_plan


router = APIRouter(prefix="/customer/stores", tags=["customer-reservations"])


class ReservationSlot(BaseModel):
    scheduled_start: datetime
    scheduled_end: datetime
    available_table_count: int


class ReservationSlots(BaseModel):
    store_id: UUID
    service_date: date
    timezone: str
    interval_minutes: PositiveInt
    duration_minutes: PositiveInt
    slots: list[ReservationSlot]
    unavailable_reason: Literal["closed", "outside_hours", "no_slots", "no_tables"] | None = None


@router.get("/{store_id}/reservation-slots", response_model=ReservationSlots)
def list_reservation_slots(
    store_id: UUID,
    service_date: date,
    party_size: Annotated[int, Query(gt=0)],
) -> ReservationSlots:
    """List the real bookable starts for one local service date.

    Availability is a snapshot; creation rechecks it under the store lock.
    Overnight openings belong to their opening service date.
    """
    with auth.connection() as conn:
        return available_slots(conn, store_id, service_date, party_size, public_only=True)


def available_slots(conn, store_id, service_date, party_size, *, public_only):
    store = conn.execute(
        "SELECT timezone FROM stores WHERE id=%s AND status='active' AND (NOT %s OR is_published)",
        (store_id, public_only),
    ).fetchone()
    if store is None:
        raise HTTPException(404, detail="Store not found")
    policy_id = schedule.active_policy_id(conn, store_id)
    policy = conn.execute(
        """SELECT reservation_enabled,slot_minutes,occupancy_minutes,no_show_grace_minutes,
                  reservation_setup_minutes
           FROM operating_policies WHERE id=%s AND store_id=%s""",
        (policy_id, store_id),
    ).fetchone()
    if policy and not policy["reservation_enabled"]:
        raise HTTPException(409, detail={"code": "RESERVATIONS_DISABLED"})
    if not policy or not policy["slot_minutes"] or not policy["occupancy_minutes"]:
        raise HTTPException(409, detail="Reservations unavailable")

    zone = ZoneInfo(store["timezone"])
    reference = datetime.combine(service_date, time(12), zone)
    windows = [window for window in schedule.operating_windows(conn, store_id, reference)
               if window[0] == service_date]
    interval = timedelta(minutes=policy["slot_minutes"])
    duration = timedelta(minutes=policy["occupancy_minutes"])
    hold = timedelta(minutes=max(policy["occupancy_minutes"], policy["no_show_grace_minutes"] or 0))
    now = conn.execute("SELECT statement_timestamp() AS at").fetchone()["at"]
    slots: list[ReservationSlot] = []
    seen: set[datetime] = set()

    for _, opened, closed, breaks in windows:
        start = opened
        while start + duration <= closed:
            end = start + duration
            if start > now and start not in seen and not any(
                start < break_end and end > break_start for break_start, break_end in breaks
            ):
                # A plan may change between service dates; use the version
                # effective at the candidate start, exactly as writes do.
                plan_id = schedule.published_plan_id(conn, store_id, start)
                plan = load_registered_floor_plan(
                    conn, store_id=store_id, floor_plan_id=plan_id,
                    starts_at=start - timedelta(minutes=policy["reservation_setup_minutes"]),
                    ends_at=start + hold, party_size=party_size,
                )
                count = sum(table.is_available for table in plan.tables) if plan else 0
                slots.append(ReservationSlot(
                    scheduled_start=start.astimezone(UTC), scheduled_end=end.astimezone(UTC),
                    available_table_count=count,
                ))
                seen.add(start)
            start += interval

    reason = None
    if not windows:
        reason = "closed"
    elif not slots:
        reason = "outside_hours" if all(end <= now for _, _, end, _ in windows) else "no_slots"
    elif not any(slot.available_table_count for slot in slots):
        reason = "no_tables"
    return ReservationSlots(
        store_id=store_id, service_date=service_date, timezone=store["timezone"],
        interval_minutes=policy["slot_minutes"], duration_minutes=policy["occupancy_minutes"],
        slots=sorted(slots, key=lambda slot: slot.scheduled_start),
        unavailable_reason=reason,
    )
