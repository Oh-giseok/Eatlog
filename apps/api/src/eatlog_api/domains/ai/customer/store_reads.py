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


def _page(rows, **metadata):
    """Separate five model candidates from the rest of the same public card list."""
    cards = rows[:discovery.CATALOG_CARD_LIMIT]
    preview = cards[:MAX_STORES]
    return dict(status="ok" if preview else "no_results", stores=preview,
                shown=len(preview), more_results=len(cards)>len(preview),
                card_count=len(cards), _card_tail=cards[MAX_STORES:], **metadata)


def _catalog_page(rows, **metadata):
    return _page([row.model_dump(mode="json") for row in rows[:discovery.CATALOG_CARD_LIMIT]],
                       **metadata)


def catalog_terms(query: str) -> list[str]:
    phrase = re.sub(r"(?:에|에서)?\s*예약(?:하고\s*싶(?:어|어요)|해\s*(?:줘|주세요))?[.!?]*$", "", query.strip())
    terms = []
    for word in phrase.split():
        word = re.sub(r"(?:에서|에)$", "", word.strip(".,?!"))
        if word in {"있는","근처","주변","인근","맛집","음식점","식당","매장","추천","찾아줘","찾아주세요",
                    "알려줘","알려주세요","추천해줘","추천해주세요","보여줘","검색","좀","해줘"}:
            continue
        word = re.sub(r"(?<=.)집$", "", word)
        if word and word not in terms:
            terms.append(word)
    return terms


def explicit_filters(message):
    """Recover only public catalog terms, never forward conversation text as a place query."""
    tokens = catalog_terms(message)
    if not tokens:
        return [], [], []
    with auth.connection() as conn:
        rows = conn.execute(f"""
            WITH {discovery.CATALOG_TERMS}
            SELECT word, cardinality(categories)>0 AS category, region AS area,
                EXISTS (SELECT FROM menu_items m JOIN stores s ON s.id=m.store_id
                    WHERE s.is_published AND s.status='active' AND m.is_active AND m.menu_kind IN ('food','side')
                    AND length(word)>=2 AND strpos(lower(m.name),word)>0) AS dish
            FROM terms ORDER BY array_position(%s::text[],word)""", (tokens,[t.lower() for t in tokens])).fetchall()
    zones, categories, dishes = [], [], []
    for row in rows:
        word = row['word']
        if row['category']:
            categories.append(word)
        elif row['area'] or (re.fullmatch(r'[가-힣a-zA-Z0-9]{2,20}역', word) and word not in ('지역','내역','광역','영역')):
            zones.append(word)
        elif row['dish']:
            dishes.append(word)
    return zones, categories, dishes


def price_limit(message):
    match = re.search(r"(?<![\d.])(?:(\d+)만)?(?:(\d)천)?(\d*)원(이하|미만)", re.sub(r"[\s,]", "", message))
    if match:
        amount = sum(int(part or 0) * unit for part, unit in zip(match.groups()[:3], (10000, 1000, 1)))
        if amount:
            return amount, match[4] == "이하"


def regional_listing(message, filters, selected_name=None):
    """A fresh area + catalog constraint is independent of the previous booking."""
    zones, categories, dishes = filters
    if not zones or not (categories or dishes or price_limit(message)):
        return False
    compact = "".join(message.split())
    if selected_name and "".join(selected_name.split()) in compact:
        return False
    return not re.search(r"이매장|그매장|거기|예약|웨이팅|영업시간|상세|리뷰", compact)


