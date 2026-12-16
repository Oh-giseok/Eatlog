from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection

from ... import auth
from . import booking_schedule as schedule
from . import booking_storage as storage
from .customer_reservations import (
    ReservationRequest,
    ReservationSummary,
    TableSelection,
    create_reservation_request_router,
)
from .customer_waitlist import WaitlistRequest, WaitlistStatus, create_waitlist_request_router
from .reservation_reads import RESERVATIONS_FOR_ACCOUNT, require_customer_account_id
from .waitlist_reads import load_waitlist_status


@dataclass(frozen=True)
class ReservationTarget:
    policy_id: UUID
    floor_plan_id: UUID
    validate_slot: Callable[[Connection, TableSelection, datetime], None]


@dataclass(frozen=True)
class BookingWriteContract:
    demo_only: bool | None = False
    reservation_created_event: str | None = None
    reservation_changed_event: str | None = None
    reservation_cancelled_event: str | None = None
    waitlist_created_event: str | None = None
    waitlist_cancelled_event: str | None = None
    allocated_status: str | None = None
    released_status: str | None = None
    resolve_target: Callable[[ReservationRequest, UUID | None], ReservationTarget] | None = None
    eligible_service_date: Callable[[Connection, WaitlistRequest, datetime], date | None] | None = None

    def require(self, **requirements: object) -> None:
        missing = [name for name, value in requirements.items() if value is None or (
            isinstance(value, str) and not value.strip()
        )]
        if missing:
            raise HTTPException(503, detail={
                "code": "BOOKING_WRITE_CONTRACT_MISSING",
                "message": "Missing booking write contract fields: " + ", ".join(missing),
            })


def resolve_reservation_target(request: ReservationRequest, original_policy_id: UUID | None) -> ReservationTarget:
    with auth.service_connection() as conn:
        policy_id = original_policy_id or schedule.active_policy_id(conn, request.store_id)
        plan_id = schedule.published_plan_id(conn, request.store_id, request.scheduled_start)

    def validate(conn: Connection, selection: TableSelection, end: datetime) -> None:
        schedule.validate_reservation_slot(conn, request.store_id, policy_id, plan_id, selection.scheduled_start, end)

    return ReservationTarget(policy_id, plan_id, validate)


def get_booking_write_contract() -> BookingWriteContract:
    return BookingWriteContract(
        reservation_created_event="reservation_created", reservation_changed_event="reservation_changed",
        reservation_cancelled_event="reservation_cancelled", waitlist_created_event="waitlist_joined",
        waitlist_cancelled_event="waitlist_cancelled", allocated_status="allocated", released_status="released",
        resolve_target=resolve_reservation_target, eligible_service_date=schedule.eligible_waitlist_day,
    )


WriteContract = Annotated[BookingWriteContract, Depends(get_booking_write_contract)]


