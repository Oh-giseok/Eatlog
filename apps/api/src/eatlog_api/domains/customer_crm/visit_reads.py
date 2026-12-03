from uuid import UUID

from ... import auth
from ..booking.reservation_reads import require_customer_account_id
from .visit_history import VisitHistoryEntry, VisitHistoryLookup, create_visit_history_router


def load_visit_history(account_id: UUID) -> list[VisitHistoryEntry]:
    # Until historical linking is agreed, only expose visits explicitly confirmed by this account.
    with auth.connection() as conn:
        rows = conn.execute(
            """
            SELECT v.id, v.store_id, s.name AS store_name, v.arrived_at AS visited_at,
                   coalesce(menu.items, '[]'::jsonb) AS menu_items
            FROM visit_customers AS vc
            JOIN store_customers AS sc ON (sc.id, sc.store_id) = (vc.store_customer_id, vc.store_id)
            JOIN visits AS v ON (v.id, v.store_id) = (vc.visit_id, vc.store_id)
            JOIN stores AS s ON s.id = v.store_id
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object('name', item.name_snapshot) ORDER BY item.id) AS items
                FROM item_customer_attributions AS a
                JOIN sales_order_items AS item
                  ON (item.id, item.store_id, item.visit_id) = (a.order_item_id, a.store_id, a.visit_id)
                WHERE (a.visit_customer_id, a.store_id, a.visit_id) = (vc.id, vc.store_id, vc.visit_id)
            ) AS menu ON true
            WHERE sc.current_account_id = %s AND vc.confirmed_by_account_id = sc.current_account_id
            ORDER BY v.arrived_at DESC, v.id
            """,
            (account_id,),
        ).fetchall()
    return [VisitHistoryEntry.model_validate(row) for row in rows]


def get_visit_history_lookup() -> VisitHistoryLookup:
    return load_visit_history


router = create_visit_history_router(require_customer_account_id, get_visit_history_lookup)
