"""M06/M08 store walk-in seating, departure and virtual POS writes."""

from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from psycopg import errors

from eatlog_api import auth
from eatlog_api.domains.booking import booking_schedule, booking_storage
from eatlog_api.domains.store_reservation_writes import conflict


router = APIRouter(prefix="/stores/{store_id}/visits", tags=["store-visits-pos"])
MAX_OCCUPANCY_END = datetime(9999, 12, 31, 0, 0, tzinfo=UTC)


class WalkInRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    table_id: UUID
    party_size: int = Field(gt=0)
    verified_store_customer_id: UUID | None = None


class VisitState(BaseModel):
    visit_id: UUID
    store_id: UUID
    status: str
    table_id: UUID
    verified_store_customer_id: UUID | None = None


class OrderItemRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: int = Field(gt=0)
    unit_price: Decimal = Field(ge=0, decimal_places=2)
    discount_amount: Decimal = Field(default=Decimal(0), ge=0, decimal_places=2)

    @model_validator(mode="after")
    def discount_fits(self):
        if self.discount_amount > self.quantity * self.unit_price:
            raise ValueError("Discount exceeds item price")
        return self


class OrderRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    currency: str = Field(default="KRW", min_length=3, max_length=3)
    items: list[OrderItemRequest] = Field(min_length=1)


class PaymentRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0, decimal_places=2)
    method_code: str = Field(min_length=1, max_length=120)


def authorize(conn, account_id: UUID, store_id: UUID, permission: str) -> None:
    staff = conn.execute(
        """SELECT ss.role_code,ss.permissions FROM store_staff ss
           JOIN stores s ON s.id=ss.store_id JOIN accounts a ON a.id=ss.account_id
           WHERE ss.account_id=%s AND ss.store_id=%s AND ss.status='active'
             AND ss.ended_at IS NULL AND s.status='active' AND a.status='active'
           FOR SHARE OF ss,s,a""",
        (account_id, store_id),
    ).fetchone()
    if not staff:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})
    permissions = staff["permissions"] if isinstance(staff["permissions"], dict) else {}
    if staff["role_code"] != "owner" and permissions.get(permission) is not True:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})


@contextmanager
def operation(store_id: UUID, account_id: UUID, permission: str):
    try:
        with auth.connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
            authorize(conn, account_id, store_id, permission)
            now = conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]
            yield conn, now
    except errors.ExclusionViolation as exc:
        raise conflict("TABLE_UNAVAILABLE") from exc


def visit_for_store(conn, store_id: UUID, visit_id: UUID):
    visit = conn.execute(
        "SELECT * FROM visits WHERE id=%s AND store_id=%s FOR UPDATE", (visit_id, store_id),
    ).fetchone()
    if visit is None:
        raise HTTPException(404, detail={"code": "VISIT_NOT_FOUND"})
    return visit


def visit_state(conn, visit) -> VisitState:
    allocation = conn.execute(
        """SELECT resource_id FROM seat_allocations WHERE store_id=%s AND visit_id=%s
           ORDER BY created_at DESC,id LIMIT 1""",
        (visit["store_id"], visit["id"]),
    ).fetchone()
    customer = conn.execute(
        """SELECT store_customer_id FROM visit_customers
           WHERE store_id=%s AND visit_id=%s AND party_role='primary' LIMIT 1""",
        (visit["store_id"], visit["id"]),
    ).fetchone()
    if allocation is None:
        raise conflict("VISIT_ALLOCATION_MISSING")
    return VisitState(
        visit_id=visit["id"], store_id=visit["store_id"], status=visit["status"],
        table_id=allocation["resource_id"],
        verified_store_customer_id=customer["store_customer_id"] if customer else None,
    )


