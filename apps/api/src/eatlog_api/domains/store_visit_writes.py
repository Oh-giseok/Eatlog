"""M06/M08 store walk-in seating, departure and virtual POS writes."""

from contextlib import contextmanager
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from psycopg import errors
from psycopg.types.json import Jsonb

from eatlog_api import auth
from eatlog_api.domains import membership_benefits
from eatlog_api.domains.booking import booking_schedule, booking_storage
from eatlog_api.domains.store_reservation_writes import (
    AdmissionRequest, admission_window_open, admit_reservation, conflict,
    expire_confirmed, lock_reservation,
)


router = APIRouter(prefix="/stores/{store_id}/visits", tags=["store-visits-pos"])


class WalkInRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    table_id: UUID
    party_size: int = Field(gt=0)
    verified_store_customer_id: UUID | None = None


class PosArrivalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    party_size: int = Field(gt=0)
    display_name: str | None = Field(default=None, max_length=120)


class PosArrivalCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table_id: UUID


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


class VisitMemberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    membership_id: UUID


class VisitCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    items: list[OrderItemRequest] = Field(min_length=1)


class OrderChangeRequest(OrderRequest):
    expected_revision: int | None = Field(default=None, ge=0)


class OrderCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    expected_revision: int | None = Field(default=None, ge=0)


class OrderLineChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    expected_revision: int = Field(ge=0)
    quantity: int = Field(ge=0, le=9_999_999)


class PaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method_code: str = Field(min_length=1, max_length=120)
    visit_customer_id: UUID | None = None
    points_to_use: int = Field(default=0, ge=0)
    coupon_id: UUID | None = None


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=120)
    mode: Literal["full", "split"]
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    method_code: str = Field(min_length=1, max_length=120)
    visit_customer_id: UUID | None = None
    points_to_use: int = Field(default=0, ge=0)
    coupon_id: UUID | None = None
    benefit_order_id: UUID | None = None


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
        with auth.service_connection() as conn, conn.transaction():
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
        """SELECT id,visit_id,status,currency,gross_amount,discount_amount,net_amount,revision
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
        "status": order["status"], "currency": order["currency"], "revision": order["revision"],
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
    return order_change_response(event["after_snapshot"])


def order_change_response(snapshot):
    return {key: snapshot[key] for key in
            ("order_id", "visit_id", "status", "net_amount", "currency", "revision") if key in snapshot}


def ensure_order_revision(order, request):
    if request.expected_revision is not None and order["revision"] != request.expected_revision:
        raise conflict("ORDER_REVISION_CONFLICT")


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
                      f.canvas_width,f.canvas_height,f.id AS floor_plan_id,
                      CASE WHEN row_number() OVER (ORDER BY r.label,r.id)=1
                           THEN coalesce(f.elements, '[]'::jsonb) END AS floor_plan_elements,
                      p.x,p.y,p.width,p.height,p.rotation,p.shape_code,
                      current_visit.visit_id,current_visit.party_size AS current_party_size,
                      called_visit.waitlist_entry_id,called_visit.pos_arrival_id,
                      next_reservation.scheduled_start AS next_reservation_at,
                      next_reservation.setup_starts_at AS reservation_setup_starts_at,
                      CASE WHEN current_visit.visit_id IS NOT NULL THEN
                         CASE WHEN EXISTS (
                             SELECT 1 FROM sales_orders o JOIN payments p ON (p.order_id,p.store_id)=(o.id,o.store_id)
                             WHERE o.store_id=r.store_id AND o.visit_id=current_visit.visit_id AND p.status='paid'
                               AND p.amount > coalesce((SELECT sum(a.amount) FROM payment_adjustments a
                                   WHERE (a.payment_id,a.store_id)=(p.id,p.store_id) AND a.kind='refund'),0)
                           ) AND NOT EXISTS (
                             SELECT 1 FROM sales_orders o WHERE o.store_id=r.store_id
                               AND o.visit_id=current_visit.visit_id AND o.status NOT IN ('paid','cancelled')
                           ) THEN 'paid' ELSE 'occupied' END
                           WHEN called_visit.waitlist_entry_id IS NOT NULL OR called_visit.pos_arrival_id IS NOT NULL THEN 'held'
                           WHEN next_reservation.setup_starts_at <= statement_timestamp() +
                                coalesce(current_policy.occupancy_minutes,60) * interval '1 minute' THEN 'reserved'
                           ELSE 'empty' END AS pos_state,
                      EXISTS(
                        SELECT 1 FROM seat_allocations a
                        WHERE a.store_id=r.store_id AND a.resource_id=r.id
                          AND a.is_blocking AND a.starts_at<=statement_timestamp()
                          AND (a.ends_at>statement_timestamp() OR a.status IN ('called_hold','occupied'))
                      ) OR (next_reservation.setup_starts_at <= statement_timestamp() +
                            coalesce(current_policy.occupancy_minutes,60) * interval '1 minute') AS is_blocked,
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
                   AND v.status='arrived'
                 ORDER BY a.starts_at DESC LIMIT 1
               ) current_visit ON true
               LEFT JOIN LATERAL (
                 SELECT a.waitlist_entry_id,a.pos_arrival_id FROM seat_allocations a
                 WHERE a.store_id=r.store_id AND a.resource_id=r.id
                   AND a.is_blocking AND a.status='called_hold'
                 ORDER BY a.starts_at DESC LIMIT 1
               ) called_visit ON true
               LEFT JOIN LATERAL (
                 SELECT p.occupancy_minutes FROM operating_policies p
                 WHERE p.store_id=r.store_id AND p.effective_from<=statement_timestamp()
                   AND (p.effective_to IS NULL OR p.effective_to>statement_timestamp())
                 ORDER BY p.effective_from DESC LIMIT 1
               ) current_policy ON true
               LEFT JOIN LATERAL (
                 SELECT booking.scheduled_start,
                        booking.scheduled_start - booking.reservation_setup_minutes * interval '1 minute' AS setup_starts_at
                 FROM seat_allocations a JOIN reservations booking
                   ON (booking.id,booking.store_id)=(a.reservation_id,a.store_id)
                 WHERE a.store_id=r.store_id AND a.resource_id=r.id AND a.is_blocking
                   AND booking.status IN ('confirmed','called') AND a.ends_at>statement_timestamp()
                 ORDER BY booking.scheduled_start LIMIT 1
               ) next_reservation ON true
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
        current_policy = conn.execute(
            """SELECT occupancy_minutes FROM operating_policies
               WHERE store_id=%s AND effective_from<=%s
                 AND (effective_to IS NULL OR effective_to>%s)
               ORDER BY effective_from DESC LIMIT 1""", (store_id, now, now),
        ).fetchone()
        occupancy = current_policy["occupancy_minutes"] if current_policy and current_policy["occupancy_minutes"] else 60
        expected_end = now + timedelta(minutes=occupancy)
        if booking_storage.reservation_setup_reached(
            conn, store_id=store_id, table_id=request.table_id, now=now, expected_end=expected_end,
        ):
            raise conflict("TABLE_UNAVAILABLE")
        plan_id = booking_schedule.published_plan_id(conn, store_id, now)
        plan = booking_storage.load_registered_floor_plan(
            conn, store_id=store_id, floor_plan_id=plan_id,
            starts_at=now, ends_at=expected_end, party_size=request.party_size,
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
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'occupied')""",
            (uuid4(), store_id, request.table_id, plan_id, visit_id, now, expected_end, now),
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
        booking_storage.register_pos_arrival(conn, store_id, "walk_in", request.party_size,
                                             now, visit_id=visit_id)
        return VisitState(
            visit_id=visit_id, store_id=store_id, status="arrived", table_id=request.table_id,
            verified_store_customer_id=request.verified_store_customer_id,
        )