def align_search(name, args, filters, offered, message=""):
    """Keep explicit constraints through alternative model tool choices and retries."""
    zones, categories, dishes = filters
    region = args.get('region') or ''
    category = args.get('category') or ''
    station = next((word for word in zones if word.endswith('역')), None)
    limit = price_limit(message)
    if limit and name != 'search_public_menus_by_price' and 'search_public_menus_by_price' in offered:
        if args.get('latitude') is not None:
            raise ValueError("Cannot discard coordinates to apply a menu price limit")
        name = 'search_public_menus_by_price'
        query = args.get('query') or args.get('keyword') or ''
        query = re.sub(r'[\d,만천 ]+원\s*(?:이하|미만)', ' ', query).strip()
        args = dict(max_price=limit[0], inclusive=limit[1], query=query or None,
                    region=region or None, category=category or None)
    if name == 'search_public_menus_by_price':
        args = dict(args)
        if zones:
            args['region'] = station or ' '.join(zones)
        if len(categories) == 1:
            args['category'] = categories[0]
        query = args.get('query') or ''
        if limit:
            query = re.sub(r'[\d,만천 ]+원\s*(?:이하|미만)', ' ', query).strip()
        terms = catalog_terms(query)
        terms = [word for word in terms if word not in (args.get('category'), args.get('region'))]
        for word in dishes:
            if not any(word in term for term in terms):
                terms.append(word)
        if terms or args.get('query'):
            args['query'] = ' '.join(terms) or None
        return name, args
    if name == 'discover_public_stores' and args.get('latitude') is not None and not zones:
        return name, {**args, **({'category': categories[0]} if len(categories)==1 else {})}
    if name == 'discover_public_stores' and (not dishes or args.get('price_band')):
        args = dict(args)
        if zones:
            args.update(region=station or ' '.join(zones))
            args.pop('latitude', None)
            args.pop('longitude', None)
        if len(categories)==1:
            args['category'] = categories[0]
        return name, args
    if 'search_public_stores' not in offered or args.get('price_band'):
        return name, args
    query = args.get('query') or args.get('keyword') or ' '.join([region, category])
    terms = catalog_terms(query)
    if station:
        terms = [t for t in terms if not (t != station and (t.endswith('역') or t in station))]
    missing = [t for t in zones + categories + dishes if not any(t in term.lower() for term in terms)]
    if missing or station or name == 'discover_public_stores':
        query = ' '.join(dict.fromkeys([*missing, *terms]))
    return 'search_public_stores', {'query': query}


def search_public_stores(query: str) -> dict:
    terms = catalog_terms(query)
    # Literal store matches may contain spaces or end in 집. A single location
    # or cuisine must still consider the entire catalog, not just store names.
    literal = discovery.search_stores(query)
    exact = [r for r in literal if r.name.casefold() == query.casefold()]
    named = [r for r in literal if query.casefold() in r.name.casefold()]
    if exact and terms != [query] and not any(t.endswith("역") for t in terms):
        rows = exact
    elif named and terms == [query] and not any(explicit_filters(query)):
        rows = exact or named
    elif terms:
        rows = discovery.search_stores_terms(terms)
    else:
        rows = []
    return _catalog_page(rows, source="public_store_catalog", query=query)


def _located_stores(location: StoreDiscoveryQuery):
    """Apply all address components before the AI cap, preserving C01 coordinate order."""
    if not location.region:
        return discovery.discover_stores(location)
    parts = location.region.split()
    rows = discovery.discover_stores(location.model_copy(update={"region": parts[0]}))
    def matches(address: str) -> bool:
        tokens = re.split(r'[^가-힣A-Za-z0-9]+', address)
        return all(part in tokens if part.endswith("역") else part in address for part in parts)

    return [row for row in rows if matches(row.model_dump(mode="json")["address"])]


def discover_public_stores(location: StoreDiscoveryQuery) -> dict:
    """Reuse C01 published-store location/category rules, with a bounded AI result."""
    rows = _located_stores(location)
    return _catalog_page(rows, source="public_store_discovery",
                         distance_order=location.latitude is not None, price_band=location.price_band)


def search_public_menus_by_price(max_price: int, inclusive: bool, query: str | None = None,
                                 store_id: UUID | None = None, region: str | None = None,
                                 category: str | None = None) -> dict:
    """Published active KRW menus only; never infer external prices."""
    terms = catalog_terms(query or "")
    operator = '<=' if inclusive else '<'
    if category and not region:
        terms.append(category)
    # In a general category/budget search, surface qualifying signature dishes
    # before stores with only a lower-priced side. A dish search keeps price order.
    signature = bool(category and region and not terms and not store_id)
    menu_order = "m.is_representative DESC," if signature else ""
    rank_order = "has_signature DESC," if signature else ""
    eligible = None
    if region:
        eligible = [row.id for row in _located_stores(StoreDiscoveryQuery(region=region, category=category))]
    with auth.connection() as conn:
        rows = conn.execute(
            f"""WITH {discovery.catalog_matches(priced=True)}, matching AS (
                SELECT s.id,s.name,{discovery.public_address_sql('s')},{discovery.representative_category_sql('s.id')},
                       {discovery.representative_image_sql('s.id')},
                       m.name AS dish,m.current_price AS price,m.currency,m.menu_kind,m.menu_group,
                       m.is_best,m.is_representative,
                       bool_or(m.is_representative) OVER (PARTITION BY s.id) AS has_signature,
                       row_number() OVER (PARTITION BY s.id ORDER BY {menu_order} m.current_price,m.name,m.id) AS position
                FROM stores s JOIN menu_items m ON m.store_id=s.id
                WHERE s.status='active' AND s.is_published AND m.is_active AND m.menu_kind IN ('food','side')
                  AND m.currency='KRW' AND m.current_price {operator} %s
                  AND (%s::uuid IS NULL OR s.id=%s)
                  AND (%s::uuid[] IS NULL OR s.id=ANY(%s::uuid[]))
                  AND ({discovery.catalog_conditions(priced=True)}
                       OR lower(s.name)=lower(%s) AND NOT EXISTS (
                           SELECT FROM menu_items named WHERE named.store_id=s.id AND named.is_active
                           AND named.menu_kind IN ('food','side') AND strpos(lower(named.name),lower(%s))>0))
            ), ranked AS (
                SELECT *, dense_rank() OVER (ORDER BY {rank_order} name,id) AS store_rank FROM matching WHERE position<=11
            ) SELECT * FROM ranked WHERE store_rank<=%s ORDER BY store_rank,position""",
            (terms, max_price, store_id, store_id, eligible, eligible, query, query, discovery.CATALOG_CARD_LIMIT),
        ).fetchall()
    stores = {}
    for row in rows:
        store = stores.setdefault(row['id'], dict(id=str(row['id']), name=row['name'], address=row['address'],
                                  category=row['category'], thumbnail_url=row.get('thumbnail_url'), menu=[], menu_more_results=False))
        if row['position'] > MAX_MENU_ITEMS:
            store['menu_more_results'] = True
            continue
        store['menu'].append(dict(name=row['dish'], price=str(row['price']), currency=row['currency'],
                                  **{k:row[k] for k in ('menu_kind','menu_group','is_best','is_representative')}))
    return _page(list(stores.values()),source="public_store_catalog",
                       max_price=max_price,inclusive=inclusive,currency="KRW")


