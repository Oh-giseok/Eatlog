"""Audited virtual POS refunds for a single paid payment."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from eatlog_api import auth
from eatlog_api.domains import membership_benefits
from eatlog_api.domains.store_visit_writes import operation


router = APIRouter(prefix="/stores/{store_id}/visits/{visit_id}/orders/{order_id}/payments",
                   tags=["store-pos-refunds"])


class RefundRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=1000)


def conflict(code: str):
    raise HTTPException(409, detail={"code": code})


@router.post("/{payment_id}/refunds", status_code=201)
def refund_payment(store_id: UUID, visit_id: UUID, order_id: UUID, payment_id: UUID,
                   request: RefundRequest,
                   account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(422, detail={"code": "REFUND_REASON_REQUIRED"})
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        payment = conn.execute(
            """SELECT p.id,p.store_id,p.order_id,p.amount,p.currency,p.status
               FROM payments p JOIN sales_orders o
                 ON (o.id,o.store_id)=(p.order_id,p.store_id)
               WHERE p.id=%s AND p.store_id=%s AND p.order_id=%s AND o.visit_id=%s
               FOR UPDATE OF p""",
            (payment_id, store_id, order_id, visit_id),
        ).fetchone()
        if payment is None:
            raise HTTPException(404, detail={"code": "PAYMENT_NOT_FOUND"})
        existing = conn.execute(
            "SELECT * FROM payment_adjustments WHERE store_id=%s AND source_key=%s FOR UPDATE",
            (store_id, request.source_key),
        ).fetchone()
        if existing:
            if (existing["payment_id"] != payment_id or existing["kind"] != "refund"
                    or existing["amount"] != request.amount or existing["reason"] != reason):
                conflict("REFUND_SOURCE_KEY_CONFLICT")
            return {"refund_id": existing["id"], "payment_id": payment_id,
                    "amount": existing["amount"], "currency": payment["currency"],
                    "occurred_at": existing["occurred_at"]}
        if payment["status"] != "paid":
            conflict("PAYMENT_NOT_PAID")
        refunded = conn.execute(
            """SELECT coalesce(sum(amount),0) AS amount FROM payment_adjustments
               WHERE store_id=%s AND payment_id=%s AND kind='refund'""",
            (store_id, payment_id),
        ).fetchone()["amount"]
        if refunded + request.amount > payment["amount"]:
            conflict("REFUND_EXCEEDS_PAYMENT")
        refund_id = uuid4()
        conn.execute(
            """INSERT INTO payment_adjustments
               (id,store_id,payment_id,source_key,kind,amount,reason,occurred_at,recorded_by_account_id)
               VALUES (%s,%s,%s,%s,'refund',%s,%s,%s,%s)""",
            (refund_id, store_id, payment_id, request.source_key, request.amount,
             reason, now, account["id"]),
        )
        membership_benefits.apply_refund_benefits(
            conn, store_id=store_id, payment_id=payment_id, adjustment_id=refund_id,
            payment_amount=payment["amount"], cumulative_refunded=refunded + request.amount,
            now=now,
        )
        return {"refund_id": refund_id, "payment_id": payment_id,
                "amount": request.amount, "currency": payment["currency"],
                "occurred_at": now}
