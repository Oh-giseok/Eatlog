"""Audited virtual POS refunds for a single paid payment."""

import json
from decimal import Decimal
from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from eatlog_api import auth
from eatlog_api.domains import membership_benefits
from eatlog_api.domains.store_visit_writes import operation, visit_for_store


router = APIRouter(prefix="/stores/{store_id}/visits/{visit_id}/orders/{order_id}",
                   tags=["store-pos-refunds"])


class RefundRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=1000)
    order_item_id: UUID | None = None


class ItemRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=1000)


def conflict(code: str):
    raise HTTPException(409, detail={"code": code})


@router.post("/payments/{payment_id}/refunds", status_code=201)
def refund_payment(store_id: UUID, visit_id: UUID, order_id: UUID, payment_id: UUID,
                   request: RefundRequest,
                   account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(422, detail={"code": "REFUND_REASON_REQUIRED"})
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit_for_store(conn, store_id, visit_id)
        return record_payment_refund(conn, store_id, visit_id, order_id, payment_id, request, account["id"], now)


def record_payment_refund(conn, store_id, visit_id, order_id, payment_id, request, actor_id, now):
    reason = request.reason.strip()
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
                or existing["amount"] != request.amount or existing["reason"] != reason
                or existing["requested_order_item_id"] != request.order_item_id):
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
    allocations = conn.execute(
        """SELECT a.order_item_id,a.cash_amount-coalesce((
                    SELECT sum(r.amount) FROM payment_item_refunds r
                    WHERE (r.payment_id,r.order_item_id)=(a.payment_id,a.order_item_id)
                  ),0) AS refundable
           FROM payment_item_allocations a JOIN sales_order_items i ON i.id=a.order_item_id
           WHERE a.store_id=%s AND a.payment_id=%s ORDER BY i.created_at,i.id""",
        (store_id, payment_id),
    ).fetchall()
    if request.order_item_id is not None:
        if not allocations:
            conflict("REFUND_ITEM_ALLOCATION_UNAVAILABLE")
        allocations = [row for row in allocations if row["order_item_id"] == request.order_item_id]
        if not allocations or allocations[0]["refundable"] < request.amount:
            conflict("REFUND_EXCEEDS_ITEM_PAYMENT")
    refund_id = uuid4()
    conn.execute(
        """INSERT INTO payment_adjustments
           (id,store_id,payment_id,source_key,kind,amount,reason,occurred_at,recorded_by_account_id,
            requested_order_item_id)
           VALUES (%s,%s,%s,%s,'refund',%s,%s,%s,%s,%s)""",
        (refund_id, store_id, payment_id, request.source_key, request.amount,
         reason, now, actor_id, request.order_item_id),
    )
    if allocations:
        remaining = request.amount
        for allocation in allocations:
            amount = min(remaining, allocation["refundable"])
            if amount:
                conn.execute(
                    """INSERT INTO payment_item_refunds
                       (adjustment_id,payment_id,order_item_id,store_id,amount) VALUES (%s,%s,%s,%s,%s)""",
                    (refund_id, payment_id, allocation["order_item_id"], store_id, amount),
                )
            remaining -= amount
        if remaining:
            conflict("REFUND_ITEM_ALLOCATION_MISMATCH")
    membership_benefits.apply_refund_benefits(
        conn, store_id=store_id, payment_id=payment_id, adjustment_id=refund_id,
        payment_amount=payment["amount"], cumulative_refunded=refunded + request.amount,
        now=now,
    )
    return {"refund_id": refund_id, "payment_id": payment_id,
            "amount": request.amount.quantize(Decimal("0.01")), "currency": payment["currency"],
            "occurred_at": now}


@router.post("/items/{order_item_id}/refunds", status_code=201)
def refund_order_item(store_id: UUID, visit_id: UUID, order_id: UUID, order_item_id: UUID,
                      request: ItemRefundRequest,
                      account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(422, detail={"code": "REFUND_REASON_REQUIRED"})
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit_for_store(conn, store_id, visit_id)
        item = conn.execute(
            """SELECT 1 FROM sales_order_items WHERE store_id=%s AND visit_id=%s AND order_id=%s AND id=%s""",
            (store_id, visit_id, order_id, order_item_id),
        ).fetchone()
        if item is None:
            raise HTTPException(404, detail={"code": "ORDER_ITEM_NOT_FOUND"})
        fingerprint = {"item_id": str(order_item_id), "reason": reason, "amount":
                       str(request.amount.quantize(Decimal("0.01"))) if request.amount is not None else None}
        existing = conn.execute(
            "SELECT request_fingerprint,result FROM pos_item_refund_requests WHERE store_id=%s AND source_key=%s",
            (store_id, request.source_key),
        ).fetchone()
        if existing:
            if existing["request_fingerprint"] != fingerprint:
                conflict("REFUND_SOURCE_KEY_CONFLICT")
            return existing["result"]
        portions = conn.execute(
            """SELECT p.id AS payment_id,p.currency,a.cash_amount-coalesce((
                        SELECT sum(r.amount) FROM payment_item_refunds r
                        WHERE (r.payment_id,r.order_item_id,r.store_id)=(a.payment_id,a.order_item_id,a.store_id)
                      ),0) AS refundable
               FROM payment_item_allocations a JOIN payments p ON (p.id,p.store_id)=(a.payment_id,a.store_id)
               WHERE a.store_id=%s AND a.order_id=%s AND a.order_item_id=%s AND p.status='paid'
               ORDER BY p.paid_at,p.id FOR UPDATE OF p""",
            (store_id, order_id, order_item_id),
        ).fetchall()
        if not portions:
            conflict("REFUND_ITEM_ALLOCATION_UNAVAILABLE")
        available = sum(row["refundable"] for row in portions)
        amount = available if request.amount is None else request.amount
        if not amount or amount > available:
            conflict("REFUND_EXCEEDS_ITEM_PAYMENT")
        request_id = uuid4()
        remaining = amount
        refunds = []
        for row in portions:
            portion = min(remaining, row["refundable"])
            if portion:
                line_request = RefundRequest(
                    source_key=f"item:{uuid5(NAMESPACE_URL, f'{request_id}:{row["payment_id"]}')}",
                    amount=portion, reason=reason, order_item_id=order_item_id,
                )
                refunds.append(record_payment_refund(conn, store_id, visit_id, order_id, row["payment_id"],
                                                     line_request, account["id"], now))
                remaining -= portion
        result = json.loads(json.dumps({
            "order_item_id": order_item_id, "amount": amount.quantize(Decimal("0.01")),
            "refundable_amount": (available - amount).quantize(Decimal("0.01")),
            "currency": portions[0]["currency"], "refunds": refunds,
        }, default=str))
        conn.execute(
            """INSERT INTO pos_item_refund_requests
               (id,store_id,order_id,order_item_id,source_key,request_fingerprint,result)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (request_id, store_id, order_id, order_item_id, request.source_key, Jsonb(fingerprint), Jsonb(result)),
        )
        return result