@router.post("/arrivals", status_code=201)
def register_walk_in_arrival(store_id: UUID, request: PosArrivalRequest,
                             account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        display_name = (request.display_name or "").strip() or None
        existing = conn.execute(
            "SELECT * FROM pos_arrivals WHERE store_id=%s AND source_key=%s", (store_id, request.source_key),
        ).fetchone()
        if existing:
            if existing["party_size"] != request.party_size or existing["display_name"] != display_name:
                raise conflict("ARRIVAL_SOURCE_KEY_CONFLICT")
            return existing
        return booking_storage.register_pos_arrival(conn, store_id, "walk_in", request.party_size, now,
                                                    display_name=display_name, source_key=request.source_key)


@router.get("/arrivals")
def list_pos_arrivals(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
                      scope: Literal["live", "completed", "cancelled"] = "live",
                      business_date: date | None = None,
                      limit: Annotated[int, Query(ge=1, le=200)] = 100,
                      offset: Annotated[int, Query(ge=0)] = 0) -> list[dict]:
    with operation(store_id, account["id"], "visits.read") as (conn, now):
        return conn.execute(
            """WITH receipts AS (
                   SELECT id,store_id,kind,business_date,receipt_number,kind_number,party_size,
                          display_name,reservation_id,waitlist_entry_id,visit_id,registered_at,
                          called_at,call_expires_at,cancelled_at,cancellation_reason
                   FROM pos_arrivals WHERE store_id=%(store)s
                   UNION ALL
                   SELECT r.id,r.store_id,'reservation',NULL,NULL,NULL,r.party_size,r.contact_name_snapshot,
                          r.id,NULL,NULL,r.created_at,NULL,NULL,NULL,NULL
                   FROM reservations r WHERE r.store_id=%(store)s
                     AND NOT EXISTS (SELECT 1 FROM pos_arrivals a WHERE a.reservation_id=r.id)
                     AND (r.scheduled_start >= %(now)s - interval '1 day' OR r.status='admitted')
                   UNION ALL
                   SELECT w.id,w.store_id,'waitlist',NULL,NULL,NULL,w.party_size,w.contact_snapshot,
                          NULL,w.id,NULL,w.registered_at,w.called_at,
                          w.called_at + p.waitlist_call_grace_minutes * interval '1 minute',
                          w.cancelled_at,NULL
                   FROM waitlist_entries w
                   JOIN operating_policies p ON (p.id,p.store_id)=(w.policy_id,w.store_id)
                   WHERE w.store_id=%(store)s
                     AND NOT EXISTS (SELECT 1 FROM pos_arrivals a WHERE a.waitlist_entry_id=w.id)
                     AND (w.is_active OR w.registered_at >= %(now)s - interval '1 day'
                          OR EXISTS (SELECT 1 FROM visits v WHERE (v.waitlist_entry_id,v.store_id)=(w.id,w.store_id)))
                   UNION ALL
                   SELECT v.id,v.store_id,'walk_in',NULL,NULL,NULL,v.party_size,NULL,
                          NULL,NULL,v.id,v.arrived_at,NULL,NULL,NULL,NULL
                   FROM visits v WHERE v.store_id=%(store)s AND v.reservation_id IS NULL
                     AND v.waitlist_entry_id IS NULL
                     AND NOT EXISTS (SELECT 1 FROM pos_arrivals a WHERE a.visit_id=v.id)
               ), resolved AS (
                   SELECT a.id AS arrival_id,a.kind,a.business_date,a.receipt_number,a.kind_number,
                          coalesce(v.party_size,r.party_size,w.party_size,a.party_size) AS party_size,
                          coalesce(customer.display_name,a.display_name,r.contact_name_snapshot,w.contact_snapshot) AS display_name,
                          a.reservation_id,a.waitlist_entry_id,a.registered_at,
                          r.scheduled_start,r.reservation_setup_minutes,pa.early_occupied_at,
                          v.id AS visit_id,
                          v.arrived_at,v.completed_at,
                          coalesce(a.called_at,
                                   CASE WHEN r.status='called' THEN r.scheduled_start END,
                                   w.called_at) AS called_at,
                          coalesce(a.call_expires_at,
                                   CASE WHEN r.status='called' THEN
                                     r.scheduled_start+rp.no_show_grace_minutes*interval '1 minute' END,
                                   w.called_at+p.waitlist_call_grace_minutes*interval '1 minute') AS call_expires_at,
                          coalesce(a.cancelled_at,w.cancelled_at,r.cancelled_at,
                                   CASE WHEN v.status='cancelled' THEN v.completed_at END) AS cancelled_at,
                          coalesce(a.cancellation_reason,visit_cancel.note) AS cancellation_reason,
                          seat.resource_id AS table_id,seat.label AS table_label,
                          CASE WHEN v.status='arrived' AND payable.has_retained_payment AND NOT payable.has_open THEN 'paid'
                               WHEN v.status IS NOT NULL THEN v.status
                               WHEN r.status='grace_expired' THEN 'grace_expired'
                               WHEN a.cancelled_at IS NOT NULL OR r.status IN ('cancelled','no_show')
                                 OR w.status IN ('cancelled','call_expired','no_show') THEN 'cancelled'
                               WHEN a.called_at IS NOT NULL OR r.status='called' OR w.status='called' THEN 'called'
                               ELSE 'waiting' END AS status,
                          coalesce(payable.has_open,false) AS has_open,
                          coalesce(payable.has_retained_payment,false) AS has_retained_payment
                   FROM receipts a
                   LEFT JOIN pos_arrivals pa ON pa.id=a.id AND pa.store_id=a.store_id
                   LEFT JOIN reservations r ON (r.id,r.store_id)=(a.reservation_id,a.store_id)
                   LEFT JOIN operating_policies rp ON (rp.id,rp.store_id)=(r.policy_id,r.store_id)
                   LEFT JOIN waitlist_entries w ON (w.id,w.store_id)=(a.waitlist_entry_id,a.store_id)
                   LEFT JOIN operating_policies p ON (p.id,p.store_id)=(w.policy_id,w.store_id)
                   LEFT JOIN LATERAL (
                       SELECT * FROM visits v WHERE v.store_id=a.store_id AND
                         (v.id=a.visit_id OR v.reservation_id=a.reservation_id OR v.waitlist_entry_id=a.waitlist_entry_id)
                       LIMIT 1
                   ) v ON true
                   LEFT JOIN LATERAL (
                       SELECT c.display_name FROM visit_customers vc JOIN store_customers c
                         ON (c.id,c.store_id)=(vc.store_customer_id,vc.store_id)
                       WHERE (vc.visit_id,vc.store_id)=(v.id,a.store_id) AND vc.party_role='primary'
                   ) customer ON true
                   LEFT JOIN LATERAL (
                       SELECT note FROM visit_events WHERE visit_id=v.id AND event_type='visit_cancelled'
                       ORDER BY occurred_at DESC,id LIMIT 1
                   ) visit_cancel ON true
                   LEFT JOIN LATERAL (
                       SELECT s.resource_id,t.label FROM seat_allocations s
                       JOIN seating_resources t ON (t.id,t.store_id)=(s.resource_id,s.store_id)
                       WHERE s.store_id=a.store_id AND s.is_blocking
                         AND (s.pos_arrival_id=a.id OR s.reservation_id=r.id OR s.waitlist_entry_id=w.id OR s.visit_id=v.id)
                       ORDER BY s.starts_at DESC LIMIT 1
                   ) seat ON true
                   LEFT JOIN LATERAL (
                       SELECT EXISTS (
                                  SELECT 1 FROM sales_orders so JOIN payments p
                                     ON (p.order_id,p.store_id)=(so.id,so.store_id)
                                  WHERE (so.visit_id,so.store_id)=(v.id,a.store_id) AND (
                                      p.status<>'paid' OR p.amount > coalesce((
                                          SELECT sum(pa.amount) FROM payment_adjustments pa
                                          WHERE (pa.payment_id,pa.store_id)=(p.id,p.store_id) AND pa.kind='refund'
                                      ),0))
                              ) AS has_retained_payment,
                              bool_or(o.status NOT IN ('paid','cancelled')) AS has_open
                       FROM sales_orders o WHERE (o.visit_id,o.store_id)=(v.id,a.store_id)
                   ) payable ON true
               )
               SELECT *, %(now)s AS server_now,
                      CASE WHEN receipt_number IS NOT NULL THEN concat(receipt_number,' | ',
                          CASE kind WHEN 'walk_in' THEN '현장' WHEN 'reservation' THEN '예약' ELSE '웨이팅' END,
                          ' ',CASE WHEN kind_number<10 THEN '0' END,kind_number) END AS receipt_label,
                      status='waiting' AND (scheduled_start IS NULL OR scheduled_start<=%(now)s
                        OR (reservation_setup_minutes>0 AND
                          (early_occupied_at IS NULL OR
                           scheduled_start-reservation_setup_minutes*interval '1 minute'<=%(now)s))) AS can_call,
                      coalesce(status='called' AND call_expires_at>%(now)s,false) AS can_admit,
                      coalesce(status='called' AND call_expires_at<=%(now)s,false) AS can_expire,
                      status='arrived' AND has_open AS can_pay,status='paid' AS can_depart,
                      status='arrived' AND NOT has_open AND NOT has_retained_payment AS can_cancel
               FROM resolved WHERE
                   (%(scope)s='live' AND status IN ('waiting','called','arrived','paid')
                    OR %(scope)s=status)
                 AND (%(day)s::date IS NULL OR business_date=%(day)s::date)
               ORDER BY CASE WHEN %(scope)s='live' THEN arrived_at END ASC NULLS LAST,
                        CASE WHEN %(scope)s<>'live' THEN arrived_at END DESC NULLS LAST,
                        registered_at ASC,arrival_id LIMIT %(limit)s OFFSET %(offset)s""",
            {"store": store_id, "now": now, "scope": scope, "day": business_date, "limit": limit, "offset": offset},
        ).fetchall()


def pos_arrival_for_update(conn, store_id, arrival_id):
    row = conn.execute("SELECT * FROM pos_arrivals WHERE store_id=%s AND id=%s FOR UPDATE",
                       (store_id, arrival_id)).fetchone()
    if row is None:
        # A reservation made before the migration keeps its original identity and no retrospective number.
        booking = conn.execute(
            """SELECT id,party_size,contact_name_snapshot,created_at FROM reservations
               WHERE store_id=%s AND id=%s FOR UPDATE""", (store_id, arrival_id),
        ).fetchone()
        if booking is None:
            raise HTTPException(404, detail={"code": "ARRIVAL_NOT_FOUND"})
        row = conn.execute(
            """INSERT INTO pos_arrivals(id,store_id,kind,business_date,party_size,registered_at,reservation_id,display_name)
               VALUES (%s,%s,'reservation',%s,%s,%s,%s,%s)
               ON CONFLICT (reservation_id) DO UPDATE SET reservation_id=excluded.reservation_id RETURNING *""",
            (arrival_id, store_id, booking_storage.pos_business_date(conn, store_id, booking["created_at"]),
             booking["party_size"], booking["created_at"], arrival_id, booking["contact_name_snapshot"]),
        ).fetchone()
    return row


@router.post("/arrivals/{arrival_id}/call")
def call_pos_arrival(store_id: UUID, arrival_id: UUID, request: PosArrivalCallRequest,
                     account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        row = pos_arrival_for_update(conn, store_id, arrival_id)
        if row["kind"] == "waitlist" or row["cancelled_at"] or row["visit_id"]:
            raise conflict("ARRIVAL_STATE_CONFLICT")
        if row["reservation_id"]:
            authorize(conn, account["id"], store_id, "reservations.manage")
        hold = conn.execute(
            """SELECT id,resource_id FROM seat_allocations
               WHERE store_id=%s AND pos_arrival_id=%s AND is_blocking FOR UPDATE""",
            (store_id, row["id"]),
        ).fetchone()
        if row["called_at"]:
            if now < row["call_expires_at"] and hold and hold["resource_id"] == request.table_id:
                return {**row, "table_id": request.table_id}
            raise conflict("ARRIVAL_ALREADY_CALLED")
        previous = None
        if row["reservation_id"]:
            reservation = conn.execute(
                """SELECT r.status,r.party_size,r.scheduled_start,r.reservation_setup_minutes,
                          p.occupancy_minutes
                   FROM reservations r JOIN operating_policies p ON (p.id,p.store_id)=(r.policy_id,r.store_id)
                   WHERE r.id=%s AND r.store_id=%s FOR UPDATE OF r""",
                (row["reservation_id"], store_id),
            ).fetchone()
            setup_start = reservation["scheduled_start"] - timedelta(minutes=reservation["reservation_setup_minutes"])
            if reservation["status"] not in ("confirmed", "called", "grace_expired"):
                raise conflict("RESERVATION_STATE_CONFLICT")
            previous = conn.execute(
                """SELECT id,resource_id FROM seat_allocations WHERE store_id=%s AND reservation_id=%s
                   AND visit_id IS NULL AND is_blocking FOR UPDATE""",
                (store_id, row["reservation_id"]),
            ).fetchone()
            if now < setup_start:
                if (reservation["reservation_setup_minutes"] == 0 or previous is None
                        or request.table_id != previous["resource_id"]):
                    raise conflict("RESERVATION_NOT_STARTED")
                if row["early_occupied_at"] is not None:
                    raise conflict("RESERVATION_NOT_STARTED")
                occupied = conn.execute(
                    """SELECT 1 FROM seat_allocations a
                       JOIN seating_resources assigned ON (assigned.id,assigned.store_id)=(a.resource_id,a.store_id)
                       JOIN seating_resources target ON target.id=%s AND target.store_id=%s
                       WHERE a.store_id=%s AND a.is_blocking AND a.status='occupied'
                         AND (assigned.id=target.id OR assigned.parent_resource_id=target.id
                              OR target.parent_resource_id=assigned.id) LIMIT 1""",
                    (request.table_id, store_id, store_id),
                ).fetchone()
                if occupied:
                    deferred = conn.execute(
                        """UPDATE pos_arrivals SET early_occupied_at=coalesce(early_occupied_at,%s)
                           WHERE id=%s RETURNING *""", (now, row["id"]),
                    ).fetchone()
                    return {**deferred, "deferred": True, "table_id": request.table_id}
            party_size = reservation["party_size"]
            occupancy = reservation["occupancy_minutes"] or 10
        else:
            party_size = row["party_size"]
            policy = conn.execute(
                """SELECT occupancy_minutes FROM operating_policies
                   WHERE store_id=%s AND effective_from<=%s AND (effective_to IS NULL OR effective_to>%s)
                   ORDER BY effective_from DESC LIMIT 1""", (store_id, now, now),
            ).fetchone()
            occupancy = (policy["occupancy_minutes"] or 10) if policy else 10
        expires = now + timedelta(minutes=10)
        end = now + timedelta(minutes=max(occupancy, 10))
        if row["reservation_id"]:
            end = max(end, reservation["scheduled_start"] + timedelta(minutes=occupancy))
        elif booking_storage.reservation_setup_reached(
            conn, store_id=store_id, table_id=request.table_id, now=now, expected_end=end,
        ):
            raise conflict("TABLE_UNAVAILABLE")
        if not admission_window_open(conn, store_id, now, end):
            raise conflict("STORE_NOT_OPEN_FOR_CALL")
        plan_id = booking_schedule.published_plan_id(conn, store_id, now)
        plan = booking_storage.load_registered_floor_plan(
            conn, store_id=store_id, floor_plan_id=plan_id, starts_at=now, ends_at=end,
            party_size=party_size, ignore_allocation_id=previous["id"] if previous else None,
        )
        if plan is None or not any(table.table_id == request.table_id and table.is_available for table in plan.tables):
            raise conflict("TABLE_UNAVAILABLE")
        if previous:
            conn.execute("UPDATE seat_allocations SET status='released',is_blocking=false,released_at=%s WHERE id=%s",
                         (now, previous["id"]))
        conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                                            pos_arrival_id,starts_at,ends_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'called_hold')""",
            (uuid4(), store_id, request.table_id, plan_id, row["reservation_id"], row["id"], now, end),
        )
        updated = conn.execute(
            """UPDATE pos_arrivals SET called_at=%s,call_expires_at=%s,party_size=%s WHERE id=%s RETURNING *""",
            (now, expires, party_size, row["id"]),
        ).fetchone()
        if row["reservation_id"]:
            conn.execute(
                """INSERT INTO reservation_events(id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at)
                   VALUES (%s,%s,%s,'reservation_pos_called',%s,%s,%s)""",
                (uuid4(), row["reservation_id"], account["id"], reservation["status"], reservation["status"], now),
            )
        return {**updated, "table_id": request.table_id}


@router.post("/arrivals/{arrival_id}/call-expire")
def expire_pos_arrival(store_id: UUID, arrival_id: UUID,
                       account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        row = pos_arrival_for_update(conn, store_id, arrival_id)
        if row["kind"] == "waitlist" or row["visit_id"]:
            raise conflict("ARRIVAL_STATE_CONFLICT")
        if row["reservation_id"]:
            authorize(conn, account["id"], store_id, "reservations.manage")
            if row["called_at"] is None:
                reservation = lock_reservation(conn, store_id, row["reservation_id"])
                if reservation["status"] not in ("called", "grace_expired"):
                    raise conflict("ARRIVAL_STATE_CONFLICT")
                expired = expire_confirmed(conn, reservation, account["id"], now)
                return {**row, "status": expired["status"]}
        if row["called_at"] is None:
            raise conflict("ARRIVAL_STATE_CONFLICT")
        if row["cancellation_reason"] == "call_deadline_elapsed":
            return row
        if now < row["call_expires_at"]:
            raise conflict("ARRIVAL_CALL_GRACE_NOT_ELAPSED")
        if not conn.execute(
            """UPDATE seat_allocations SET status='released',is_blocking=false,released_at=%s
               WHERE store_id=%s AND pos_arrival_id=%s AND is_blocking RETURNING id""",
            (now, store_id, row["id"]),
        ).fetchone():
            raise conflict("ARRIVAL_ALLOCATION_MISSING")
        if row["reservation_id"]:
            updated = conn.execute(
                """UPDATE reservations SET status='cancelled',cancelled_at=%s
                   WHERE store_id=%s AND id=%s AND status IN ('confirmed','called','grace_expired') RETURNING id""",
                (now, store_id, row["reservation_id"]),
            ).fetchone()
            if not updated:
                raise conflict("RESERVATION_STATE_CONFLICT")
            conn.execute(
                """INSERT INTO reservation_events(id,reservation_id,actor_account_id,event_type,to_status,occurred_at,reason)
                   VALUES (%s,%s,%s,'reservation_pos_call_expired','cancelled',%s,'call_deadline_elapsed')""",
                (uuid4(), row["reservation_id"], account["id"], now),
            )
        return conn.execute(
            """UPDATE pos_arrivals SET cancelled_at=%s,cancellation_reason='call_deadline_elapsed'
               WHERE id=%s RETURNING *""", (now, row["id"]),
        ).fetchone()


@router.post("/arrivals/{arrival_id}/admit")
def admit_pos_arrival(store_id: UUID, arrival_id: UUID,
                      account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        row = pos_arrival_for_update(conn, store_id, arrival_id)
        if row["kind"] == "waitlist" or row["cancelled_at"]:
            raise conflict("ARRIVAL_STATE_CONFLICT")
        if row["reservation_id"]:
            authorize(conn, account["id"], store_id, "reservations.manage")
        if row["visit_id"]:
            return visit_state(conn, visit_for_store(conn, store_id, row["visit_id"])).model_dump()
        auto_called = False
        if row["reservation_id"] and row["called_at"] is None:
            reservation = conn.execute(
                """SELECT r.status,r.scheduled_start,p.no_show_grace_minutes
                   FROM reservations r JOIN operating_policies p ON (p.id,p.store_id)=(r.policy_id,r.store_id)
                   WHERE r.store_id=%s AND r.id=%s FOR UPDATE OF r""",
                (store_id, row["reservation_id"]),
            ).fetchone()
            auto_called = reservation is not None and reservation["status"] == "called"
            if auto_called and now >= reservation["scheduled_start"] + timedelta(minutes=reservation["no_show_grace_minutes"]):
                raise conflict("ARRIVAL_CALL_EXPIRED_PENDING")
        if not row["called_at"] and not auto_called:
            raise conflict("ARRIVAL_STATE_CONFLICT")
        if row["call_expires_at"] is not None and now >= row["call_expires_at"]:
            raise conflict("ARRIVAL_CALL_EXPIRED_PENDING")
        reservation_id = row["reservation_id"]
        if reservation_id is None:
            visit_id = uuid4()
            conn.execute(
                """INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,%s,'walk_in',%s,'arrived')""",
                (visit_id, store_id, row["party_size"], now),
            )
            allocation = conn.execute(
                """UPDATE seat_allocations SET visit_id=%s,occupied_at=%s,status='occupied'
                   WHERE store_id=%s AND pos_arrival_id=%s AND is_blocking AND status='called_hold' RETURNING id""",
                (visit_id, now, store_id, row["id"]),
            ).fetchone()
            if allocation is None:
                raise conflict("ARRIVAL_ALLOCATION_MISSING")
            conn.execute("UPDATE pos_arrivals SET visit_id=%s WHERE id=%s", (visit_id, row["id"]))
            conn.execute(
                """INSERT INTO visit_events(id,visit_id,actor_account_id,event_type,to_status,occurred_at)
                   VALUES (%s,%s,%s,'walk_in_arrived','arrived',%s)""",
                (uuid4(), visit_id, account["id"], now),
            )
            return visit_state(conn, visit_for_store(conn, store_id, visit_id)).model_dump()
    return admit_reservation(store_id, reservation_id, AdmissionRequest(), account).model_dump()


def complete_visit(conn, store_id: UUID, visit: dict, actor_id: UUID,
                   now: datetime, event_type: str, *, status="completed", reason=None) -> dict:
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
        "UPDATE visits SET status=%s,completed_at=%s WHERE id=%s AND store_id=%s",
        (status, now, visit["id"], store_id),
    )
    conn.execute(
        """INSERT INTO visit_events
           (id,visit_id,actor_account_id,event_type,from_status,to_status,occurred_at,note)
           VALUES (%s,%s,%s,%s,'arrived',%s,%s,%s)""",
        (uuid4(), visit["id"], actor_id, event_type, status, now, reason),
    )
    return {**visit, "status": status, "completed_at": now}


def visit_has_unsettled_or_retained_payment(conn, store_id: UUID, visit_id: UUID) -> bool:
    return conn.execute(
        """SELECT 1 FROM payments p JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
           WHERE o.store_id=%s AND o.visit_id=%s AND (
               p.status<>'paid' OR p.amount > coalesce((
                   SELECT sum(a.amount) FROM payment_adjustments a
                   WHERE a.store_id=p.store_id AND a.payment_id=p.id AND a.kind='refund'
               ),0)
           ) LIMIT 1""", (store_id, visit_id),
    ).fetchone() is not None


@router.post("/{visit_id}/cancel", response_model=VisitState)
def cancel_visit(
    store_id: UUID, visit_id: UUID, request: VisitCancelRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> VisitState:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        if visit["status"] == "cancelled":
            return visit_state(conn, visit)
        if visit["status"] != "arrived":
            raise conflict("VISIT_STATE_CONFLICT")
        if not request.reason.strip():
            raise HTTPException(422, detail={"code": "VISIT_CANCEL_REASON_REQUIRED"})
        if conn.execute(
            """SELECT 1 FROM sales_orders WHERE store_id=%s AND visit_id=%s
               AND status NOT IN ('paid','cancelled') LIMIT 1""", (store_id, visit_id),
        ).fetchone():
            raise conflict("VISIT_PAYMENT_REQUIRED")
        if visit_has_unsettled_or_retained_payment(conn, store_id, visit_id):
            raise conflict("VISIT_UNREFUNDED_PAYMENT")
        cancelled = complete_visit(conn, store_id, visit, account["id"], now,
                                   "visit_cancelled", status="cancelled", reason=request.reason.strip())
        return visit_state(conn, cancelled)


@router.post("/{visit_id}/depart", response_model=VisitState)
def depart_visit(
    store_id: UUID, visit_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> VisitState:
    with operation(store_id, account["id"], "seating.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        if visit["completed_at"] is not None:
            if visit["status"] != "completed":
                raise conflict("VISIT_STATE_CONFLICT")
            return visit_state(conn, visit)
        if conn.execute(
            """SELECT 1 FROM sales_orders WHERE store_id=%s AND visit_id=%s
               AND status NOT IN ('paid','cancelled') LIMIT 1""", (store_id, visit_id),
        ).fetchone():
            raise conflict("VISIT_PAYMENT_REQUIRED")
        if not visit_has_unsettled_or_retained_payment(conn, store_id, visit_id):
            raise conflict("VISIT_CANCEL_REQUIRED")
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
            """SELECT id,status,currency,net_amount,ordered_at,revision FROM sales_orders
               WHERE store_id=%s AND visit_id=%s ORDER BY ordered_at,id""",
            (store_id, visit_id),
        ).fetchall()
        linked_orders = []
        for order in orders:
            payments = conn.execute(
                """SELECT p.id,p.amount,p.currency,p.method_code,p.status,p.paid_at,
                          a.visit_customer_id,b.points_spent,b.coupon_id,b.coupon_discount,b.points_earned,
                          coalesce(refunds.amount,0) AS refunded_amount,
                          p.amount-coalesce(refunds.amount,0) AS refundable_amount
                   FROM payments p LEFT JOIN LATERAL (
                       SELECT sum(amount) AS amount FROM payment_adjustments
                       WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
                   ) AS refunds ON true
                   LEFT JOIN payment_customer_attributions a ON a.payment_id=p.id
                   LEFT JOIN payment_benefits b ON (b.payment_id,b.store_id)=(p.id,p.store_id)
                   WHERE p.store_id=%s AND p.order_id=%s ORDER BY p.paid_at,p.id""",
                (store_id, order["id"]),
            ).fetchall()
            items = order_snapshot(conn, order["id"], store_id)["items"]
            allocations = conn.execute(
                """SELECT a.order_item_id,a.payment_id,a.cash_amount,a.discount_amount,
                          coalesce(sum(r.amount),0) AS refunded_amount
                   FROM payment_item_allocations a LEFT JOIN payment_item_refunds r
                     ON (r.payment_id,r.order_item_id,r.store_id)=(a.payment_id,a.order_item_id,a.store_id)
                   WHERE a.order_id=%s AND a.store_id=%s
                   GROUP BY a.payment_id,a.order_item_id ORDER BY a.payment_id,a.order_item_id""",
                (order["id"], store_id),
            ).fetchall()
            allocations_by_item = {}
            for allocation in allocations:
                allocations_by_item.setdefault(str(allocation["order_item_id"]), []).append(allocation)
            for item in items:
                portions = allocations_by_item.get(item["id"], [])
                item["payment_allocations"] = portions
                item["paid_cash_amount"] = sum((part["cash_amount"] for part in portions), Decimal(0))
                item["refunded_cash_amount"] = sum((part["refunded_amount"] for part in portions), Decimal(0))
                item["refundable_amount"] = item["paid_cash_amount"] - item["refunded_cash_amount"]
            paid = sum((p["amount"] for p in payments if p["status"] == "paid"), Decimal(0))
            remaining = Decimal(0) if order["status"] == "cancelled" else order["net_amount"] - paid
            linked_orders.append({**order, "payments": payments, "items": items,
                                  "remaining_amount": remaining,
                                  "menu_refund_supported": bool(payments) and paid == sum(
                                      (row["cash_amount"] for row in allocations), Decimal(0))})
        active_orders = [order for order in linked_orders if order["status"] != "cancelled"]
        remaining_by_currency = {}
        for order in active_orders:
            currency = order["currency"]
            remaining_by_currency[currency] = remaining_by_currency.get(currency, Decimal(0)) + order["remaining_amount"]
        return {
            "visit": visit_state(conn, visit), "orders": linked_orders,
            "remaining_by_currency": remaining_by_currency,
            "total_quantity": sum((Decimal(item["quantity"]) for order in active_orders
                                   for item in order["items"] if item["status"] != "cancelled"), Decimal(0)),
        }


@router.post("/{visit_id}/members")
def attach_visit_member(
    store_id: UUID, visit_id: UUID, request: VisitMemberRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        if visit["status"] != "arrived":
            raise conflict("VISIT_STATE_CONFLICT")
        member = conn.execute(
            """SELECT m.store_customer_id,c.current_account_id FROM store_memberships m
               JOIN store_customers c ON (c.id,c.store_id)=(m.store_customer_id,m.store_id)
               WHERE m.id=%s AND m.store_id=%s AND m.status='active' FOR SHARE OF m,c""",
            (request.membership_id, store_id),
        ).fetchone()
        if member is None:
            raise HTTPException(404, detail={"code": "MEMBERSHIP_NOT_FOUND"})
        participant = conn.execute(
            """SELECT id FROM visit_customers WHERE store_id=%s AND visit_id=%s
               AND store_customer_id=%s""", (store_id, visit_id, member["store_customer_id"]),
        ).fetchone()
        if participant is None:
            has_primary = conn.execute(
                """SELECT 1 FROM visit_customers WHERE store_id=%s AND visit_id=%s
                   AND party_role='primary'""", (store_id, visit_id),
            ).fetchone()
            participant = conn.execute(
                """INSERT INTO visit_customers
                   (id,store_id,visit_id,store_customer_id,party_role,
                    confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (uuid4(), store_id, visit_id, member["store_customer_id"],
                 "participant" if has_primary else "primary", account["id"],
                 member["current_account_id"], now),
            ).fetchone()
        return {"visit_customer_id": participant["id"], "membership_id": request.membership_id,
                "store_customer_id": member["store_customer_id"]}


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
        ensure_order_revision(order, request)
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
        return order_change_response(after)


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
        ensure_order_revision(order, request)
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
        return order_change_response(after)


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
        ensure_order_revision(order, request)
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
        return order_change_response(after)


