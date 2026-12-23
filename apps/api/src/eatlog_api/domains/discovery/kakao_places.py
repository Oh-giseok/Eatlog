"""Live Kakao place search alongside EatLog's own published stores.

Kakao place details are returned to the requesting browser only. They are not
persisted or cached by this module.
"""

import os
from collections.abc import Callable
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .store_reads import matches_region, search_stores
from .store_search import StoreSearchResult


KAKAO_SEARCH_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


class PlaceSearchItem(BaseModel):
    source: Literal["eatlog", "kakao"]
    id: str
    name: str
    address: str
    category: str | None = None
    place_url: str | None = None
    phone: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    thumbnail_url: str | None = None
    visit_purposes: list[str] = Field(default_factory=list)


class PlaceSearchResponse(BaseModel):
    items: list[PlaceSearchItem]
    next_page: int | None = None
    external_error: str | None = None


def search_kakao_places(keyword: str, page: int, size: int) -> tuple[list[PlaceSearchItem], bool]:
    # A Kakao REST API key can be shared with Kakao Login if Kakao Map is
    # enabled for that app. An independent map app can override the key.
    key = os.environ.get("EATLOG_KAKAO_LOCAL_REST_API_KEY") or os.environ.get("EATLOG_KAKAO_CLIENT_ID")
    if not key:
        raise HTTPException(503, detail={"code": "KAKAO_LOCAL_NOT_CONFIGURED"})
    try:
        with httpx.Client(timeout=5, follow_redirects=False) as client:
            response = client.get(
                KAKAO_SEARCH_URL,
                headers={"Authorization": f"KakaoAK {key}"},
                params={"query": keyword, "category_group_code": "FD6", "page": page, "size": size},
            )
            response.raise_for_status()
            payload = response.json()
        documents = payload["documents"]
        is_end = payload["meta"]["is_end"]
        if not isinstance(documents, list) or not isinstance(is_end, bool):
            raise ValueError("Invalid Kakao search response")
        items = [PlaceSearchItem(
            source="kakao",
            id=str(place["id"]),
            name=str(place["place_name"]),
            address=str(place.get("road_address_name") or place["address_name"]),
            category=str(place.get("category_name") or ""),
            place_url=str(place["place_url"]),
            phone=place.get("phone") or None,
            latitude=place.get("y") or None,
            longitude=place.get("x") or None,
        ) for place in documents if place.get("category_group_code") == "FD6"]
        return items, not is_end
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        code = ("KAKAO_LOCAL_NOT_AUTHORIZED" if status in (401, 403)
                else "KAKAO_LOCAL_RATE_LIMITED" if status == 429
                else "KAKAO_LOCAL_UNAVAILABLE")
        raise HTTPException(503 if status in (401, 403, 429) else 502,
                            detail={"code": code}) from exc
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        # Never expose provider response bodies or credentials to the caller.
        raise HTTPException(502, detail={"code": "KAKAO_LOCAL_UNAVAILABLE"}) from exc


def create_place_search_router(
    local_search: Callable[[str], list[StoreSearchResult]] = search_stores,
    kakao_search: Callable[[str, int, int], tuple[list[PlaceSearchItem], bool]] = search_kakao_places,
) -> APIRouter:
    router = APIRouter(prefix="/customer/places", tags=["customer-discovery"])

    @router.get("/search", response_model=PlaceSearchResponse)
    def search_places(
        response: Response,
        q: Annotated[str, Query(min_length=1, max_length=100, pattern=r"\S")],
        page: Annotated[int, Query(ge=1, le=45)] = 1,
        size: Annotated[int, Query(ge=1, le=15)] = 10,
        region: Annotated[str | None, Query(max_length=100)] = None,
    ) -> PlaceSearchResponse:
        response.headers["Cache-Control"] = "no-store"
        keyword = q.strip()
        area = " ".join((region or "").split())
        if area == "전국":
            area = ""
        own = ([PlaceSearchItem(source="eatlog", id=str(store.id), name=store.name,
                                address=store.address, category=store.category,
                                thumbnail_url=store.thumbnail_url, visit_purposes=store.visit_purposes)
                for store in local_search(keyword) if matches_region(store.address, area)]
               if page == 1 else [])
        try:
            scoped = f"{area} {keyword}" if area and not keyword.startswith(area + " ") else keyword
            external, has_more = kakao_search(scoped, page, size)
            external_error = None
        except HTTPException as exc:
            external, has_more = [], False
            external_error = exc.detail.get("code", "KAKAO_LOCAL_UNAVAILABLE")
        # Exclude exact same name/address from Kakao results when the store is
        # already operated in EatLog. This comparison is request-local only.
        own_keys = {(store.name.casefold(), store.address.casefold()) for store in own}
        external = [place for place in external
                    if matches_region(place.address, area)
                    and (place.name.casefold(), place.address.casefold()) not in own_keys]
        return PlaceSearchResponse(items=own + external,
                                   next_page=page + 1 if has_more and page < 45 else None,
                                   external_error=external_error)

    return router


router = create_place_search_router()