@router.post("/walk-in", response_model=VisitState, status_code=201)
def seat_walk_in(
    store_id: UUID, request: WalkInRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> VisitState:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        previous = conn.execute(
            """SELECT * FROM visits WHERE store_id=%s AND entry_channel='walk_in' AND source_key=%s
               FOR UPDATE""",
            (store_id, request.source_key),
        ).fetchone()
        if previous:
            result = visit_state(conn, previous)
            if (previous["party_size"] != request.party_size or result.table_id != request.table_id
                    or result.verified_store_customer_id != request.verified_store_customer_id):
                raise conflict("WALK_IN_SOURCE_KEY_CONFLICT")
            return result
        if not any(
            opened <= now < closed and not any(b_start <= now < b_end for b_start, b_end in breaks)
            for _, opened, closed, breaks in booking_schedule.operating_windows(conn, store_id, now)
        ):
            raise conflict("STORE_NOT_OPEN_FOR_SEATING")
        plan_id = booking_schedule.published_plan_id(conn, store_id, now)
        plan = booking_storage.load_registered_floor_plan(
            conn, store_id=store_id, floor_plan_id=plan_id,
            starts_at=now, ends_at=MAX_OCCUPANCY_END, party_size=request.party_size,
        )
        if plan is None or not any(t.table_id == request.table_id and t.is_available for t in plan.tables):
            raise conflict("TABLE_UNAVAILABLE")
        if request.verified_store_customer_id:
            customer = conn.execute(
                """SELECT id FROM store_customers WHERE id=%s AND store_id=%s AND status='active'
                   FOR SHARE""",
                (request.verified_store_customer_id, store_id),
            ).fetchone()
            if customer is None:
                raise conflict("STORE_CUSTOMER_NOT_VERIFIED")
        visit_id = uuid4()
        conn.execute(
            """INSERT INTO visits(id,store_id,party_size,entry_channel,source_key,arrived_at,status)
               VALUES (%s,%s,%s,'walk_in',%s,%s,'arrived')""",
            (visit_id, store_id, request.party_size, request.source_key, now),
        )
        conn.execute(
            """INSERT INTO seat_allocations
               (id,store_id,resource_id,floor_plan_id,visit_id,starts_at,ends_at,occupied_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,'infinity',%s,'occupied')""",
            (uuid4(), store_id, request.table_id, plan_id, visit_id, now, now),
        )
        if request.verified_store_customer_id:
            conn.execute(
                """INSERT INTO visit_customers
                   (id,store_id,visit_id,store_customer_id,party_role,confirmed_by_account_id,confirmed_at)
                   VALUES (%s,%s,%s,%s,'primary',%s,%s)""",
                (uuid4(), store_id, visit_id, request.verified_store_customer_id, account["id"], now),
            )
        conn.execute(
            """INSERT INTO visit_events
               (id,visit_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (%s,%s,%s,'walk_in_seated','arrived',%s)""",
            (uuid4(), visit_id, account["id"], now),
        )
        return VisitState(
            visit_id=visit_id, store_id=store_id, status="arrived", table_id=request.table_id,
            verified_store_customer_id=request.verified_store_customer_id,
        )


@router.post("/{visit_id}/depart", response_model=VisitState)
def depart_visit(
    store_id: UUID, visit_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> VisitState:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        if visit["completed_at"] is not None:
            return visit_state(conn, visit)
        if visit["status"] != "arrived":
            raise conflict("VISIT_STATE_CONFLICT")
        allocations = conn.execute(
            """UPDATE seat_allocations SET is_blocking=false,status='released',released_at=%s,
                      ends_at=%s
               WHERE store_id=%s AND visit_id=%s AND is_blocking RETURNING id""",
            (now, now, store_id, visit_id),
        ).fetchall()
        if not allocations:
            raise conflict("VISIT_ALLOCATION_MISSING")
        conn.execute(
            "UPDATE visits SET status='completed',completed_at=%s WHERE id=%s AND store_id=%s",
            (now, visit_id, store_id),
        )
        conn.execute(
            """INSERT INTO visit_events
               (id,visit_id,actor_account_id,event_type,from_status,to_status,occurred_at)
               VALUES (%s,%s,%s,'visit_departed','arrived','completed',%s)""",
            (uuid4(), visit_id, account["id"], now),
        )
        return visit_state(conn, {**visit, "status": "completed", "completed_at": now})


@router.get("/{visit_id}")
def get_visit_detail(
    store_id: UUID, visit_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "visits.read") as (conn, _):
        visit = visit_for_store(conn, store_id, visit_id)
        orders = conn.execute(
            """SELECT id,status,currency,net_amount,ordered_at FROM sales_orders
               WHERE store_id=%s AND visit_id=%s ORDER BY ordered_at,id""",
            (store_id, visit_id),
        ).fetchall()
        linked_orders = []
        for order in orders:
            payments = conn.execute(
                """SELECT id,amount,currency,method_code,status,paid_at FROM payments
                   WHERE store_id=%s AND order_id=%s ORDER BY paid_at,id""",
                (store_id, order["id"]),
            ).fetchall()
            linked_orders.append({**order, "payments": payments})
        return {"visit": visit_state(conn, visit), "orders": linked_orders}


@router.post("/{visit_id}/orders", status_code=201)
def create_order(
    store_id: UUID, visit_id: UUID, request: OrderRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        gross = sum((item.quantity * item.unit_price for item in request.items), Decimal(0))
        discount = sum((item.discount_amount for item in request.items), Decimal(0))
        net = gross - discount
        existing = conn.execute(
            """SELECT * FROM sales_orders WHERE store_id=%s AND origin='virtual_pos' AND source_key=%s
               FOR UPDATE""",
            (store_id, request.source_key),
        ).fetchone()
        if existing:
            items = conn.execute(
                """SELECT name_snapshot,quantity,unit_price,discount_amount
                   FROM sales_order_items WHERE store_id=%s AND order_id=%s ORDER BY created_at,id""",
                (store_id, existing["id"]),
            ).fetchall()
            stored_items = sorted(
                (row["name_snapshot"], row["quantity"], row["unit_price"], row["discount_amount"])
                for row in items
            )
            requested_items = sorted(
                (item.name, Decimal(item.quantity), item.unit_price, item.discount_amount)
                for item in request.items
            )
            same_items = stored_items == requested_items
            if (existing["visit_id"] != visit_id or existing["currency"] != request.currency
                    or existing["gross_amount"] != gross or existing["discount_amount"] != discount
                    or not same_items):
                raise conflict("ORDER_SOURCE_KEY_CONFLICT")
            return {"order_id": existing["id"], "visit_id": visit_id, "net_amount": existing["net_amount"]}
        if visit["status"] != "arrived":
            raise conflict("VISIT_STATE_CONFLICT")
        if net <= 0:
            raise conflict("ORDER_TOTAL_INVALID")
        order_id = uuid4()
        conn.execute(
            """INSERT INTO sales_orders
               (id,store_id,visit_id,origin,source_key,ordered_at,status,currency,
                gross_amount,discount_amount,net_amount)
               VALUES (%s,%s,%s,'virtual_pos',%s,%s,'placed',%s,%s,%s,%s)""",
            (order_id, store_id, visit_id, request.source_key, now, request.currency, gross, discount, net),
        )
        for item in request.items:
            conn.execute(
                """INSERT INTO sales_order_items
                   (id,store_id,visit_id,order_id,name_snapshot,quantity,unit_price,
                    discount_amount,line_amount,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'ordered')""",
                (uuid4(), store_id, visit_id, order_id, item.name, item.quantity, item.unit_price,
                 item.discount_amount, item.quantity * item.unit_price - item.discount_amount),
            )
        return {"order_id": order_id, "visit_id": visit_id, "net_amount": net}


@router.post("/{visit_id}/orders/{order_id}/payments", status_code=201)
def record_payment(
    store_id: UUID, visit_id: UUID, order_id: UUID, request: PaymentRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit_for_store(conn, store_id, visit_id)
        order = conn.execute(
            "SELECT * FROM sales_orders WHERE id=%s AND store_id=%s AND visit_id=%s FOR UPDATE",
            (order_id, store_id, visit_id),
        ).fetchone()
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND"})
        existing = conn.execute(
            "SELECT * FROM payments WHERE store_id=%s AND source_key=%s FOR UPDATE",
            (store_id, request.source_key),
        ).fetchone()
        if existing:
            if (existing["order_id"] != order_id or existing["amount"] != request.amount
                    or existing["method_code"] != request.method_code):
                raise conflict("PAYMENT_SOURCE_KEY_CONFLICT")
            return {"payment_id": existing["id"], "order_id": order_id, "visit_id": visit_id}
        paid = conn.execute(
            "SELECT coalesce(sum(amount),0) AS amount FROM payments WHERE store_id=%s AND order_id=%s AND status='paid'",
            (store_id, order_id),
        ).fetchone()["amount"]
        if paid + request.amount > order["net_amount"]:
            raise conflict("PAYMENT_EXCEEDS_ORDER")
        payment_id = uuid4()
        conn.execute(
            """INSERT INTO payments
               (id,store_id,order_id,source_key,amount,currency,method_code,status,paid_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'paid',%s)""",
            (payment_id, store_id, order_id, request.source_key, request.amount,
             order["currency"], request.method_code, now),
        )
        if paid + request.amount == order["net_amount"]:
            conn.execute(
                "UPDATE sales_orders SET status='paid' WHERE id=%s AND store_id=%s",
                (order_id, store_id),
            )
        return {"payment_id": payment_id, "order_id": order_id, "visit_id": visit_id}
