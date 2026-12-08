"""Bounded public catalog results; visibility stays in the shared discovery service."""

from uuid import UUID
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

from ...discovery import store_reads as discovery

MAX_STORES = 5
MAX_MENU_ITEMS = 10
MAX_WEEKLY_HOURS = 70
MAX_HOURS_EXCEPTIONS = 14
EXCEPTION_DAYS = 30


def search_public_stores(query: str) -> dict:
    terms = [part for part in re.split(r"\s+", query.strip())
             if part not in {"맛집", "음식점", "식당", "추천", "찾아줘", "찾아주세요", "알려줘", "알려주세요"}]
    rows = discovery.search_stores_terms(terms) if len(terms) > 1 or (terms and terms[0] != query.strip()) else discovery.search_stores(query)
    return {
        "status": "ok" if rows else "no_results",
        "source": "public_store_catalog",
        "query": query,
        "stores": [row.model_dump(mode="json") for row in rows[:MAX_STORES]],
        "shown": min(len(rows), MAX_STORES),
        "more_results": len(rows) > MAX_STORES,
    }


def get_public_store_detail(store_id: UUID) -> dict:
    row = discovery.load_store_detail(store_id)
    if row is None:
        return {"status": "not_found", "source": "public_store_catalog"}
    # The shared public detail service owns visibility and the underlying SQL.
    today = datetime.now(ZoneInfo(row.timezone)).date()
    exceptions = [item for item in row.hours_exceptions
                  if today <= item.service_date <= today + timedelta(days=EXCEPTION_DAYS)]
    return {
        "status": "ok",
        "source": "public_store_catalog",
        "store": {"id": str(row.id), "name": row.name,
                  "address": row.address, "introduction": row.introduction},
        "menu": [{"name": item.name, "description": item.description,
                  "price": str(item.price), "currency": item.currency,
                  "image_url": item.image_url}
                 for item in row.menu[:MAX_MENU_ITEMS]],
        "menu_more_results": len(row.menu) > MAX_MENU_ITEMS,
        "weekly_hours": [item.model_dump(mode="json") for item in row.weekly_hours[:MAX_WEEKLY_HOURS]],
        "weekly_hours_more_results": len(row.weekly_hours) > MAX_WEEKLY_HOURS,
        "hours_exceptions": [{"service_date": item.service_date.isoformat(),
                              "is_closed": item.is_closed,
                              "periods": [period.model_dump(mode="json") for period in item.periods]}
                             for item in exceptions[:MAX_HOURS_EXCEPTIONS]],
        "exceptions_window_days": EXCEPTION_DAYS,
        "exceptions_more_results": len(exceptions) > MAX_HOURS_EXCEPTIONS,
    }
