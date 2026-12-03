from collections.abc import Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel


class PersonalMenuItem(BaseModel):
    name: str


class VisitHistoryEntry(BaseModel):
    id: UUID
    store_id: UUID
    store_name: str
    visited_at: datetime
    menu_items: list[PersonalMenuItem]


type VisitHistoryLookup = Callable[[UUID], list[VisitHistoryEntry]]


def create_visit_history_router(
    require_account_id: Callable[..., UUID],
    get_visit_history_lookup: Callable[..., VisitHistoryLookup],
) -> APIRouter:
    """Build the C08 router with the shared identity and customer history lookups.

    The identity dependency rejects unauthenticated requests. The history lookup
    returns actual visits linked to that account and only its explicitly attributed
    menu items, using the agreed data contract.
    """
    router = APIRouter(prefix="/customer/me/visits", tags=["customer-history"])

    @router.get("", response_model=list[VisitHistoryEntry])
    def list_own_visits(
        account_id: Annotated[UUID, Depends(require_account_id)],
        lookup: Annotated[VisitHistoryLookup, Depends(get_visit_history_lookup)],
    ) -> list[VisitHistoryEntry]:
        return lookup(account_id)

    return router
