from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from ... import auth
from . import booking_schedule as schedule
from .booking_storage import load_registered_floor_plan
from .reservation_slots import router as reservation_slots_router
from .customer_reservations import (
    BookingPolicy,
    FloorPlanLookup,
    ReservationFloorPlan,
    ReservationLookup,
    ReservationSummary,
    create_booking_policy_router,
    create_reservation_floor_plan_router,
    create_reservation_history_router,
)


# 고객이 내역에서 숨길 수 있는 예약: 취소·노쇼, 또는 이용 완료(admitted) 중
# 방문 퇴장이 끝났거나 예약일(매장 시간대)이 오늘 이전인 것. 매장이 퇴장 처리를 빠뜨린
# 과거 예약도 고객이 지울 수 있게 하되, 오늘 예약은 아직 매장에 있을 수 있어 막는다.
# 숨김은 customer_history_dismissed_at만 기록하며 방문·결제 기록은 바꾸지 않는다.
DISMISSIBLE_RESERVATION = """(r.status IN ('cancelled','no_show') OR
    (r.status='admitted' AND (EXISTS (
        SELECT 1 FROM visits v WHERE v.reservation_id=r.id AND v.store_id=r.store_id
        AND v.completed_at IS NOT NULL) OR EXISTS (
        SELECT 1 FROM stores rs WHERE rs.id=r.store_id
        AND (r.scheduled_start AT TIME ZONE rs.timezone)::date
            < (statement_timestamp() AT TIME ZONE rs.timezone)::date))))"""

RESERVATIONS_FOR_ACCOUNT = f"""
    SELECT r.id, r.store_id, s.name AS store_name, is_demo_store(s.id) AS is_demo, r.scheduled_start,
           r.scheduled_end, r.party_size, r.status, seat.table_label,
           r.contact_name_snapshot AS contact_name, r.contact_phone_snapshot AS contact_phone,
           {DISMISSIBLE_RESERVATION} AS can_dismiss
    FROM reservations AS r
    JOIN stores AS s ON s.id = r.store_id
    LEFT JOIN LATERAL (
        SELECT t.label AS table_label
        FROM seat_allocations a
        JOIN seating_resources t ON (t.id,t.store_id)=(a.resource_id,a.store_id)
        WHERE a.reservation_id=r.id AND a.store_id=r.store_id
        ORDER BY a.is_blocking DESC,a.created_at DESC,a.id DESC
        LIMIT 1
    ) seat ON true
    WHERE r.booked_by_account_id = %s
"""


def require_customer_account_id(account: Annotated[dict, Depends(auth.current_account)]) -> UUID:
    return account["id"]


def list_customer_reservations(account_id: UUID, *, hide_dismissed: bool = False) -> list[ReservationSummary]:
    visibility = f" AND (r.customer_history_dismissed_at IS NULL OR NOT {DISMISSIBLE_RESERVATION})" if hide_dismissed else ""
    with auth.connection() as conn:
        rows = conn.execute(
            RESERVATIONS_FOR_ACCOUNT + visibility + " ORDER BY r.scheduled_start DESC, r.id",
            (account_id,),
        ).fetchall()
    return [ReservationSummary.model_validate(row) for row in rows]


def get_reservation_lookup() -> ReservationLookup:
    return lambda account_id: list_customer_reservations(account_id, hide_dismissed=True)


def _public_policies(conn, store_ids):
    return conn.execute(
            """SELECT p.store_id, p.occupancy_minutes AS reservation_duration_minutes,
                      p.slot_minutes AS reservation_interval_minutes,
                      p.no_show_grace_minutes AS reservation_grace_minutes,
                      -- 매장이 발행한 정책의 호출 유예시간을 쓴다(고정 10분 아님). 웨이팅을 받지 않으면 0.
                      CASE WHEN p.waitlist_enabled THEN p.waitlist_call_grace_minutes ELSE 0 END AS waitlist_call_grace_minutes
               FROM operating_policies AS p JOIN stores AS s ON s.id = p.store_id
               WHERE p.store_id = ANY(%s::uuid[]) AND s.status = 'active' AND s.is_published
                 AND p.reservation_enabled
                 AND p.effective_from <= now() AND (p.effective_to IS NULL OR p.effective_to > now())
               """,
            (store_ids,),
        ).fetchall()