def reservation_row(account_id: UUID, reservation_id: UUID):
    with auth.service_connection() as conn:
        row = conn.execute(
            RESERVATIONS_FOR_ACCOUNT + " AND r.id = %s", (account_id, reservation_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Reservation not found")
    return row


def reservation_policy_id(account_id: UUID, reservation_id: UUID) -> UUID:
    with auth.service_connection() as conn:
        row = conn.execute(
            "SELECT policy_id FROM reservations WHERE id = %s AND booked_by_account_id = %s",
            (reservation_id, account_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Reservation not found")
    return row["policy_id"]


def owned_waitlist(account_id: UUID, entry_id: UUID) -> WaitlistStatus:
    entry = load_waitlist_status(account_id, entry_id)
    if entry is None:
        raise HTTPException(404, detail="Waitlist entry not found")
    return entry


def get_create_reservation(contract: WriteContract):
    def create(account_id: UUID, request: ReservationRequest) -> ReservationSummary:
        contract.require(reservation_created_event=contract.reservation_created_event,
                         allocated_status=contract.allocated_status, resolve_target=contract.resolve_target)
        target = contract.resolve_target(request, None)
        reservation_id = storage.store_reservation_application(
            account_id=account_id, request=request, policy_id=target.policy_id, floor_plan_id=target.floor_plan_id,
            demo_only=contract.demo_only, confirmed_status="confirmed", allocation_status=contract.allocated_status,
            event_type=contract.reservation_created_event, validate_slot=target.validate_slot,
        )
        return ReservationSummary.model_validate(reservation_row(account_id, reservation_id))

    return create


def get_change_reservation(contract: WriteContract):
    def change(account_id: UUID, reservation_id: UUID, selection: TableSelection) -> ReservationSummary:
        reservation = reservation_row(account_id, reservation_id)
        contract.require(reservation_changed_event=contract.reservation_changed_event,
                         released_status=contract.released_status, resolve_target=contract.resolve_target)
        policy_id = reservation_policy_id(account_id, reservation_id)
        request = ReservationRequest(store_id=reservation["store_id"], **selection.model_dump())
        target = contract.resolve_target(request, policy_id)
        if target.policy_id != policy_id:
            raise HTTPException(409, detail="Reservation policy changed")
        storage.store_reservation_change(
            store_id=request.store_id, account_id=account_id, reservation_id=reservation_id,
            demo_only=contract.demo_only, floor_plan_id=target.floor_plan_id, selection=selection, allowed_statuses=frozenset({"confirmed"}),
            released_status=contract.released_status, event_type=contract.reservation_changed_event,
            validate_slot=target.validate_slot,
        )
        return ReservationSummary.model_validate(reservation_row(account_id, reservation_id))

    return change


def get_cancel_reservation(contract: WriteContract):
    def cancel(account_id: UUID, reservation_id: UUID) -> ReservationSummary:
        reservation = reservation_row(account_id, reservation_id)
        contract.require(reservation_cancelled_event=contract.reservation_cancelled_event,
                         released_status=contract.released_status)
        storage.store_reservation_cancellation(
            store_id=reservation["store_id"], account_id=account_id, reservation_id=reservation_id,
            demo_only=contract.demo_only, allowed_statuses=frozenset({"confirmed", "called", "grace_expired"}), cancelled_status="cancelled",
            released_status=contract.released_status, event_type=contract.reservation_cancelled_event,
        )
        return ReservationSummary.model_validate(reservation_row(account_id, reservation_id))

    return cancel


def get_submit_waitlist(contract: WriteContract):
    def submit(account_id: UUID, request: WaitlistRequest) -> WaitlistStatus:
        contract.require(waitlist_created_event=contract.waitlist_created_event,
                         eligible_service_date=contract.eligible_service_date)
        with auth.service_connection() as conn:
            policy_id = schedule.active_policy_id(conn, request.store_id)
        entry_id = storage.store_waitlist_application(
            account_id=account_id, request=request, policy_id=policy_id,
            waiting_status="waiting", event_type=contract.waitlist_created_event,
            eligible_service_date=contract.eligible_service_date,
        )
        return owned_waitlist(account_id, entry_id)

    return submit


def get_cancel_waitlist(contract: WriteContract):
    def cancel(account_id: UUID, entry_id: UUID) -> WaitlistStatus:
        entry = owned_waitlist(account_id, entry_id)
        contract.require(waitlist_cancelled_event=contract.waitlist_cancelled_event)
        storage.store_waitlist_cancellation(
            store_id=entry.store_id, account_id=account_id, entry_id=entry_id,
            allowed_statuses=frozenset({"waiting", "called", "call_expired"}),
            cancelled_status="cancelled", event_type=contract.waitlist_cancelled_event,
        )
        return owned_waitlist(account_id, entry_id)

    return cancel


def demo_contract():
    return replace(get_booking_write_contract(), demo_only=True)


def demo_create():
    return get_create_reservation(demo_contract())


def demo_change():
    return get_change_reservation(demo_contract())


def demo_cancel():
    return get_cancel_reservation(demo_contract())


router = APIRouter()
router.include_router(create_reservation_request_router(
    require_customer_account_id, demo_create, demo_change, demo_cancel,
    prefix="/customer/me/demo-reservations",
))
router.include_router(create_reservation_request_router(
    require_customer_account_id, get_create_reservation, get_change_reservation, get_cancel_reservation,
))
router.include_router(create_waitlist_request_router(require_customer_account_id, get_submit_waitlist, get_cancel_waitlist))
