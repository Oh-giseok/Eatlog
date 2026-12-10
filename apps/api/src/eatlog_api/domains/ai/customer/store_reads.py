"""Bounded public catalog results; visibility stays in the shared discovery service."""

from uuid import UUID
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

from eatlog_api import auth
from ...discovery import store_reads as discovery
from ...discovery.store_discovery import StoreDiscoveryQuery

MAX_STORES = 5
MAX_MENU_ITEMS = 10
MAX_WEEKLY_HOURS = 70
MAX_HOURS_EXCEPTIONS = 14
EXCEPTION_DAYS = 30


def search_public_stores(query: str) -> dict:
    # Keep the literal name first (including registered names ending in 집).
    rows = discovery.search_stores(query)
    if not rows:
        phrase = re.sub(r"(?:에|에서)?\s*예약(?:하고\s*싶(?:어|어요)|해\s*(?:줘|주세요))?[.!?]*$", "", query.strip())
        terms = []
        for token in phrase.split():
            token = re.sub(r"(?:에서|에)$", "", token)
            if token in {"있는", "근처", "맛집", "음식점", "식당", "추천", "찾아줘", "찾아주세요", "알려줘", "알려주세요"}:
                continue
            token = re.sub(r"(?<=.)집$", "", token)
            if token:
                terms.append(token)
        if terms:
            rows = discovery.search_stores_terms(terms)
    return {
        "status": "ok" if rows else "no_results",
        "source": "public_store_catalog",
        "query": query,
        "stores": [row.model_dump(mode="json") for row in rows[:MAX_STORES]],
        "shown": min(len(rows), MAX_STORES),
        "more_results": len(rows) > MAX_STORES,
    }


def discover_public_stores(location: StoreDiscoveryQuery) -> dict:
    """Reuse C01 published-store location/category rules, with a bounded AI result."""
    rows = discovery.discover_stores(location)
    return {"status": "ok" if rows else "no_results", "source": "public_store_discovery",
            "stores": [row.model_dump(mode="json") for row in rows[:MAX_STORES]],
            "shown": min(len(rows), MAX_STORES), "more_results": len(rows) > MAX_STORES}


def search_public_menus_by_price(max_price: int, inclusive: bool, query: str | None = None,
                                 store_id: UUID | None = None, region: str | None = None,
                                 category: str | None = None) -> dict:
    """Published active KRW menus only; never infer external prices."""
    term = query.strip() if query else None
    operator = '<=' if inclusive else '<'
    if category and not region:
        raise ValueError("A region is required for category discovery")
    eligible = None
    if region:
        eligible = [row.id for row in discovery.discover_stores(StoreDiscoveryQuery(region=region, category=category))]
    with auth.connection() as conn:
        stores = conn.execute(
            f"""SELECT s.id,s.name,s.address FROM stores s
                  WHERE s.status='active' AND s.is_published AND (%s::uuid IS NULL OR s.id=%s)
                    AND (%s::uuid[] IS NULL OR s.id=ANY(%s::uuid[])) AND EXISTS (
                    SELECT 1 FROM menu_items m WHERE m.store_id=s.id AND m.is_active
                      AND m.currency='KRW' AND m.current_price {operator} %s
                      AND (%s::text IS NULL OR strpos(lower(m.name),lower(%s))>0
                           OR strpos(lower(s.name),lower(%s))>0
                           OR strpos(lower(s.address),lower(%s))>0))
                  ORDER BY s.name,s.id LIMIT %s""",
            (store_id, store_id, eligible, eligible, max_price, term, term, term, term, MAX_STORES + 1),
        ).fetchall()
        visible = []
        for store in stores[:MAX_STORES]:
            menu = conn.execute(
                f"""SELECT name,current_price AS price,currency FROM menu_items
                      WHERE store_id=%s AND is_active AND currency='KRW'
                        AND current_price {operator} %s
                        AND (%s::text IS NULL OR strpos(lower(name),lower(%s))>0
                             OR strpos(lower(%s),lower(%s))>0
                             OR strpos(lower(%s),lower(%s))>0)
                      ORDER BY current_price,name,id LIMIT 11""",
                (store['id'], max_price, term, term, store['name'], term, store['address'], term),
            ).fetchall()
            visible.append({"id": str(store['id']), "name": store['name'], "address": store['address'],
                            "menu": [{"name": item['name'], "price": str(item['price']),
                                      "currency": item['currency']} for item in menu[:10]],
                            "menu_more_results": len(menu) > 10})
    return {"status": "ok" if visible else "no_results", "source": "public_store_catalog",
            "max_price": max_price, "inclusive": inclusive, "currency": "KRW",
            "stores": visible, "shown": len(visible), "more_results": len(stores) > MAX_STORES}


def get_public_store_detail(store_id: UUID, *, menu_query: str = "") -> dict:
    row = discovery.load_store_detail(store_id)
    if row is None:
        return {"status": "not_found", "source": "public_store_catalog"}
    # The shared public detail service owns visibility and the underlying SQL.
    today = datetime.now(ZoneInfo(row.timezone)).date()
    exceptions = [item for item in row.hours_exceptions
                  if today <= item.service_date <= today + timedelta(days=EXCEPTION_DAYS)]
    terms = menu_query.casefold().split()
    menu = sorted(row.menu, key=lambda item: not any(term in item.name.casefold() for term in terms)) if terms else row.menu
    return {
        "status": "ok",
        "source": "public_store_catalog",
        "store": {"id": str(row.id), "name": row.name,
                  "address": row.address, "introduction": row.introduction},
        "timezone": row.timezone, "image_urls": list(row.image_urls),
        "menu": [{"name": item.name, "description": item.description,
                  "price": str(item.price), "currency": item.currency,
                  "image_url": item.image_url}
                 for item in menu[:MAX_MENU_ITEMS]],
        "menu_more_results": len(row.menu) > MAX_MENU_ITEMS,
        "cheapest_menu": [{"name": m.name, "price": str(m.price), "currency": m.currency} for m in sorted((m for m in row.menu if m.currency == "KRW" and m.price is not None), key=lambda m: m.price)[:1]],
        "weekly_hours": [item.model_dump(mode="json") for item in row.weekly_hours[:MAX_WEEKLY_HOURS]],
        "weekly_hours_more_results": len(row.weekly_hours) > MAX_WEEKLY_HOURS,
        "hours_exceptions": [{"service_date": item.service_date.isoformat(),
                              "is_closed": item.is_closed,
                              "periods": [period.model_dump(mode="json") for period in item.periods]}
                             for item in exceptions[:MAX_HOURS_EXCEPTIONS]],
        "exceptions_window_days": EXCEPTION_DAYS,
        "exceptions_more_results": len(exceptions) > MAX_HOURS_EXCEPTIONS,
    }