def bookable_store_ids(conn, store_ids):
    grouped = {}
    for row in _public_policies(conn, store_ids):
        grouped.setdefault(row["store_id"], []).append(row)
    supported = set()
    for key, rows in grouped.items():
        try:
            _validated_policy(rows)
        except (HTTPException, ValueError):
            continue
        supported.add(key)
    return supported


def load_booking_policy(store_id: UUID) -> BookingPolicy:
    with auth.connection() as conn:
        return _validated_policy(_public_policies(conn, [store_id]))


def _validated_policy(policies):
    if not policies:
        raise HTTPException(404, detail="Booking policy not found")
    if len(policies) != 1 or None in policies[0].values():
        raise HTTPException(409, detail="Booking policy is incomplete or ambiguous")
    return BookingPolicy.model_validate(policies[0])


router = APIRouter()
router.include_router(create_reservation_history_router(require_customer_account_id, get_reservation_lookup))
router.include_router(create_booking_policy_router(load_booking_policy))


def load_reservation_floor_plan(store_id: UUID, start: datetime, party_size: int) -> ReservationFloorPlan | None:
    with auth.connection() as conn:
        return available_floor_plan(conn, store_id, start, party_size, public_only=True)


def available_floor_plan(conn, store_id, start, party_size, *, public_only):
    visible = conn.execute(
        "SELECT 1 FROM stores WHERE id=%s AND status='active' AND (NOT %s OR is_published)", (store_id, public_only),
    ).fetchone()
    if visible is None:
        return None
    if start <= conn.execute("SELECT statement_timestamp() AS at").fetchone()["at"]:
        raise HTTPException(409, detail="Reservation time has passed")
    policy_id = schedule.active_policy_id(conn, store_id)
    policy = conn.execute(
        "SELECT occupancy_minutes, no_show_grace_minutes, reservation_setup_minutes, reservation_enabled FROM operating_policies WHERE store_id=%s AND id=%s",
        (store_id, policy_id),
    ).fetchone()
    if not policy or not policy["reservation_enabled"] or policy["occupancy_minutes"] is None:
        raise HTTPException(409, detail="Reservations unavailable")
    plan_id = schedule.published_plan_id(conn, store_id, start)
    end = start + timedelta(minutes=policy["occupancy_minutes"])
    allocation_end = start + timedelta(minutes=max(
        policy["occupancy_minutes"], policy["no_show_grace_minutes"] or 0,
    ))
    schedule.validate_reservation_slot(conn, store_id, policy_id, plan_id, start, end)
    return load_registered_floor_plan(conn, store_id=store_id, floor_plan_id=plan_id,
                                      starts_at=start - timedelta(minutes=policy["reservation_setup_minutes"]),
                                      ends_at=allocation_end, party_size=party_size, include_elements=True)


def get_reservation_floor_plan_lookup() -> FloorPlanLookup:
    return load_reservation_floor_plan


router.include_router(create_reservation_floor_plan_router(get_reservation_floor_plan_lookup))
router.include_router(reservation_slots_router)


@router.delete("/customer/me/reservations/{reservation_id}/history", tags=["customer-reservations"])
def dismiss_reservation_history(
    reservation_id: UUID,
    account_id: Annotated[UUID, Depends(require_customer_account_id)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        row = conn.execute(
            f"""UPDATE reservations r SET customer_history_dismissed_at=coalesce(customer_history_dismissed_at,now())
                WHERE r.id=%s AND r.booked_by_account_id=%s AND {DISMISSIBLE_RESERVATION} RETURNING r.id""",
            (reservation_id, account_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "BOOKING_HISTORY_NOT_DISMISSIBLE"})
    return {"ok": True}


@router.get("/customer/me/reservations/{reservation_id}", tags=["customer-reservations"])
def get_own_reservation(
    reservation_id: UUID,
    account_id: Annotated[UUID, Depends(require_customer_account_id)],
) -> ReservationSummary:
    with auth.connection() as conn:
        row = conn.execute(
            RESERVATIONS_FOR_ACCOUNT + " AND r.id = %s",
            (account_id, reservation_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Reservation not found")
    return ReservationSummary.model_validate(row)
