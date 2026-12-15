from uuid import UUID

from fastapi import APIRouter

from ... import auth
from .store_detail import HoursException, StoreDetail, create_store_detail_router
from .store_discovery import DiscoverStores, StoreDiscoveryQuery, create_store_discovery_router
from .store_search import StoreSearch, StoreSearchResult, create_store_search_router


# 고객 목록·검색 카드의 대표 음식 종류: 매장에 가장 먼저 연결된 활성 분류 하나. 없으면 NULL.
def representative_category_sql(store_id_column: str) -> str:
    return f"""(SELECT fc.name FROM store_food_categories AS sfc
               JOIN food_categories AS fc ON fc.id = sfc.food_category_id
              WHERE sfc.store_id = {store_id_column} AND fc.status = 'active'
              ORDER BY sfc.created_at, sfc.id LIMIT 1) AS category"""


def representative_image_sql(store_id_column: str) -> str:
    return f"""(SELECT '/customer/store-images/' || si.asset_id || '/thumb'
               FROM store_images AS si JOIN media_assets AS a
                 ON (a.id, a.store_id) = (si.asset_id, si.store_id)
              WHERE si.store_id = {store_id_column} AND si.display_order = 0
                AND a.status = 'ready' LIMIT 1) AS thumbnail_url"""


def search_stores(keyword: str) -> list[StoreSearchResult]:
    """Search published catalog entries by literal store or menu name."""
    with auth.connection() as conn:
        rows = conn.execute(
            f"""
            SELECT s.id, s.name, s.address, {representative_category_sql('s.id')},
                   {representative_image_sql('s.id')}
            FROM stores AS s
            WHERE s.status = 'active' AND s.is_published
              AND (
                  strpos(lower(s.name), lower(%s)) > 0
                  OR EXISTS (
                      SELECT 1 FROM menu_items AS m
                      WHERE m.store_id = s.id AND m.is_active
                        AND strpos(lower(m.name), lower(%s)) > 0
                  )
              )
            ORDER BY s.name, s.id
            """,
            (keyword, keyword),
        ).fetchall()
    return [StoreSearchResult.model_validate(row) for row in rows]


def search_stores_terms(terms: list[str]) -> list[StoreSearchResult]:
    """All requested terms must match a public store's name, address or active menu."""
    with auth.connection() as conn:
        rows = conn.execute(
            f"""SELECT s.id,s.name,s.address,{representative_category_sql('s.id')},
                       {representative_image_sql('s.id')} FROM stores s
               WHERE s.status='active' AND s.is_published
                 AND NOT EXISTS (
                   SELECT 1 FROM unnest(%s::text[]) AS term(value)
                   WHERE strpos(lower(s.name),lower(term.value))=0
                     AND strpos(lower(s.address),lower(term.value))=0
                     AND NOT EXISTS (
                       SELECT 1 FROM store_food_categories sfc JOIN food_categories fc ON fc.id=sfc.food_category_id
                       WHERE sfc.store_id=s.id AND fc.status='active' AND strpos(lower(fc.name),lower(term.value))>0)
                     AND NOT EXISTS (
                       SELECT 1 FROM menu_items m
                       WHERE m.store_id=s.id AND m.is_active
                         AND strpos(lower(m.name),lower(term.value))>0))
               ORDER BY s.name,s.id LIMIT 6""", (terms,),
        ).fetchall()
    return [StoreSearchResult.model_validate(row) for row in rows]


def get_store_search() -> StoreSearch:
    return search_stores


def representative_price_filter(store_id_column: str) -> str:
    return f"""AND EXISTS (
        SELECT 1 FROM menu_items m WHERE m.store_id={store_id_column} AND m.is_representative
          AND CASE WHEN m.current_price <= 30000 THEN 'up_to_30000'
                   WHEN m.current_price < 50000 THEN '30000_to_50000'
                   WHEN m.current_price < 100000 THEN '50000_to_100000'
                   ELSE '100000_and_up' END = %s
    )"""


