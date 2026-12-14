"""Customer-owned reads for explicitly linked store memberships and benefits."""

from typing import Annotated

from fastapi import APIRouter, Depends

from eatlog_api import auth
from eatlog_api.domains.membership_benefits import points_balance


router = APIRouter(prefix="/customer/me", tags=["customer-membership-benefits"])


@router.get("/memberships")
def my_memberships(account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn:
        rows = conn.execute(
            """SELECT m.id AS membership_id,m.store_id,s.name AS store_name,
                      m.joined_at,s.membership_earn_rate_bps
               FROM store_memberships m
               JOIN store_customers sc ON (sc.id,sc.store_id)=(m.store_customer_id,m.store_id)
               JOIN stores s ON s.id=m.store_id
               WHERE sc.current_account_id=%s AND sc.status='active'
                 AND m.status='active' AND s.status='active'
               ORDER BY s.name,m.id""",
            (account["id"],),
        ).fetchall()
        return {"memberships": [
            {**row, "points_balance": points_balance(conn, row["store_id"], row["membership_id"])}
            for row in rows
        ]}


@router.get("/coupons")
def my_coupons(account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn:
        rows = conn.execute(
            """SELECT c.id AS coupon_id,c.store_id,s.name AS store_name,c.membership_id,
                      c.kind,c.name,c.discount_amount,c.minimum_payment_amount,
                      c.campaign_id,c.valid_from,c.expires_at,c.issued_at,
                      CASE WHEN c.status='used' THEN 'used'
                           WHEN c.expires_at<=statement_timestamp() THEN 'expired'
                           WHEN c.valid_from>statement_timestamp() THEN 'upcoming'
                           ELSE 'available' END AS display_status
               FROM issued_coupons c
               JOIN store_memberships m ON (m.id,m.store_id)=(c.membership_id,c.store_id)
               JOIN store_customers sc ON (sc.id,sc.store_id)=(m.store_customer_id,m.store_id)
               JOIN stores s ON s.id=c.store_id
               WHERE sc.current_account_id=%s AND sc.status='active'
                 AND m.status='active' AND s.status='active' AND c.status<>'revoked'
               ORDER BY c.issued_at DESC,c.id DESC LIMIT 100""",
            (account["id"],),
        ).fetchall()
        return {"coupons": rows}


@router.get("/campaigns")
def my_store_campaigns(account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn:
        rows = conn.execute(
            """SELECT c.id AS campaign_id,c.store_id,s.name AS store_name,c.title,
                      c.description,c.starts_at,c.ends_at,
                      (SELECT i.id FROM issued_coupons i
                       JOIN store_memberships m ON (m.id,m.store_id)=(i.membership_id,i.store_id)
                       JOIN store_customers sc ON (sc.id,sc.store_id)=(m.store_customer_id,m.store_id)
                       WHERE i.campaign_id=c.id AND i.store_id=c.store_id
                         AND i.status<>'revoked' AND m.status='active'
                         AND sc.current_account_id=%s AND sc.status='active'
                       LIMIT 1) AS my_coupon_id
               FROM store_campaigns c
               JOIN stores s ON s.id=c.store_id
               WHERE c.audience='store_membership' AND c.status='active'
                 AND c.app_visible AND c.ends_at>statement_timestamp()
                 AND s.status='active' AND s.is_published
                 AND (
                     EXISTS (
                         SELECT 1 FROM store_memberships m
                         JOIN store_customers sc
                           ON (sc.id,sc.store_id)=(m.store_customer_id,m.store_id)
                         WHERE m.store_id=c.store_id AND m.status='active'
                           AND sc.current_account_id=%s AND sc.status='active'
                     )
                     OR EXISTS (
                         SELECT 1 FROM customer_store_interests si
                         JOIN customer_store_promotion_consents pc
                           ON (pc.account_id,pc.store_id)=(si.account_id,si.store_id)
                         WHERE si.store_id=c.store_id AND si.account_id=%s
                           AND pc.withdrawn_at IS NULL
                     )
                 )
               ORDER BY c.starts_at DESC,c.id DESC LIMIT 100""",
            (account["id"], account["id"], account["id"]),
        ).fetchall()
        return {"campaigns": rows}
