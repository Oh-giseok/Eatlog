from collections.abc import Callable
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .store_search import StoreSearchResult


class StoreDiscoveryQuery(BaseModel):
    region: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None
    latitude: Annotated[float, Field(ge=-90, le=90)] | None = None
    longitude: Annotated[float, Field(ge=-180, le=180)] | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    price_band: Literal["up_to_30000", "30000_to_50000", "50000_to_100000", "100000_and_up"] | None = None

    @model_validator(mode="after")
    def validate_location(self) -> Self:
        if self.region is not None:
            if self.latitude is not None or self.longitude is not None:
                raise ValueError("Use a region or coordinates")
        elif self.latitude is None or self.longitude is None:
            raise ValueError("Provide a region or both coordinates")
        return self


type DiscoverStores = Callable[[StoreDiscoveryQuery], list[StoreSearchResult]]


def create_store_discovery_router(
    get_discover_stores: Callable[..., DiscoverStores],
) -> APIRouter:
    """Connect C01 to the agreed visible-store and location lookup."""
    router = APIRouter(prefix="/customer/discovery", tags=["customer-discovery"])

    @router.get("/stores")
    def discover_stores(
        location: Annotated[StoreDiscoveryQuery, Query()],
        discover: Annotated[DiscoverStores, Depends(get_discover_stores)],
    ) -> list[StoreSearchResult]:
        return discover(location)

    return router
