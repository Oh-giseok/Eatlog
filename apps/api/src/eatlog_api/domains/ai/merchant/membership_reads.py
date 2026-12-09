"""Store-scoped membership READ for an explicitly selected CRM customer.

The existing membership detail and points-balance services own the current
summary. Ledger, coupon and payment-benefit rows are bounded projections of
the 0024 tables; no account is inferred from a name or telephone number.
"""

from uuid import UUID

from .... import auth
from ... import membership_benefits, store_memberships
from ...store_visit_writes import authorize


def selected_customer_membership(account_id: UUID, store_id: UUID, customer_id: UUID) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        member = conn.execute(
            "SELECT id FROM store_memberships WHERE store_id=%s AND store_customer_id=%s",
            (store_id, customer_id),
        ).fetchone()
        if member is None:
            return {"status": "not_found", "basis": "explicit_store_customer_id_only"}
        member_id = member["id"]
        summary = store_memberships.public_member(conn, store_id, member_id)
        balance = membership_benefits.points_balance(conn, store_id, member_id)
        points = conn.execute(
            """SELECT id,event_type,points_delta,occurred_at
               FROM points_ledger WHERE store_id=%s AND membership_id=%s
               ORDER BY occurred_at DESC,id DESC LIMIT 21""",
            (store_id, member_id),
        ).fetchall()
        coupons = conn.execute(
            """SELECT id,kind,status,issued_at,expires_at,used_payment_id
               FROM issued_coupons WHERE store_id=%s AND membership_id=%s
               ORDER BY issued_at DESC,id DESC LIMIT 21""",
            (store_id, member_id),
        ).fetchall()
        benefits = conn.execute(
            """SELECT pb.payment_id,pb.coupon_discount,pb.points_spent,pb.points_earned,
                      pb.created_at,p.currency
               FROM payment_benefits pb JOIN payments p
                 ON (p.id,p.store_id)=(pb.payment_id,pb.store_id)
               WHERE pb.store_id=%s AND pb.membership_id=%s
               ORDER BY pb.created_at DESC,pb.payment_id DESC LIMIT 21""",
            (store_id, member_id),
        ).fetchall()
    return {"status": "ok", "customer_ref": str(customer_id),
            "member_status": summary["status"], "joined_at": summary["joined_at"],
            "points_balance": balance, "available_coupon_count": summary["available_coupons"],
            "points": [{key: row[key] for key in ("id", "event_type", "points_delta", "occurred_at")}
                       for row in points[:20]], "points_more_results": len(points) > 20,
            "coupons": [{key: row[key] for key in ("id", "kind", "status", "issued_at", "expires_at", "used_payment_id")}
                        for row in coupons[:20]], "coupons_more_results": len(coupons) > 20,
            "benefits": [dict(row) for row in benefits[:20]], "benefits_more_results": len(benefits) > 20,
            "basis": "explicit_store_customer_id_only"}
