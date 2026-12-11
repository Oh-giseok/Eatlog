"""Atomic store-membership benefit accounting for virtual POS payments/refunds."""

from decimal import Decimal, ROUND_DOWN
from uuid import UUID, uuid4

from fastapi import HTTPException


def conflict(code: str):
    raise HTTPException(409, detail={"code": code})


def member_for_participant(conn, store_id: UUID, visit_customer_id: UUID | None):
    if visit_customer_id is None:
        return None
    return conn.execute(
        """SELECT m.* FROM visit_customers vc JOIN store_memberships m
             ON (m.store_customer_id,m.store_id)=(vc.store_customer_id,vc.store_id)
           WHERE vc.id=%s AND vc.store_id=%s AND m.status='active' FOR UPDATE OF m""",
        (visit_customer_id, store_id),
    ).fetchone()


def points_balance(conn, store_id: UUID, member_id: UUID) -> int:
    return conn.execute(
        "SELECT coalesce(sum(points_delta),0) AS balance FROM points_ledger WHERE store_id=%s AND membership_id=%s",
        (store_id, member_id),
    ).fetchone()["balance"]


def planned_discount(conn, *, store_id: UUID, order: dict, member: dict | None,
                     cash_amount: Decimal, coupon_id: UUID | None,
                     points_spent: int, now, checkout_cash_amount: Decimal | None = None) -> int:
    if not coupon_id and not points_spent:
        return 0
    if member is None:
        conflict("MEMBERSHIP_REQUIRED_FOR_BENEFIT")
    if order["currency"] != "KRW":
        conflict("BENEFIT_KRW_ONLY")
    coupon_discount = 0
    if coupon_id:
        coupon = conn.execute(
            "SELECT * FROM issued_coupons WHERE id=%s AND store_id=%s AND membership_id=%s FOR UPDATE",
            (coupon_id, store_id, member["id"]),
        ).fetchone()
        if (coupon is None or coupon["status"] != "available" or coupon["valid_from"] > now
                or coupon["expires_at"] <= now):
            conflict("COUPON_UNAVAILABLE")
        coupon_discount = coupon["discount_amount"]
        minimum = coupon["minimum_payment_amount"]
        if order["gross_amount"] < Decimal(minimum) or cash_amount + points_spent + coupon_discount < minimum:
            conflict("COUPON_MINIMUM_NOT_MET")
    if points_spent:
        if points_spent % 100:
            conflict("POINTS_INVALID_INCREMENT")
        if points_spent > points_balance(conn, store_id, member["id"]):
            conflict("INSUFFICIENT_POINTS")
        portion = (cash_amount if checkout_cash_amount is None else checkout_cash_amount) + Decimal(points_spent)
        if points_spent > int((portion * Decimal("0.10")).to_integral_value(rounding=ROUND_DOWN)):
            conflict("POINTS_EXCEED_PAYMENT_LIMIT")
    return points_spent + coupon_discount


def apply_payment_benefits(conn, *, store_id: UUID, member: dict | None,
                           payment_id: UUID, cash_amount: Decimal,
                           coupon_id: UUID | None, points_spent: int, now) -> None:
    if member is None:
        return
    earn_rate = conn.execute(
        "SELECT membership_earn_rate_bps FROM stores WHERE id=%s", (store_id,),
    ).fetchone()["membership_earn_rate_bps"]
    earned = int((cash_amount * earn_rate / 10000).to_integral_value(rounding=ROUND_DOWN))
    if coupon_id:
        updated = conn.execute(
            """UPDATE issued_coupons SET status='used',used_payment_id=%s
               WHERE id=%s AND store_id=%s AND membership_id=%s
                 AND status='available' AND valid_from<=%s AND expires_at>%s RETURNING discount_amount""",
            (payment_id, coupon_id, store_id, member["id"], now, now),
        ).fetchone()
        if updated is None:
            conflict("COUPON_UNAVAILABLE")
    conn.execute(
        """INSERT INTO payment_benefits
           (payment_id,store_id,membership_id,coupon_id,coupon_discount,points_spent,points_earned,earn_rate_bps)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (payment_id, store_id, member["id"], coupon_id, updated["discount_amount"] if coupon_id else 0,
         points_spent, earned, earn_rate),
    )
    if points_spent:
        conn.execute(
            """INSERT INTO points_ledger
               (id,store_id,membership_id,payment_id,event_type,points_delta,occurred_at)
               VALUES (%s,%s,%s,%s,'spent',%s,%s)""",
            (uuid4(), store_id, member["id"], payment_id, -points_spent, now),
        )
    if earned:
        conn.execute(
            """INSERT INTO points_ledger
               (id,store_id,membership_id,payment_id,event_type,points_delta,occurred_at)
               VALUES (%s,%s,%s,%s,'earned',%s,%s)""",
            (uuid4(), store_id, member["id"], payment_id, earned, now),
        )


def apply_refund_benefits(conn, *, store_id: UUID, payment_id: UUID,
                          adjustment_id: UUID, payment_amount: Decimal,
                          cumulative_refunded: Decimal, now) -> None:
    benefit = conn.execute(
        "SELECT * FROM payment_benefits WHERE payment_id=%s AND store_id=%s FOR UPDATE",
        (payment_id, store_id),
    ).fetchone()
    if benefit is None:
        return
    for original, event_type, direction in (
        (benefit["points_earned"], "earn_reversed", -1),
        (benefit["points_spent"], "spend_restored", 1),
    ):
        if original == 0:
            continue
        target = (original if cumulative_refunded == payment_amount else
                  int((Decimal(original) * cumulative_refunded / payment_amount)
                      .to_integral_value(rounding=ROUND_DOWN)))
        previous = conn.execute(
            """SELECT coalesce(sum(abs(l.points_delta)),0) AS points
               FROM points_ledger l JOIN payment_adjustments a ON a.id=l.adjustment_id
               WHERE l.store_id=%s AND a.payment_id=%s AND l.event_type=%s""",
            (store_id, payment_id, event_type),
        ).fetchone()["points"]
        difference = target - previous
        if difference > 0:
            conn.execute(
                """INSERT INTO points_ledger
                   (id,store_id,membership_id,adjustment_id,event_type,points_delta,occurred_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (uuid4(), store_id, benefit["membership_id"], adjustment_id,
                 event_type, direction * difference, now),
            )
    if benefit["coupon_id"] and cumulative_refunded == payment_amount:
        coupon = conn.execute(
            """SELECT c.campaign_id,c.expires_at,s.status AS campaign_status,
                      s.cancelled_by_account_id
               FROM issued_coupons c LEFT JOIN store_campaigns s
                 ON (s.id,s.store_id)=(c.campaign_id,c.store_id)
               WHERE c.id=%s AND c.store_id=%s AND c.used_payment_id=%s FOR UPDATE OF c""",
            (benefit["coupon_id"], store_id, payment_id),
        ).fetchone()
        if coupon and coupon["expires_at"] > now:
            if coupon["campaign_status"] == "cancelled":
                conn.execute(
                    """UPDATE issued_coupons SET status='revoked',used_payment_id=NULL,
                              revoked_at=%s,revoked_by_account_id=%s
                       WHERE id=%s AND store_id=%s AND used_payment_id=%s""",
                    (now, coupon["cancelled_by_account_id"], benefit["coupon_id"], store_id, payment_id),
                )
            else:
                conn.execute(
                    """UPDATE issued_coupons SET status='available',used_payment_id=NULL
                       WHERE id=%s AND store_id=%s AND used_payment_id=%s""",
                    (benefit["coupon_id"], store_id, payment_id),
                )
