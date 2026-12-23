from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field


class StoreSearchResult(BaseModel):
    id: UUID
    name: str
    address: str
    category: str | None = None
    thumbnail_url: str | None = None
    visit_purposes: list[str] = Field(default_factory=list)


type StoreSearch = Callable[[str], list[StoreSearchResult]]


def create_store_search_router(
    get_store_search: Callable[..., StoreSearch],
) -> APIRouter:
    """Build the C02 endpoint with a request-scoped customer search function.

    The supplied function searches visible stores by store or menu name under
    the agreed access, matching, and result limit rules.
    """
    router = APIRouter(prefix="/customer/stores", tags=["customer-discovery"])

    @router.get("", response_model=list[StoreSearchResult])
    def search_stores(
        q: Annotated[str, Query(pattern=r"\S", description="Store or menu name")],
        search: Annotated[StoreSearch, Depends(get_store_search)],
    ) -> list[StoreSearchResult]:
        return search(q.strip())

    return router
