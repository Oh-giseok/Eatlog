from collections.abc import Callable
from datetime import date, time
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field


class MenuItem(BaseModel):
    id: UUID
    name: str
    description: str | None
    price: Decimal
    currency: str
    image_url: str | None = None
    is_representative: bool = False
    menu_kind: str = "food"
    menu_group: str = "기본 메뉴"
    is_best: bool = False


class HoursPeriod(BaseModel):
    kind: str
    starts_at: time
    ends_at: time
    crosses_midnight: bool


class WeeklyHours(HoursPeriod):
    weekday: int


class HoursException(BaseModel):
    service_date: date
    periods: list[HoursPeriod]
    is_closed: bool | None = None


class StoreDetail(BaseModel):
    is_demo: bool = False
    id: UUID
    name: str
    introduction: str | None
    address: str
    latitude: Decimal | None
    longitude: Decimal | None
    timezone: str
    reservation_enabled: bool = False
    visit_purposes: list[str] = Field(default_factory=list)
    reservation_policy_ready: bool = False
    waitlist_enabled: bool = False
    image_urls: list[str]
    menu: list[MenuItem]
    weekly_hours: list[WeeklyHours]
    hours_exceptions: list[HoursException]


def create_store_detail_router(
    load_visible_store: Callable[..., StoreDetail | None],
) -> APIRouter:
    """Build the C04 router with the team's request-scoped lookup dependency.

    The dependency receives the path's store_id and applies the agreed access
    rules and customer visibility filters before returning customer-facing data.
    Return None for missing or hidden stores and propagate authentication errors.
    """
    router = APIRouter(prefix="/customer/stores", tags=["customer-discovery"])

    @router.get(
        "/{store_id}",
        response_model=StoreDetail,
        responses={404: {"description": "Store not found"}},
    )
    def get_store_detail(
        store_id: UUID,
        store: Annotated[StoreDetail | None, Depends(load_visible_store)],
    ) -> StoreDetail:
        if store is None or store.id != store_id:
            raise HTTPException(status_code=404, detail="Store not found")
        return store

    return router
