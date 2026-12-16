from uuid import UUID

from ... import auth
from ..booking.reservation_reads import require_customer_account_id
from ..discovery.store_reads import representative_image_sql
from .visit_history import VisitHistoryEntry, VisitHistoryLookup, create_visit_history_router


def load_visit_history(account_id: UUID) -> list[VisitHistoryEntry]:
    # The staff actor and the customer are different identities. The immutable
    # confirmation snapshot prevents a later store-customer link from exposing
    # visits that predate that link.
    with auth.connection() as conn:
        rows = conn.execute(
            f"""
            SELECT v.id, v.store_id, s.name AS store_name, v.arrived_at AS visited_at,
                   {representative_image_sql("CASE WHEN s.status='active' AND s.is_published THEN s.id END")},
                   coalesce(menu.items, '[]'::jsonb) AS menu_items,
                   coalesce(paid.totals, '[]'::jsonb) AS personal_payments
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
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object('currency', t.currency, 'amount', t.amount::text)
                                 ORDER BY t.currency) AS totals
                FROM (
                    SELECT p.currency,sum(p.amount - coalesce(refunds.amount,0)) AS amount
                    FROM payment_customer_attributions pca
                    JOIN payments p ON p.id=pca.payment_id
                    LEFT JOIN LATERAL (
                        SELECT sum(amount) AS amount FROM payment_adjustments
                        WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
                    ) AS refunds ON true
                    WHERE pca.visit_customer_id=vc.id AND pca.visit_id=vc.visit_id
                      AND pca.store_id=vc.store_id AND p.status='paid'
                    GROUP BY p.currency
                ) AS t
            ) AS paid ON true
            WHERE sc.current_account_id = %s
              AND vc.account_id_at_confirmation = %s
            ORDER BY v.arrived_at DESC, v.id
            """,
            (account_id, account_id),
        ).fetchall()
    return [VisitHistoryEntry.model_validate(row) for row in rows]


def get_visit_history_lookup() -> VisitHistoryLookup:
    return load_visit_history


router = create_visit_history_router(require_customer_account_id, get_visit_history_lookup)
