"""M06/M08 store walk-in seating, departure and virtual POS writes."""

from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from psycopg import errors
from psycopg.types.json import Jsonb

from eatlog_api import auth
from eatlog_api.domains import membership_benefits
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
    model_config = ConfigDict(extra="forbid")
    menu_item_id: UUID
    quantity: int = Field(gt=0, le=9_999_999)


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    items: list[OrderItemRequest] = Field(min_length=1)


class OrderChangeRequest(OrderRequest):
    pass


class OrderCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)


class PaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method_code: str = Field(min_length=1, max_length=120)
    visit_customer_id: UUID | None = None
    points_to_use: int = Field(default=0, ge=0)
    coupon_id: UUID | None = None


def authorize(conn, account_id: UUID, store_id: UUID, permission: str):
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
    return staff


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


def priced_menu_items(conn, store_id: UUID, items: list[OrderItemRequest]):
    menu_items = []
    for item in items:
        menu = conn.execute(
            """SELECT id,name,current_price,currency FROM menu_items
               WHERE id=%s AND store_id=%s AND is_active FOR SHARE""",
            (item.menu_item_id, store_id),
        ).fetchone()
        if menu is None:
            raise conflict("MENU_ITEM_UNAVAILABLE")
        menu_items.append((item, menu))
    currency = menu_items[0][1]["currency"]
    if any(menu["currency"] != currency for _, menu in menu_items):
        raise conflict("ORDER_CURRENCY_MISMATCH")
    gross = sum((item.quantity * menu["current_price"] for item, menu in menu_items), Decimal(0))
    if gross <= 0 or gross > Decimal("9999999999.99"):
        raise conflict("ORDER_TOTAL_INVALID")
    return menu_items, currency, gross


def insert_order_items(conn, store_id: UUID, visit_id: UUID, order_id: UUID, menu_items):
    for item, menu in menu_items:
        conn.execute(
            """INSERT INTO sales_order_items
               (id,store_id,visit_id,order_id,menu_item_id,name_snapshot,quantity,unit_price,
                discount_amount,line_amount,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0,%s,'ordered')""",
            (uuid4(), store_id, visit_id, order_id, item.menu_item_id, menu["name"], item.quantity,
             menu["current_price"], item.quantity * menu["current_price"]),
        )


def order_snapshot(conn, order_id: UUID, store_id: UUID) -> dict:
    order = conn.execute(
        """SELECT id,visit_id,status,currency,gross_amount,discount_amount,net_amount
           FROM sales_orders WHERE id=%s AND store_id=%s""", (order_id, store_id),
    ).fetchone()
    items = conn.execute(
        """SELECT id,coalesce(menu_item_id,menu_item_id_snapshot) AS menu_item_id,
                  name_snapshot,quantity,unit_price,discount_amount,
                  line_amount,status FROM sales_order_items
           WHERE order_id=%s AND store_id=%s ORDER BY created_at,id""",
        (order_id, store_id),
    ).fetchall()
    attributions = conn.execute(
        """SELECT a.order_item_id,a.visit_customer_id,a.attributed_quantity,a.attribution_kind
           FROM item_customer_attributions a JOIN sales_order_items i
             ON (i.id,i.store_id)=(a.order_item_id,a.store_id)
           WHERE i.order_id=%s AND i.store_id=%s ORDER BY a.created_at,a.id""",
        (order_id, store_id),
    ).fetchall()
    return {
        "order_id": str(order["id"]), "visit_id": str(order["visit_id"]),
        "status": order["status"], "currency": order["currency"],
        "gross_amount": str(order["gross_amount"]),
        "discount_amount": str(order["discount_amount"]),
        "net_amount": str(order["net_amount"]),
        "items": [{"id": str(item["id"]), "menu_item_id": str(item["menu_item_id"]),
                   "name": item["name_snapshot"], "quantity": str(item["quantity"]),
                   "unit_price": str(item["unit_price"]),
                   "discount_amount": str(item["discount_amount"]),
                   "line_amount": str(item["line_amount"]), "status": item["status"]}
                  for item in items],
        "item_customer_attributions": [
            {"order_item_id": str(row["order_item_id"]),
             "visit_customer_id": str(row["visit_customer_id"]),
             "attributed_quantity": str(row["attributed_quantity"]) if row["attributed_quantity"] is not None else None,
             "attribution_kind": row["attribution_kind"]}
            for row in attributions
        ],
    }


def change_fingerprint(event_type: str, items: list[OrderItemRequest] | None = None) -> dict:
    return {"event_type": event_type,
            "items": sorted([{"menu_item_id": str(item.menu_item_id), "quantity": item.quantity}
                             for item in items], key=lambda row: (row["menu_item_id"], row["quantity"]))
            if items is not None else []}