def catalog_cards(page):
    """Resolve only the two menu labels and booking flag needed by each public card."""
    from ...booking.reservation_reads import bookable_store_ids
    items = page["stores"]
    ids = [UUID(str(row["id"])) for row in items]
    menus = {}
    with auth.connection() as conn:
        bookable = bookable_store_ids(conn, ids)
        if "max_price" not in page:
            rows = conn.execute("""
                SELECT s.id, m.name, m.current_price::text AS price, m.currency,
                       m.menu_kind, m.menu_group, m.is_best, m.is_representative
                FROM stores s CROSS JOIN LATERAL (
                    SELECT * FROM menu_items mi WHERE mi.store_id=s.id AND mi.is_active
                      AND mi.menu_kind IN ('food','side')
                    ORDER BY EXISTS (SELECT FROM unnest(%s::text[]) term
                                     WHERE strpos(lower(mi.name),lower(term))>0) DESC,
                             mi.is_representative DESC,mi.is_best DESC,mi.menu_kind='food' DESC,mi.name,mi.id
                    LIMIT 2
                ) m WHERE s.id=ANY(%s::uuid[]) AND s.status='active' AND s.is_published
            """, (catalog_terms(page.get("query") or ""),ids)).fetchall()
            for row in rows:
                menus.setdefault(row["id"],[]).append({k:v for k,v in row.items() if k!="id"})
    cards = [dict(id=item["id"],name=item["name"],address=item["address"],category=item.get("category"),
                  image_url=item.get("thumbnail_url"),source="eatlog",booking_supported=key in bookable,
                  menu=item["menu"][:2] if "max_price" in page else menus.get(key,[]))
             for key,item in zip(ids,items)]
    # Preserve the initial model preview; never move unseen results ahead of it.
    if not page.get("distance_order"):
        cards[:MAX_STORES] = sorted(cards[:MAX_STORES],key=lambda card:not card["booking_supported"])
    return cards


def get_public_store_detail(store_id: UUID, *, menu_query: str = "") -> dict:
    row = discovery.load_store_detail(store_id)
    if row is None:
        return {"status": "not_found", "source": "public_store_catalog"}
    # The shared public detail service owns visibility and the underlying SQL.
    today = datetime.now(ZoneInfo(row.timezone)).date()
    exceptions = [item for item in row.hours_exceptions
                  if today <= item.service_date <= today + timedelta(days=EXCEPTION_DAYS)]
    terms = menu_query.casefold().split()
    menu = sorted(row.menu, key=lambda item: (
        not any(term in item.name.casefold() for term in terms),
        not item.is_representative, not item.is_best, item.menu_kind != "food"))
    return {
        "status": "ok",
        "source": "public_store_catalog",
        "store": {"id": str(row.id), "name": row.name,
                  "address": row.address, "introduction": row.introduction},
        "timezone": row.timezone, "image_urls": list(row.image_urls),
        "menu": [{"name": item.name, "description": item.description,
                  "price": str(item.price), "currency": item.currency,
                  "image_url": item.image_url, "menu_kind": item.menu_kind, "menu_group": item.menu_group,
                  "is_best": item.is_best, "is_representative": item.is_representative}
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