@router.patch("/{visit_id}/orders/{order_id}/items/{order_item_id}")
def change_unpaid_order_item(store_id: UUID, visit_id: UUID, order_id: UUID, order_item_id: UUID,
                             request: OrderLineChangeRequest,
                             account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    """Edit or remove a line that has never been included in a payment."""
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        order = conn.execute(
            "SELECT * FROM sales_orders WHERE id=%s AND store_id=%s AND visit_id=%s FOR UPDATE",
            (order_id, store_id, visit_id),
        ).fetchone()
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND"})
        fingerprint = {"operation": "change_unpaid_item", "order_item_id": str(order_item_id),
                       "quantity": request.quantity, "expected_revision": request.expected_revision}
        replay = existing_change(conn, store_id, order_id, request.source_key, "order_edited", fingerprint)
        if replay is not None:
            return replay
        ensure_order_revision(order, request)
        if visit["status"] != "arrived" or order["origin"] != "virtual_pos" or order["status"] != "placed":
            raise conflict("ORDER_CHANGE_NOT_ALLOWED")
        item = conn.execute(
            """SELECT * FROM sales_order_items WHERE id=%s AND order_id=%s AND store_id=%s FOR UPDATE""",
            (order_item_id, order_id, store_id),
        ).fetchone()
        if item is None:
            raise HTTPException(404, detail={"code": "ORDER_ITEM_NOT_FOUND"})
        if item["status"] == "cancelled" or item["discount_amount"]:
            raise conflict("ORDER_ITEM_CHANGE_NOT_ALLOWED")
        sums = conn.execute(
            """SELECT coalesce((SELECT sum(amount) FROM payments WHERE order_id=%s AND store_id=%s
                        AND status='paid'),0) AS paid,
                      coalesce(sum(cash_amount),0) AS allocated,
                      coalesce(bool_or(order_item_id=%s),false) AS item_allocated
               FROM payment_item_allocations WHERE order_id=%s AND store_id=%s""",
            (order_id, store_id, order_item_id, order_id, store_id),
        ).fetchone()
        if sums["paid"] != sums["allocated"]:
            raise conflict("ORDER_ITEM_PAYMENT_ALLOCATION_UNAVAILABLE")
        if sums["item_allocated"]:
            raise conflict("ORDER_ITEM_HAS_PAYMENT")
        line_amount = item["unit_price"] * request.quantity
        gross = order["gross_amount"] - item["line_amount"] + line_amount
        net = gross - order["discount_amount"]
        if gross > Decimal("9999999999.99") or net < sums["paid"]:
            raise conflict("ORDER_TOTAL_INVALID")
        before = order_snapshot(conn, order_id, store_id)
        conn.execute("DELETE FROM item_customer_attributions WHERE order_item_id=%s AND store_id=%s",
                     (order_item_id, store_id))
        if request.quantity == 0:
            conn.execute("UPDATE sales_order_items SET status='cancelled' WHERE id=%s AND store_id=%s",
                         (order_item_id, store_id))
        else:
            conn.execute("UPDATE sales_order_items SET quantity=%s,line_amount=%s WHERE id=%s AND store_id=%s",
                         (request.quantity, line_amount, order_item_id, store_id))
        has_items = conn.execute(
            "SELECT 1 FROM sales_order_items WHERE order_id=%s AND store_id=%s AND status<>'cancelled' LIMIT 1",
            (order_id, store_id),
        ).fetchone()
        state = "cancelled" if not has_items else "paid" if sums["paid"] and net == sums["paid"] else "placed"
        conn.execute("UPDATE sales_orders SET gross_amount=%s,net_amount=%s,status=%s WHERE id=%s AND store_id=%s",
                     (gross, net, state, order_id, store_id))
        after = order_snapshot(conn, order_id, store_id)
        save_order_change(conn, store_id, order_id, account["id"], "order_edited",
                          request.source_key, fingerprint, before, after, now)
        return order_change_response(after)


@router.post("/{visit_id}/orders/{order_id}/payments", status_code=201)
def record_payment(
    store_id: UUID, visit_id: UUID, order_id: UUID, request: PaymentRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        return record_order_payment(conn, store_id, visit, order_id, request, account["id"], now)


def record_order_payment(conn, store_id, visit, order_id, request, actor_id, now, *, checkout_cash_amount=None):
    visit_id = visit["id"]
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
    if visit["status"] != "arrived":
        raise conflict("VISIT_STATE_CONFLICT")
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
        checkout_cash_amount=checkout_cash_amount,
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
    allocate_payment_items(conn, order, payment_id, request.amount, Decimal(discount), paid)
    if request.visit_customer_id is not None:
        conn.execute(
            """INSERT INTO payment_customer_attributions
               (payment_id,order_id,store_id,visit_id,visit_customer_id,
                confirmed_by_account_id,confirmed_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (payment_id, order_id, store_id, visit_id, request.visit_customer_id,
             actor_id, now),
        )
    membership_benefits.apply_payment_benefits(
        conn, store_id=store_id, member=member, payment_id=payment_id,
        cash_amount=request.amount, coupon_id=request.coupon_id,
        points_spent=request.points_to_use, now=now,
    )
    if paid + request.amount == due:
        conn.execute(
            "UPDATE sales_orders SET status='paid' WHERE id=%s AND store_id=%s",
            (order_id, store_id),
        )
    return {"payment_id": payment_id, "order_id": order_id,
            "visit_id": visit_id, "visit_customer_id": request.visit_customer_id,
            "visit_completed": False,
             "discount_amount": discount, "remaining_amount": due - paid - request.amount}


def allocate_payment_items(conn, order, payment_id, cash, discount, previously_paid):
    items = conn.execute(
        """SELECT i.id,i.line_amount,coalesce(sum(a.cash_amount),0) AS paid,
                  coalesce(sum(a.discount_amount),0) AS discounted
           FROM sales_order_items i LEFT JOIN payment_item_allocations a
             ON (a.order_item_id,a.order_id,a.store_id)=(i.id,i.order_id,i.store_id)
           WHERE i.order_id=%s AND i.store_id=%s AND i.status<>'cancelled'
           GROUP BY i.id ORDER BY i.created_at,i.id""",
        (order["id"], order["store_id"]),
    ).fetchall()
    # A legacy split payment cannot identify which lines it settled.
    if (sum(i["paid"] for i in items) != previously_paid
            or sum(i["discounted"] for i in items) != order["discount_amount"]
            or sum(i["line_amount"] for i in items) != order["gross_amount"]):
        return
    for item in items:
        open_amount = item["line_amount"] - item["paid"] - item["discounted"]
        allocated_discount = min(discount, open_amount)
        allocated_cash = min(cash, open_amount - allocated_discount)
        if allocated_cash or allocated_discount:
            conn.execute(
                """INSERT INTO payment_item_allocations
                   (payment_id,order_item_id,order_id,store_id,cash_amount,discount_amount)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (payment_id, item["id"], order["id"], order["store_id"],
                 allocated_cash, allocated_discount),
            )
        cash -= allocated_cash
        discount -= allocated_discount
    if cash or discount:
        raise conflict("PAYMENT_ITEM_ALLOCATION_MISMATCH")


@router.post("/{visit_id}/checkout", status_code=201)
def checkout_visit(store_id: UUID, visit_id: UUID, request: CheckoutRequest,
                   account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "pos.manage") as (conn, now):
        visit = visit_for_store(conn, store_id, visit_id)
        fingerprint = request.model_dump(mode="json", exclude={"source_key"})
        if request.amount is not None:
            fingerprint["amount"] = format(request.amount.quantize(Decimal("0.01")), "f")
        existing = conn.execute(
            "SELECT visit_id,request_fingerprint,result FROM pos_checkouts WHERE store_id=%s AND source_key=%s",
            (store_id, request.source_key),
        ).fetchone()
        if existing:
            if existing["visit_id"] != visit_id or existing["request_fingerprint"] != fingerprint:
                raise conflict("PAYMENT_SOURCE_KEY_CONFLICT")
            return existing["result"]
        if visit["status"] != "arrived":
            raise conflict("VISIT_STATE_CONFLICT")
        if (request.mode == "split") != (request.amount is not None):
            raise HTTPException(422, detail={"code": "CHECKOUT_AMOUNT_MODE_MISMATCH"})
        orders = conn.execute(
            """SELECT o.id,o.currency,o.net_amount-coalesce((
                      SELECT sum(p.amount) FROM payments p
                      WHERE (p.order_id,p.store_id)=(o.id,o.store_id) AND p.status='paid'
                   ),0) AS remaining
               FROM sales_orders o WHERE o.store_id=%s AND o.visit_id=%s AND o.origin='virtual_pos'
                 AND o.status='placed' ORDER BY o.ordered_at,o.id FOR UPDATE""",
            (store_id, visit_id),
        ).fetchall()
        orders = [order for order in orders if order["remaining"] > 0]
        if not orders:
            raise conflict("VISIT_NO_AMOUNT_DUE")
        if len({order["currency"] for order in orders}) != 1:
            raise conflict("CHECKOUT_CURRENCY_MISMATCH")
        coupon_discount = 0
        if request.coupon_id:
            coupon = conn.execute(
                """SELECT discount_amount FROM issued_coupons
                   WHERE id=%s AND store_id=%s AND status='available'
                     AND valid_from<=%s AND expires_at>%s""",
                (request.coupon_id, store_id, now, now),
            ).fetchone()
            if coupon is None:
                raise conflict("COUPON_UNAVAILABLE")
            coupon_discount = coupon["discount_amount"]
        discount = request.points_to_use + coupon_discount
        if discount:
            target = next((order for order in orders if order["id"] == request.benefit_order_id), None)
            if request.benefit_order_id is None and len(orders) == 1:
                target = orders[0]
            if target is None or target["remaining"] <= discount:
                raise conflict("CHECKOUT_BENEFIT_ORDER_REQUIRED")
            orders = [target, *(order for order in orders if order != target)]
        total = sum(order["remaining"] for order in orders) - discount
        amount = total if request.mode == "full" else request.amount
        if amount > total:
            raise conflict("PAYMENT_EXCEEDS_ORDER")
        checkout_id = uuid4()
        payments = []
        remaining_cash = amount
        for index, order in enumerate(orders):
            if remaining_cash == 0:
                break
            cash = min(remaining_cash, order["remaining"] - (discount if index == 0 else 0))
            payment = PaymentRequest(
                source_key=f"checkout:{uuid5(NAMESPACE_URL, f'{checkout_id}:{order["id"]}')}",
                amount=cash, method_code=request.method_code, visit_customer_id=request.visit_customer_id,
                points_to_use=request.points_to_use if index == 0 else 0,
                coupon_id=request.coupon_id if index == 0 else None,
            )
            payments.append(record_order_payment(conn, store_id, visit, order["id"], payment, account["id"], now,
                                                 checkout_cash_amount=amount))
            remaining_cash -= cash
        result = json.loads(json.dumps({
            "checkout_id": checkout_id, "visit_id": visit_id, "payments": payments,
            "currency": orders[0]["currency"], "amount": amount, "discount_amount": discount,
            "remaining_amount": total - amount,
        }, default=str))
        conn.execute(
            """INSERT INTO pos_checkouts(id,store_id,visit_id,source_key,request_fingerprint,result)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (checkout_id, store_id, visit_id, request.source_key, Jsonb(fingerprint), Jsonb(result)),
        )
        return result