def existing_change(conn, store_id: UUID, order_id: UUID, source_key: str,
                    event_type: str, fingerprint: dict) -> dict | None:
    event = conn.execute(
        "SELECT order_id,event_type,request_fingerprint,after_snapshot FROM sales_order_events "
        "WHERE store_id=%s AND source_key=%s FOR UPDATE",
        (store_id, source_key),
    ).fetchone()
    if event is None:
        return None
    if (event["order_id"] != order_id or event["event_type"] != event_type
            or event["request_fingerprint"] != fingerprint):
        raise conflict("ORDER_CHANGE_SOURCE_KEY_CONFLICT")
    return {key: event["after_snapshot"][key]
            for key in ("order_id", "visit_id", "status", "net_amount", "currency")}


def save_order_change(conn, store_id: UUID, order_id: UUID, actor_id: UUID,
                      event_type: str, source_key: str, fingerprint: dict,
                      before: dict, after: dict, now: datetime):
    conn.execute(
        """INSERT INTO sales_order_events
           (id,store_id,order_id,actor_account_id,event_type,source_key,
            request_fingerprint,before_snapshot,after_snapshot,occurred_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (uuid4(), store_id, order_id, actor_id, event_type, source_key,
         Jsonb(fingerprint), Jsonb(before), Jsonb(after), now),
    )


@router.get("/tables")
def list_pos_tables(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    with operation(store_id, account["id"], "seating.manage") as (conn, _):
        return [dict(row) for row in conn.execute(
            """SELECT r.id AS table_id,r.label,r.min_capacity,r.max_capacity,
                      f.canvas_width,f.canvas_height,
                      p.x,p.y,p.width,p.height,p.rotation,p.shape_code,
                      current_visit.visit_id,current_visit.party_size AS current_party_size,
                      EXISTS(
                        SELECT 1 FROM seat_allocations a
                        WHERE a.store_id=r.store_id AND a.resource_id=r.id
                          AND a.is_blocking AND a.starts_at<=statement_timestamp()
                          AND a.ends_at>statement_timestamp()
                      ) AS is_blocked,
                      current_visit.visit_id IS NOT NULL AS is_occupied
               FROM floor_plan_versions f
               JOIN floor_plan_placements p ON (p.floor_plan_id,p.store_id)=(f.id,f.store_id)
               JOIN seating_resources r ON (r.id,r.store_id)=(p.resource_id,p.store_id)
               LEFT JOIN LATERAL (
                 SELECT v.id AS visit_id,v.party_size
                 FROM seat_allocations a
                 JOIN visits v ON (v.id,v.store_id)=(a.visit_id,a.store_id)
                 WHERE a.store_id=r.store_id AND a.resource_id=r.id
                   AND a.is_blocking AND a.starts_at<=statement_timestamp()
                   AND a.ends_at>statement_timestamp()
                   AND v.status='arrived'
                 ORDER BY a.starts_at DESC LIMIT 1
               ) current_visit ON true
               WHERE f.store_id=%s AND f.status='published'
                 AND f.effective_from<=statement_timestamp()
                 AND (f.effective_to IS NULL OR f.effective_to>statement_timestamp())
                 AND r.is_active AND r.resource_kind='table'
               ORDER BY r.label,r.id""", (store_id,),
        ).fetchall()]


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
        has_operating_schedule = conn.execute(
            """SELECT EXISTS(SELECT 1 FROM operating_hours WHERE store_id=%s)
                      OR EXISTS(SELECT 1 FROM operating_exceptions WHERE store_id=%s)
                      AS configured""",
            (store_id, store_id),
        ).fetchone()["configured"]
        if has_operating_schedule and not any(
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
                """SELECT id,current_account_id FROM store_customers WHERE id=%s AND store_id=%s AND status='active'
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
                   (id,store_id,visit_id,store_customer_id,party_role,
                    confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
                   VALUES (%s,%s,%s,%s,'primary',%s,%s,%s)""",
                (uuid4(), store_id, visit_id, request.verified_store_customer_id,
                 account["id"], customer["current_account_id"], now),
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


def complete_visit(conn, store_id: UUID, visit: dict, actor_id: UUID,
                   now: datetime, event_type: str) -> dict:
    if visit["status"] != "arrived":
        raise conflict("VISIT_STATE_CONFLICT")
    allocations = conn.execute(
        """UPDATE seat_allocations SET is_blocking=false,status='released',released_at=%s,
                  ends_at=%s
           WHERE store_id=%s AND visit_id=%s AND is_blocking RETURNING id""",
        (now, now, store_id, visit["id"]),
    ).fetchall()
    if not allocations:
        raise conflict("VISIT_ALLOCATION_MISSING")
    conn.execute(
        "UPDATE visits SET status='completed',completed_at=%s WHERE id=%s AND store_id=%s",
        (now, visit["id"], store_id),
    )
    conn.execute(
        """INSERT INTO visit_events
           (id,visit_id,actor_account_id,event_type,from_status,to_status,occurred_at)
           VALUES (%s,%s,%s,%s,'arrived','completed',%s)""",
        (uuid4(), visit["id"], actor_id, event_type, now),
    )
    return {**visit, "status": "completed", "completed_at": now}


@router.post("/{visit_id}/depart", response_model=VisitState)
def depart_visit(
    store_id: UUID, visit_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> VisitState:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        if visit["completed_at"] is not None:
            return visit_state(conn, visit)
        completed = complete_visit(conn, store_id, visit, account["id"], now, "visit_departed")
        return visit_state(conn, completed)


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
                """SELECT p.id,p.amount,p.currency,p.method_code,p.status,p.paid_at,
                          coalesce(refunds.amount,0) AS refunded_amount,
                          p.amount-coalesce(refunds.amount,0) AS refundable_amount
                   FROM payments p LEFT JOIN LATERAL (
                       SELECT sum(amount) AS amount FROM payment_adjustments
                       WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
                   ) AS refunds ON true
                   WHERE p.store_id=%s AND p.order_id=%s ORDER BY p.paid_at,p.id""",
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
        existing = conn.execute(
            """SELECT * FROM sales_orders WHERE store_id=%s AND origin='virtual_pos' AND source_key=%s
               FOR UPDATE""",
            (store_id, request.source_key),
        ).fetchone()
        if existing:
            items = conn.execute(
                """SELECT coalesce(menu_item_id,menu_item_id_snapshot) AS menu_item_id,quantity
                   FROM sales_order_items WHERE store_id=%s AND order_id=%s ORDER BY created_at,id""",
                (store_id, existing["id"]),
            ).fetchall()
            stored_items = sorted((str(row["menu_item_id"]), row["quantity"]) for row in items)
            requested_items = sorted((str(item.menu_item_id), Decimal(item.quantity)) for item in request.items)
            if existing["visit_id"] != visit_id or stored_items != requested_items:
                raise conflict("ORDER_SOURCE_KEY_CONFLICT")
            return {"order_id": existing["id"], "visit_id": visit_id,
                    "net_amount": existing["net_amount"], "currency": existing["currency"]}
        if visit["status"] != "arrived":
            raise conflict("VISIT_STATE_CONFLICT")
        menu_items, currency, gross = priced_menu_items(conn, store_id, request.items)
        order_id = uuid4()
        conn.execute(
            """INSERT INTO sales_orders
               (id,store_id,visit_id,origin,source_key,ordered_at,status,currency,
                gross_amount,discount_amount,net_amount)
               VALUES (%s,%s,%s,'virtual_pos',%s,%s,'placed',%s,%s,%s,%s)""",
            (order_id, store_id, visit_id, request.source_key, now, currency, gross, Decimal(0), gross),
        )
        insert_order_items(conn, store_id, visit_id, order_id, menu_items)
        return {"order_id": order_id, "visit_id": visit_id, "net_amount": gross, "currency": currency}


@router.patch("/{visit_id}/orders/{order_id}")
def update_order(
    store_id: UUID, visit_id: UUID, order_id: UUID, request: OrderChangeRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        order = conn.execute(
            "SELECT * FROM sales_orders WHERE id=%s AND store_id=%s AND visit_id=%s FOR UPDATE",
            (order_id, store_id, visit_id),
        ).fetchone()
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND"})
        fingerprint = change_fingerprint("order_edited", request.items)
        replay = existing_change(conn, store_id, order_id, request.source_key, "order_edited", fingerprint)
        if replay is not None:
            return replay
        if order["origin"] != "virtual_pos" or order["status"] != "placed":
            raise conflict("ORDER_CHANGE_NOT_ALLOWED")
        if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s LIMIT 1",
                        (store_id, order_id)).fetchone():
            raise conflict("ORDER_HAS_PAYMENT")
        menu_items, currency, gross = priced_menu_items(conn, store_id, request.items)
        before = order_snapshot(conn, order_id, store_id)
        conn.execute(
            """DELETE FROM item_customer_attributions a USING sales_order_items i
               WHERE (a.order_item_id,a.store_id)=(i.id,i.store_id)
                 AND i.order_id=%s AND i.store_id=%s""", (order_id, store_id),
        )
        conn.execute("DELETE FROM sales_order_items WHERE order_id=%s AND store_id=%s", (order_id, store_id))
        conn.execute(
            """UPDATE sales_orders
               SET currency=%s,gross_amount=%s,discount_amount=0,net_amount=%s
               WHERE id=%s AND store_id=%s""", (currency, gross, gross, order_id, store_id),
        )
        insert_order_items(conn, store_id, visit_id, order_id, menu_items)
        after = order_snapshot(conn, order_id, store_id)
        save_order_change(conn, store_id, order_id, account["id"], "order_edited",
                          request.source_key, fingerprint, before, after, now)
        return {key: after[key] for key in ("order_id", "visit_id", "status", "net_amount", "currency")}


@router.post("/{visit_id}/orders/{order_id}/items", status_code=201)
def append_order_items(
    store_id: UUID, visit_id: UUID, order_id: UUID, request: OrderChangeRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    """Add another round to an unpaid POS order without creating another bill."""
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        order = conn.execute(
            "SELECT * FROM sales_orders WHERE id=%s AND store_id=%s AND visit_id=%s FOR UPDATE",
            (order_id, store_id, visit_id),
        ).fetchone()
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND"})
        fingerprint = {**change_fingerprint("order_edited", request.items), "operation": "append"}
        replay = existing_change(conn, store_id, order_id, request.source_key,
                                 "order_edited", fingerprint)
        if replay is not None:
            return replay
        if conn.execute(
            "SELECT 1 FROM sales_orders WHERE store_id=%s AND source_key=%s LIMIT 1",
            (store_id, request.source_key),
        ).fetchone():
            raise conflict("ORDER_CHANGE_SOURCE_KEY_CONFLICT")
        if visit["status"] != "arrived" or order["origin"] != "virtual_pos" or order["status"] != "placed":
            raise conflict("ORDER_CHANGE_NOT_ALLOWED")
        if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s LIMIT 1",
                        (store_id, order_id)).fetchone():
            raise conflict("ORDER_HAS_PAYMENT")
        menu_items, currency, added = priced_menu_items(conn, store_id, request.items)
        if currency != order["currency"]:
            raise conflict("ORDER_CURRENCY_MISMATCH")
        if order["gross_amount"] + added > Decimal("9999999999.99"):
            raise conflict("ORDER_TOTAL_INVALID")
        before = order_snapshot(conn, order_id, store_id)
        insert_order_items(conn, store_id, visit_id, order_id, menu_items)
        conn.execute(
            """UPDATE sales_orders SET gross_amount=gross_amount+%s,net_amount=net_amount+%s
               WHERE id=%s AND store_id=%s""",
            (added, added, order_id, store_id),
        )
        after = order_snapshot(conn, order_id, store_id)
        save_order_change(conn, store_id, order_id, account["id"], "order_edited",
                          request.source_key, fingerprint, before, after, now)
        return {key: after[key] for key in ("order_id", "visit_id", "status", "net_amount", "currency")}


@router.post("/{visit_id}/orders/{order_id}/cancel")
def cancel_order(
    store_id: UUID, visit_id: UUID, order_id: UUID, request: OrderCancelRequest,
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
        fingerprint = change_fingerprint("order_cancelled")
        replay = existing_change(conn, store_id, order_id, request.source_key, "order_cancelled", fingerprint)
        if replay is not None:
            return replay
        if order["origin"] != "virtual_pos" or order["status"] != "placed":
            raise conflict("ORDER_CHANGE_NOT_ALLOWED")
        if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s LIMIT 1",
                        (store_id, order_id)).fetchone():
            raise conflict("ORDER_HAS_PAYMENT")
        before = order_snapshot(conn, order_id, store_id)
        conn.execute("UPDATE sales_orders SET status='cancelled' WHERE id=%s AND store_id=%s",
                     (order_id, store_id))
        conn.execute("UPDATE sales_order_items SET status='cancelled' WHERE order_id=%s AND store_id=%s",
                     (order_id, store_id))
        after = order_snapshot(conn, order_id, store_id)
        save_order_change(conn, store_id, order_id, account["id"], "order_cancelled",
                          request.source_key, fingerprint, before, after, now)
        return {key: after[key] for key in ("order_id", "visit_id", "status", "net_amount", "currency")}


@router.post("/{visit_id}/orders/{order_id}/payments", status_code=201)
def record_payment(
    store_id: UUID, visit_id: UUID, order_id: UUID, request: PaymentRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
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
            attribution = conn.execute(
                "SELECT visit_customer_id FROM payment_customer_attributions WHERE payment_id=%s",
                (existing["id"],),
            ).fetchone()
            attributed_id = attribution["visit_customer_id"] if attribution else None
            applied = conn.execute(
                "SELECT points_spent,coupon_id FROM payment_benefits WHERE payment_id=%s AND store_id=%s",
                (existing["id"], store_id),
            ).fetchone()
            if (existing["order_id"] != order_id or existing["amount"] != request.amount
                    or existing["method_code"] != request.method_code
                    or attributed_id != request.visit_customer_id
                    or (applied["points_spent"] if applied else 0) != request.points_to_use
                    or (applied["coupon_id"] if applied else None) != request.coupon_id):
                raise conflict("PAYMENT_SOURCE_KEY_CONFLICT")
            return {"payment_id": existing["id"], "order_id": order_id,
                    "visit_id": visit_id, "visit_customer_id": attributed_id,
                    "visit_completed": visit["completed_at"] is not None}
        if order["status"] == "cancelled":
            raise conflict("ORDER_CANCELLED")
        if request.visit_customer_id is not None:
            participant = conn.execute(
                """SELECT id FROM visit_customers
                   WHERE id=%s AND store_id=%s AND visit_id=%s FOR SHARE""",
                (request.visit_customer_id, store_id, visit_id),
            ).fetchone()
            if participant is None:
                raise conflict("PAYMENT_CUSTOMER_NOT_ON_VISIT")
        member = membership_benefits.member_for_participant(conn, store_id, request.visit_customer_id)
        paid = conn.execute(
            "SELECT coalesce(sum(amount),0) AS amount FROM payments WHERE store_id=%s AND order_id=%s AND status='paid'",
            (store_id, order_id),
        ).fetchone()["amount"]
        if (request.points_to_use or request.coupon_id) and conn.execute(
            """SELECT 1 FROM payment_benefits b JOIN payments p ON p.id=b.payment_id
               WHERE p.store_id=%s AND p.order_id=%s
                 AND (b.coupon_discount>0 OR b.points_spent>0) LIMIT 1""",
            (store_id, order_id),
        ).fetchone():
            raise conflict("ORDER_BENEFIT_ALREADY_APPLIED")
        discount = membership_benefits.planned_discount(
            conn, store_id=store_id, order=order, member=member, cash_amount=request.amount,
            coupon_id=request.coupon_id, points_spent=request.points_to_use, now=now,
        )
        due = order["net_amount"] - Decimal(discount)
        if paid + request.amount > due:
            raise conflict("PAYMENT_EXCEEDS_ORDER")
        if discount:
            conn.execute(
                """UPDATE sales_orders SET discount_amount=discount_amount+%s,net_amount=net_amount-%s
                   WHERE id=%s AND store_id=%s""",
                (discount, discount, order_id, store_id),
            )
        payment_id = uuid4()
        conn.execute(
            """INSERT INTO payments
               (id,store_id,order_id,source_key,amount,currency,method_code,status,paid_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'paid',%s)""",
            (payment_id, store_id, order_id, request.source_key, request.amount,
             order["currency"], request.method_code, now),
        )
        if request.visit_customer_id is not None:
            conn.execute(
                """INSERT INTO payment_customer_attributions
                   (payment_id,order_id,store_id,visit_id,visit_customer_id,
                    confirmed_by_account_id,confirmed_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (payment_id, order_id, store_id, visit_id, request.visit_customer_id,
                 account["id"], now),
            )
        membership_benefits.apply_payment_benefits(
            conn, store_id=store_id, member=member, payment_id=payment_id,
            cash_amount=request.amount, coupon_id=request.coupon_id,
            points_spent=request.points_to_use, now=now,
        )
        visit_completed = False
        if paid + request.amount == due:
            conn.execute(
                "UPDATE sales_orders SET status='paid' WHERE id=%s AND store_id=%s",
                (order_id, store_id),
            )
            unfinished = conn.execute(
                """SELECT 1 FROM sales_orders
                   WHERE store_id=%s AND visit_id=%s AND status NOT IN ('paid','cancelled')
                   LIMIT 1""",
                (store_id, visit_id),
            ).fetchone()
            if unfinished is None and visit["status"] == "arrived":
                complete_visit(conn, store_id, visit, account["id"], now,
                               "visit_auto_departed_after_payment")
                visit_completed = True
        return {"payment_id": payment_id, "order_id": order_id,
                "visit_id": visit_id, "visit_customer_id": request.visit_customer_id,
                 "visit_completed": visit_completed,
                 "discount_amount": discount, "remaining_amount": due - paid - request.amount}
