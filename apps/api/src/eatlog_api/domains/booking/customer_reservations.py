from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field, NonNegativeInt, PositiveInt

from ..floor_plan_elements import FloorElement


class ReservationSummary(BaseModel):
    is_demo: bool = False
    id: UUID
    store_id: UUID
    store_name: str
    scheduled_start: datetime
    scheduled_end: datetime
    party_size: PositiveInt
    status: str
    table_label: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    can_dismiss: bool = False


type ReservationLookup = Callable[[UUID], list[ReservationSummary]]


class TableSelection(BaseModel):
    table_id: UUID
    scheduled_start: AwareDatetime
    party_size: PositiveInt


class ReservationRequest(TableSelection):
    store_id: UUID


class BookingPolicy(BaseModel):
    reservation_duration_minutes: PositiveInt
    reservation_interval_minutes: PositiveInt
    reservation_grace_minutes: NonNegativeInt
    waitlist_call_grace_minutes: NonNegativeInt


class FloorPlanTable(BaseModel):
    table_id: UUID
    label: str
    min_capacity: PositiveInt = 1
    max_capacity: PositiveInt
    x: Decimal
    y: Decimal
    width: Decimal
    height: Decimal
    rotation: Decimal
    shape_code: str
    is_available: bool


class ReservationFloorPlan(BaseModel):
    id: UUID
    store_id: UUID
    canvas_width: PositiveInt
    canvas_height: PositiveInt
    tables: list[FloorPlanTable]
    elements: list[FloorElement] = Field(default_factory=list)


type CreateReservation = Callable[[UUID, ReservationRequest], ReservationSummary]
type ChangeReservation = Callable[[UUID, UUID, TableSelection], ReservationSummary]
type CancelReservation = Callable[[UUID, UUID], ReservationSummary]
type FloorPlanLookup = Callable[[UUID, datetime, int], ReservationFloorPlan | None]


def create_reservation_history_router(
    require_account_id: Callable[..., UUID],
    get_reservation_lookup: Callable[..., ReservationLookup],
) -> APIRouter:
    """Build the C06 list endpoint using the authenticated account's scope.

    The lookup only returns reservations visible to the account and supplies
    each current status from the shared reservation state contract.
    """
    router = APIRouter(prefix="/customer/me/reservations", tags=["customer-reservations"])

    @router.get("", response_model=list[ReservationSummary])
    def list_own_reservations(
        account_id: Annotated[UUID, Depends(require_account_id)],
        lookup: Annotated[ReservationLookup, Depends(get_reservation_lookup)],
    ) -> list[ReservationSummary]:
        return lookup(account_id)

    return router


def create_reservation_request_router(
    require_account_id: Callable[..., UUID],
    get_create: Callable[..., CreateReservation],
    get_change: Callable[..., ChangeReservation],
    get_cancel: Callable[..., CancelReservation],
    *, prefix: str = "/customer/me/reservations",
) -> APIRouter:
    """Connect customer writes to atomic reservation operations.

    Create validates the store, table, policy and overlap and persists an
    immediately confirmed reservation with its policy snapshot. Change checks
    ownership and availability with the original policy and preserves the old
    booking on failure. Cancel checks ownership and admission before writing.
    """
    router = APIRouter(prefix=prefix, tags=["customer-reservations"])

    @router.post("", status_code=201)
    def create_reservation(
        request: ReservationRequest,
        account_id: Annotated[UUID, Depends(require_account_id)],
        create: Annotated[CreateReservation, Depends(get_create)],
    ) -> ReservationSummary:
        return create(account_id, request)

    @router.patch("/{reservation_id}")
    def change_reservation(
        reservation_id: UUID,
        request: TableSelection,
        account_id: Annotated[UUID, Depends(require_account_id)],
        change: Annotated[ChangeReservation, Depends(get_change)],
    ) -> ReservationSummary:
        return change(account_id, reservation_id, request)

    @router.post("/{reservation_id}/cancel")
    def cancel_reservation(
        reservation_id: UUID,
        account_id: Annotated[UUID, Depends(require_account_id)],
        cancel: Annotated[CancelReservation, Depends(get_cancel)],
    ) -> ReservationSummary:
        return cancel(account_id, reservation_id)

    return router


def create_booking_policy_router(load_visible_policy: Callable[..., BookingPolicy]) -> APIRouter:
    """Expose the current customer-visible policy for the requested store."""
    router = APIRouter(prefix="/customer/stores", tags=["customer-reservations"])

    @router.get("/{store_id}/booking-policy")
    def get_booking_policy(
        store_id: UUID,
        policy: Annotated[BookingPolicy, Depends(load_visible_policy)],
    ) -> BookingPolicy:
        return policy

    return router


def create_reservation_floor_plan_router(
    get_floor_plan_lookup: Callable[..., FloorPlanLookup],
) -> APIRouter:
    """Read registered tables and their availability for the requested slot.

    The lookup applies store visibility, capacity, hours and occupancy rules.
    Availability is advisory and is checked again by the reservation write.
    """
    router = APIRouter(prefix="/customer/stores", tags=["customer-reservations"])

    @router.get("/{store_id}/reservation-floor-plan")
    def get_reservation_floor_plan(
        store_id: UUID,
        scheduled_start: Annotated[AwareDatetime, Query()],
        party_size: Annotated[int, Query(gt=0)],
        lookup: Annotated[FloorPlanLookup, Depends(get_floor_plan_lookup)],
    ) -> ReservationFloorPlan:
        floor_plan = lookup(store_id, scheduled_start, party_size)
        if floor_plan is None or floor_plan.store_id != store_id:
            raise HTTPException(status_code=404, detail="Floor plan not found")
        return floor_plan

    return router
