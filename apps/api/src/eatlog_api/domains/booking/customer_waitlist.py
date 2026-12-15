from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, NonNegativeInt, PositiveInt, model_validator


class WaitlistTable(BaseModel):
    capacity: PositiveInt
    occupied: bool
    reserved: bool
    assigned_to_called_party: bool
    min_capacity: PositiveInt = 1

    @model_validator(mode="after")
    def validate_capacity_range(self) -> Self:
        if self.min_capacity > self.capacity:
            raise ValueError("Minimum capacity cannot exceed maximum capacity")
        return self


def can_join_waitlist(tables: Sequence[WaitlistTable], party_size: int) -> bool:
    """Evaluate a complete snapshot of registered tables against the C07 rule."""
    return party_size > 0 and any(
        table.min_capacity <= party_size <= table.capacity for table in tables
    ) and not any(
        table.min_capacity <= party_size <= table.capacity
        and not (table.occupied or table.reserved or table.assigned_to_called_party)
        for table in tables
    )


class WaitlistStatus(BaseModel):
    id: UUID
    store_id: UUID
    origin_reservation_id: UUID | None = None
    position: PositiveInt | None
    is_called: bool
    status: str
    waiting_team_count: NonNegativeInt
    registered_at: datetime | None = None
    party_size: PositiveInt | None = None
    can_dismiss: bool = False


class WaitlistRequest(BaseModel):
    store_id: UUID
    party_size: PositiveInt
    origin_reservation_id: UUID | None = None


type WaitlistStatusLookup = Callable[[UUID, UUID], WaitlistStatus | None]
type SubmitWaitlist = Callable[[UUID, WaitlistRequest], WaitlistStatus]
type CancelWaitlist = Callable[[UUID, UUID], WaitlistStatus]


def create_waitlist_status_router(
    require_account_id: Callable[..., UUID],
    get_waitlist_status_lookup: Callable[..., WaitlistStatusLookup],
) -> APIRouter:
    """Read the caller's entry, queue position and current call status.

    The lookup scopes by account and entry ID and returns position and call
    information from the store-managed queue. An unavailable position is None.
    """
    router = APIRouter(prefix="/customer/me/waitlist", tags=["customer-waitlist"])

    @router.get(
        "/{entry_id}",
        response_model=WaitlistStatus,
        responses={404: {"description": "Waitlist entry not found"}},
    )
    def get_own_waitlist_status(
        entry_id: UUID,
        account_id: Annotated[UUID, Depends(require_account_id)],
        lookup: Annotated[WaitlistStatusLookup, Depends(get_waitlist_status_lookup)],
    ) -> WaitlistStatus:
        entry = lookup(account_id, entry_id)
        if entry is None or entry.id != entry_id:
            raise HTTPException(status_code=404, detail="Waitlist entry not found")
        return entry

    return router


def create_waitlist_request_router(
    require_account_id: Callable[..., UUID],
    get_submit: Callable[..., SubmitWaitlist],
    get_cancel: Callable[..., CancelWaitlist],
) -> APIRouter:
    """Connect customer requests to atomic waitlist operations.

    Submit must check live table eligibility and prevent active duplicates for
    the account and store in the same operation that saves the entry and its
    policy snapshot. Cancel must check ownership and admission state atomically.
    """
    router = APIRouter(prefix="/customer/me/waitlist", tags=["customer-waitlist"])

    @router.post("", status_code=201)
    def join_waitlist(
        request: WaitlistRequest,
        account_id: Annotated[UUID, Depends(require_account_id)],
        submit: Annotated[SubmitWaitlist, Depends(get_submit)],
    ) -> WaitlistStatus:
        return submit(account_id, request)

    @router.post("/{entry_id}/cancel")
    def cancel_waitlist(
        entry_id: UUID,
        account_id: Annotated[UUID, Depends(require_account_id)],
        cancel: Annotated[CancelWaitlist, Depends(get_cancel)],
    ) -> WaitlistStatus:
        return cancel(account_id, entry_id)

    return router