def discover_stores(location: StoreDiscoveryQuery) -> list[StoreSearchResult]:
    price_params = (location.price_band,) if location.price_band is not None else ()
    with auth.connection() as conn:
        if location.region is not None:
            rows = conn.execute(
                f"""SELECT id, name, address, {representative_category_sql('stores.id')},
                           {representative_image_sql('stores.id')} FROM stores
                   WHERE status = 'active' AND is_published AND strpos(address, %s) > 0
                     AND (%s::text IS NULL OR EXISTS (
                         SELECT 1 FROM store_food_categories AS sfc
                         JOIN food_categories AS fc ON fc.id = sfc.food_category_id
                         WHERE sfc.store_id = stores.id AND lower(fc.name) = lower(%s)
                     ) OR EXISTS (
                         SELECT 1 FROM menu_items AS mi
                         JOIN food_categories AS fc ON fc.id = mi.food_category_id
                         WHERE mi.store_id = stores.id AND mi.is_active AND lower(fc.name) = lower(%s)
                     ))
                   {representative_price_filter('stores.id') if price_params else ''}
                   ORDER BY name, id""",
                (location.region, location.category, location.category, location.category, *price_params),
            ).fetchall()
        else:
            # The cosine of angular distance orders points from nearest to farthest.
            rows = conn.execute(
                f"""WITH nearby AS (
                       SELECT id, name, address, sin(radians(%s)) * sin(radians(latitude))
                         + cos(radians(%s)) * cos(radians(latitude))
                           * cos(radians(longitude - %s)) AS closeness
                       FROM stores WHERE status = 'active' AND is_published AND latitude IS NOT NULL AND longitude IS NOT NULL
                   )
                   SELECT id, name, address, {representative_category_sql('nearby.id')},
                          {representative_image_sql('nearby.id')} FROM nearby
                   WHERE closeness >= cos(5.0 / 6371.0088)
                     AND (%s::text IS NULL OR EXISTS (
                         SELECT 1 FROM store_food_categories AS sfc
                         JOIN food_categories AS fc ON fc.id = sfc.food_category_id
                         WHERE sfc.store_id = nearby.id AND lower(fc.name) = lower(%s)
                     ) OR EXISTS (
                         SELECT 1 FROM menu_items AS mi
                         JOIN food_categories AS fc ON fc.id = mi.food_category_id
                         WHERE mi.store_id = nearby.id AND mi.is_active AND lower(fc.name) = lower(%s)
                     ))
                   {representative_price_filter('nearby.id') if price_params else ''}
                   ORDER BY closeness DESC, id""",
                (location.latitude, location.latitude, location.longitude, location.category, location.category, location.category, *price_params),
            ).fetchall()
    return [StoreSearchResult.model_validate(row) for row in rows]


def get_discover_stores() -> DiscoverStores:
    return discover_stores


def load_store_detail(store_id: UUID) -> StoreDetail | None:
    with auth.connection() as conn:
        store = conn.execute(
            """SELECT s.id,s.name,s.introduction,s.address,s.latitude,s.longitude,s.timezone,
                      coalesce(p.reservation_enabled,false) AS reservation_enabled,
                      coalesce(p.waitlist_enabled,false) AS waitlist_enabled
               FROM stores s LEFT JOIN LATERAL (
                   SELECT reservation_enabled,waitlist_enabled FROM operating_policies
                   WHERE store_id=s.id AND effective_from<=statement_timestamp()
                     AND (effective_to IS NULL OR statement_timestamp()<effective_to)
                   ORDER BY effective_from DESC,id DESC LIMIT 1
               ) p ON true
               WHERE s.id = %s AND s.status = 'active' AND s.is_published""", (store_id,),
        ).fetchone()
        if store is None:
            return None
        menu = conn.execute(
            """SELECT m.id, m.name, m.description, m.current_price AS price, m.currency, m.is_representative,
                      m.menu_kind,m.menu_group,m.is_best,
                      CASE WHEN a.id IS NOT NULL AND a.status='ready'
                           THEN '/customer/menu-images/' || a.id || '/thumb'
                           ELSE NULL END AS image_url
               FROM menu_items m LEFT JOIN media_assets a
                 ON (a.id,a.store_id)=(m.image_asset_id,m.store_id)
               WHERE m.store_id = %s AND m.is_active AND m.menu_kind IN ('food','side')
               ORDER BY m.name, m.id""", (store_id,),
        ).fetchall()
        hours = conn.execute(
            """SELECT weekday, period_kind AS kind, starts_at, ends_at, crosses_midnight
               FROM operating_hours WHERE store_id = %s ORDER BY weekday, starts_at, id""", (store_id,),
        ).fetchall()
        exceptions = conn.execute(
            """SELECT service_date, is_closed, starts_at, ends_at FROM operating_exceptions
               WHERE store_id = %s ORDER BY service_date, starts_at, id""", (store_id,),
        ).fetchall()
        images = conn.execute(
            """SELECT '/customer/store-images/' || si.asset_id || '/full' AS image_url
               FROM store_images si JOIN media_assets a
                 ON (a.id,a.store_id)=(si.asset_id,si.store_id)
               WHERE si.store_id=%s AND a.status='ready'
               ORDER BY si.display_order""", (store_id,),
        ).fetchall()
    return StoreDetail.model_validate({
        **store, "menu": menu, "weekly_hours": hours,
        "image_urls": [row["image_url"] for row in images],
        "hours_exceptions": [HoursException.model_validate({
            "service_date": row["service_date"],
            "is_closed": row["is_closed"],
            "periods": [{
                "kind": "override", "starts_at": row["starts_at"], "ends_at": row["ends_at"],
                "crosses_midnight": row["ends_at"] < row["starts_at"],
            }] if row["starts_at"] is not None else [],
        }) for row in exceptions],
    })


router = APIRouter()
router.include_router(create_store_search_router(get_store_search))
router.include_router(create_store_discovery_router(get_discover_stores))
router.include_router(create_store_detail_router(load_store_detail))
