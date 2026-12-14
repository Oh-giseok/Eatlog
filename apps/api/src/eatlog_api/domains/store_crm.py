"""M06/M09 store CRM reads and notes, scoped to one active store membership."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/crm", tags=["store-crm"])


class NoteBody(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


def require_customer(conn, store_id: UUID, customer_id: UUID):
    row = conn.execute(
        """SELECT id,store_id,current_account_id,display_name,status,created_at
           FROM store_customers WHERE id=%s AND store_id=%s""",
        (customer_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "STORE_CUSTOMER_NOT_FOUND"})
    return row


def require_identified_customer(conn, store_id: UUID, customer_id: UUID):
    customer = require_customer(conn, store_id, customer_id)
    membership = conn.execute(
        """SELECT 1 FROM store_memberships
           WHERE store_id=%s AND store_customer_id=%s AND status='active'""",
        (store_id, customer_id),
    ).fetchone()
    if customer["current_account_id"] is None and membership is None:
        raise HTTPException(403, detail={"code": "CUSTOMER_IDENTITY_REQUIRED"})
    return customer


def can_read_customer_profiles(staff: dict) -> bool:
    permissions = staff["permissions"] if isinstance(staff["permissions"], dict) else {}
    return staff["role_code"] == "owner" or permissions.get("crm.customers.read") is True


def customer_profiles(conn, store_id: UUID, account_ids: list[UUID]) -> dict[UUID, dict]:
    if not account_ids:
        return {}
    rows = conn.execute(
        """SELECT sc.current_account_id,sc.id AS store_customer_id,sc.display_name,
                  EXISTS (SELECT 1 FROM store_memberships sm
                          WHERE sm.store_id=sc.store_id AND sm.store_customer_id=sc.id
                            AND sm.status='active') AS membership_linked
           FROM store_customers sc
           WHERE sc.store_id=%s AND sc.current_account_id=ANY(%s)""",
        (store_id, account_ids),
    ).fetchall()
    return {row["current_account_id"]: {
        "store_customer_id": row["store_customer_id"],
        "display_name": row["display_name"],
        "membership_linked": row["membership_linked"],
    } for row in rows}


def clean_body(value: str) -> str:
    body = value.strip()
    if not body:
        raise HTTPException(422, detail={"code": "NOTE_BODY_REQUIRED"})
    return body


@router.get("/summary")
def get_store_summary(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    start: AwareDatetime,
    end: AwareDatetime,
) -> dict:
    """Report actual arrivals and recorded paid amounts for one store and period.

    Visits are grouped by arrival time; payments by payment time. Paid totals
    are whole-visit amounts and are not assigned to any individual customer.
    """
    if start >= end:
        raise HTTPException(422, detail={"code": "INVALID_REPORT_PERIOD"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        visits = conn.execute(
            """SELECT count(*) AS visit_count,
                      count(*) FILTER (WHERE status='completed') AS completed_visit_count
               FROM visits WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s""",
            (store_id, start, end),
        ).fetchone()
        channels = conn.execute(
            """SELECT entry_channel,count(*) AS visit_count FROM visits
               WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s
               GROUP BY entry_channel ORDER BY entry_channel""",
            (store_id, start, end),
        ).fetchall()
        payments = conn.execute(
            """SELECT p.currency,sum(p.amount) AS paid_amount,
                      coalesce(sum(p.amount) FILTER (WHERE a.payment_id IS NOT NULL),0)
                        AS attributed_amount,
                      coalesce(sum(p.amount) FILTER (WHERE a.payment_id IS NULL),0)
                        AS unattributed_amount
               FROM payments p JOIN sales_orders o
                 ON (o.id,o.store_id)=(p.order_id,p.store_id)
               LEFT JOIN payment_customer_attributions a ON a.payment_id=p.id
               WHERE p.store_id=%s AND o.visit_id IS NOT NULL AND p.status='paid'
                 AND p.paid_at >= %s AND p.paid_at < %s
               GROUP BY p.currency ORDER BY p.currency""",
            (store_id, start, end),
        ).fetchall()
        refunds = conn.execute(
            """SELECT p.currency,sum(a.amount) AS refund_amount
               FROM payment_adjustments a JOIN payments p
                 ON (p.id,p.store_id)=(a.payment_id,a.store_id)
               JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
               WHERE a.store_id=%s AND o.visit_id IS NOT NULL AND a.kind='refund'
                 AND a.occurred_at >= %s AND a.occurred_at < %s
               GROUP BY p.currency""",
            (store_id, start, end),
        ).fetchall()
        by_currency = {row["currency"]: dict(row) for row in payments}
        for row in refunds:
            by_currency.setdefault(row["currency"], {
                "currency": row["currency"], "paid_amount": Decimal(0),
                "attributed_amount": Decimal(0), "unattributed_amount": Decimal(0),
            })["refund_amount"] = row["refund_amount"]
        for row in by_currency.values():
            row.setdefault("refund_amount", Decimal(0))
            row["net_amount"] = row["paid_amount"] - row["refund_amount"]
        return {
            "store_id": store_id, "period_start": start, "period_end": end,
            "visit_count": visits["visit_count"],
            "completed_visit_count": visits["completed_visit_count"],
            "visit_count_by_channel": channels,
            "paid_totals_by_currency": [by_currency[key] for key in sorted(by_currency)],
        }


@router.get("/daily-report")
def get_daily_report(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    days: Annotated[int, Query(ge=1, le=31)] = 7,
) -> dict:
    """Store-local daily arrivals and paid virtual POS amounts for a bounded period.

    Visits are counted on arrival, payments on payment time. A reservation or
    waitlist entry alone never contributes to a visit. Payment amounts are
    grouped by currency. Refunds are booked on the adjustment date.
    """
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        timezone_name = conn.execute(
            "SELECT timezone FROM stores WHERE id=%s", (store_id,),
        ).fetchone()["timezone"]
        timezone = ZoneInfo(timezone_name)
        today = datetime.now(timezone).date()
        first_day = today - timedelta(days=days - 1)
        period_start = datetime.combine(first_day, time.min, timezone)
        period_end = datetime.combine(today + timedelta(days=1), time.min, timezone)
        visits = conn.execute(
            """SELECT (arrived_at AT TIME ZONE %s)::date AS local_date,
                      count(*) AS visit_count,
                      coalesce(sum(party_size),0) AS visitor_count
               FROM visits
               WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s
               GROUP BY local_date ORDER BY local_date""",
            (timezone_name, store_id, period_start, period_end),
        ).fetchall()
        payments = conn.execute(
            """SELECT (p.paid_at AT TIME ZONE %s)::date AS local_date,
                      p.currency,sum(p.amount) AS paid_amount
               FROM payments p
               JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
               WHERE p.store_id=%s AND o.visit_id IS NOT NULL AND p.status='paid'
                 AND p.paid_at >= %s AND p.paid_at < %s
               GROUP BY local_date,p.currency ORDER BY local_date,p.currency""",
            (timezone_name, store_id, period_start, period_end),
        ).fetchall()
        refunds = conn.execute(
            """SELECT (a.occurred_at AT TIME ZONE %s)::date AS local_date,
                      p.currency,sum(a.amount) AS refund_amount
               FROM payment_adjustments a JOIN payments p
                 ON (p.id,p.store_id)=(a.payment_id,a.store_id)
               JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
               WHERE a.store_id=%s AND o.visit_id IS NOT NULL AND a.kind='refund'
                 AND a.occurred_at >= %s AND a.occurred_at < %s
               GROUP BY local_date,p.currency ORDER BY local_date,p.currency""",
            (timezone_name, store_id, period_start, period_end),
        ).fetchall()
        by_date = {
            first_day + timedelta(days=offset): {
                "date": (first_day + timedelta(days=offset)).isoformat(),
                "visit_count": 0, "visitor_count": 0, "paid_totals_by_currency": [],
                "refund_totals_by_currency": [], "net_totals_by_currency": [],
            }
            for offset in range(days)
        }
        totals: dict[str, Decimal] = {}
        refund_totals: dict[str, Decimal] = {}
        daily_money: dict[object, dict[str, dict[str, Decimal]]] = {}
        for row in visits:
            bucket = by_date[row["local_date"]]
            bucket["visit_count"] = row["visit_count"]
            bucket["visitor_count"] = row["visitor_count"]
        for row in payments:
            amount = row["paid_amount"]
            by_date[row["local_date"]]["paid_totals_by_currency"].append(
                {"currency": row["currency"], "paid_amount": str(amount)},
            )
            totals[row["currency"]] = totals.get(row["currency"], Decimal(0)) + amount
            daily_money.setdefault(row["local_date"], {}).setdefault(
                row["currency"], {"paid": Decimal(0), "refund": Decimal(0)},
            )["paid"] += amount
        for row in refunds:
            amount = row["refund_amount"]
            by_date[row["local_date"]]["refund_totals_by_currency"].append(
                {"currency": row["currency"], "refund_amount": str(amount)},
            )
            refund_totals[row["currency"]] = refund_totals.get(row["currency"], Decimal(0)) + amount
            daily_money.setdefault(row["local_date"], {}).setdefault(
                row["currency"], {"paid": Decimal(0), "refund": Decimal(0)},
            )["refund"] += amount
        for local_date, money in daily_money.items():
            by_date[local_date]["net_totals_by_currency"] = [
                {"currency": currency, "net_amount": str(values["paid"] - values["refund"])}
                for currency, values in sorted(money.items())
            ]
        return {
            "store_id": store_id, "timezone": timezone_name, "days": days,
            "period_start": period_start, "period_end": period_end,
            "visit_count": sum(row["visit_count"] for row in by_date.values()),
            "visitor_count": sum(row["visitor_count"] for row in by_date.values()),
            "paid_totals_by_currency": [
                {"currency": currency, "paid_amount": str(amount)}
                for currency, amount in sorted(totals.items())
            ],
            "refund_totals_by_currency": [
                {"currency": currency, "refund_amount": str(amount)}
                for currency, amount in sorted(refund_totals.items())
            ],
            "net_totals_by_currency": [
                {"currency": currency, "net_amount": str(totals.get(currency, Decimal(0)) - refund_totals.get(currency, Decimal(0)))}
                for currency in sorted(totals.keys() | refund_totals.keys())
            ],
            "daily": list(by_date.values()),
        }


@router.get("/no-show-report")
def get_no_show_report(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    days: Annotated[int, Query(ge=1, le=31)] = 7,
) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        timezone_name = conn.execute(
            "SELECT timezone FROM stores WHERE id=%s", (store_id,),
        ).fetchone()["timezone"]
        timezone = ZoneInfo(timezone_name)
        today = datetime.now(timezone).date()
        first_day = today - timedelta(days=days - 1)
        start = datetime.combine(first_day, time.min, timezone)
        end = datetime.combine(today + timedelta(days=1), time.min, timezone)
        rows = conn.execute(
            """SELECT (scheduled_start AT TIME ZONE %s)::date AS local_date,
                      status,count(*) AS count
               FROM reservations
               WHERE store_id=%s AND scheduled_start >= %s AND scheduled_start < %s
               GROUP BY local_date,status ORDER BY local_date,status""",
            (timezone_name, store_id, start, end),
        ).fetchall()
        daily = [
            {"date": (first_day + timedelta(days=offset)).isoformat(),
             "reservation_count": 0, "no_show_count": 0,
             "grace_expired_count": 0, "cancelled_count": 0}
            for offset in range(days)
        ]
        for row in rows:
            bucket = daily[(row["local_date"] - first_day).days]
            bucket["reservation_count"] += row["count"]
            key = {"no_show": "no_show_count", "grace_expired": "grace_expired_count",
                   "cancelled": "cancelled_count"}.get(row["status"])
            if key:
                bucket[key] += row["count"]
        return {"store_id": store_id, "timezone": timezone_name, "days": days,
                "period_start": start, "period_end": end,
                "reservation_count": sum(row["reservation_count"] for row in daily),
                "no_show_count": sum(row["no_show_count"] for row in daily),
                "grace_expired_count": sum(row["grace_expired_count"] for row in daily),
                "cancelled_count": sum(row["cancelled_count"] for row in daily),
                "daily": daily}


@router.get("/visits")
def list_visits(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "visits.read")
        return conn.execute(
            """SELECT v.id,v.store_id,v.reservation_id,v.waitlist_entry_id,
                      v.entry_channel,v.party_size,v.status,v.arrived_at,v.completed_at
               FROM visits v
               WHERE v.store_id=%s AND v.status<>'cancelled' ORDER BY v.arrived_at DESC,v.id LIMIT %s""",
            (store_id, limit),
        ).fetchall()


@router.get("/visits/{visit_id}")
def get_visit(
    store_id: UUID, visit_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "visits.read")
        authorize(conn, account["id"], store_id, "crm.customers.read")
        visit = conn.execute(
            """SELECT id,store_id,reservation_id,waitlist_entry_id,entry_channel,
                      party_size,status,arrived_at,completed_at
               FROM visits WHERE id=%s AND store_id=%s""", (visit_id, store_id),
        ).fetchone()
        if visit is None:
            raise HTTPException(404, detail={"code": "VISIT_NOT_FOUND"})
        customers = conn.execute(
            """SELECT vc.id AS visit_customer_id,vc.store_customer_id,vc.party_role,
                      vc.confirmed_at,sc.display_name,sc.current_account_id
               FROM visit_customers vc JOIN store_customers sc
                 ON (sc.id,sc.store_id)=(vc.store_customer_id,vc.store_id)
               WHERE vc.visit_id=%s AND vc.store_id=%s ORDER BY vc.confirmed_at,vc.id""",
            (visit_id, store_id),
        ).fetchall()
        personal = conn.execute(
            """SELECT pca.visit_customer_id,p.currency,
                      sum(p.amount - coalesce(refunds.amount,0)) AS amount
               FROM payment_customer_attributions pca
               JOIN payments p ON (p.id,p.order_id,p.store_id)=(pca.payment_id,pca.order_id,pca.store_id)
               LEFT JOIN LATERAL (
                   SELECT sum(amount) AS amount FROM payment_adjustments
                   WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
               ) AS refunds ON true
               WHERE pca.visit_id=%s AND pca.store_id=%s AND p.status='paid'
               GROUP BY pca.visit_customer_id,p.currency""",
            (visit_id, store_id),
        ).fetchall()
        personal_by_customer = {}
        for row in personal:
            personal_by_customer.setdefault(row["visit_customer_id"], []).append(
                {"currency": row["currency"], "amount": row["amount"]}
            )
        customers = [
            {**row, "personal_payments": personal_by_customer.get(row["visit_customer_id"], [])}
            for row in customers
        ]
        orders = conn.execute(
            """SELECT o.id,o.status,o.currency,o.net_amount,o.ordered_at,
                      coalesce(sum(p.amount) FILTER (WHERE p.status='paid'),0) AS paid_amount,
                      coalesce(sum(refunds.amount) FILTER (WHERE p.status='paid'),0) AS refunded_amount
               FROM sales_orders o LEFT JOIN payments p
                 ON (p.order_id,p.store_id)=(o.id,o.store_id)
               LEFT JOIN LATERAL (
                   SELECT sum(amount) AS amount FROM payment_adjustments
                   WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
               ) AS refunds ON true
               WHERE o.visit_id=%s AND o.store_id=%s
               GROUP BY o.id ORDER BY o.ordered_at,o.id""",
            (visit_id, store_id),
        ).fetchall()
        payment_totals = conn.execute(
            """SELECT p.currency,sum(p.amount) AS paid_amount,
                      sum(coalesce(refunds.amount,0)) AS refunded_amount,
                      sum(p.amount - coalesce(refunds.amount,0)) AS net_amount,
                      coalesce(sum(p.amount) FILTER (WHERE pca.payment_id IS NOT NULL),0)
                        AS attributed_amount,
                      coalesce(sum(p.amount) FILTER (WHERE pca.payment_id IS NULL),0)
                        AS unattributed_amount
               FROM payments p JOIN sales_orders o
                 ON (o.id,o.store_id)=(p.order_id,p.store_id)
               LEFT JOIN payment_customer_attributions pca ON pca.payment_id=p.id
               LEFT JOIN LATERAL (
                   SELECT sum(amount) AS amount FROM payment_adjustments
                   WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
               ) AS refunds ON true
               WHERE o.visit_id=%s AND o.store_id=%s AND p.status='paid'
               GROUP BY p.currency ORDER BY p.currency""",
            (visit_id, store_id),
        ).fetchall()
        return {"visit": visit, "customers": customers, "orders": orders,
                "payment_totals_by_currency": payment_totals}


@router.get("/customers")
def list_customers(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    identified_only: bool = False,
) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "crm.customers.read")
        return conn.execute(
            """SELECT sc.id,sc.store_id,sc.display_name,sc.current_account_id,
                      sc.status,(sc.current_account_id IS NOT NULL) AS app_linked,
                      EXISTS (SELECT 1 FROM store_memberships sm
                              WHERE sm.store_id=sc.store_id AND sm.store_customer_id=sc.id
                                AND sm.status='active') AS membership_linked,
                      count(DISTINCT v.id) AS visit_count,
                      max(v.arrived_at) AS last_visited_at
               FROM store_customers sc LEFT JOIN visit_customers vc
                 ON (vc.store_customer_id,vc.store_id)=(sc.id,sc.store_id)
               LEFT JOIN visits v ON (v.id,v.store_id)=(vc.visit_id,vc.store_id) AND v.status<>'cancelled'
               WHERE sc.store_id=%s AND (NOT %s OR sc.current_account_id IS NOT NULL
                 OR EXISTS (SELECT 1 FROM store_memberships sm
                            WHERE sm.store_id=sc.store_id AND sm.store_customer_id=sc.id
                              AND sm.status='active'))
               GROUP BY sc.id
               ORDER BY last_visited_at DESC NULLS LAST,sc.id LIMIT %s""",
            (store_id, identified_only, limit),
        ).fetchall()


@router.get("/anonymous-visits")
def list_anonymous_visits(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict]:
    """Visit rows without an identified app or active store member; never person records."""
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "crm.customers.read")
        return conn.execute(
            """SELECT v.id AS visit_id,v.arrived_at,v.party_size,v.status,v.entry_channel,
                      (SELECT sr.label FROM seat_allocations sa
                         JOIN seating_resources sr ON (sr.id,sr.store_id)=(sa.resource_id,sa.store_id)
                        WHERE sa.visit_id=v.id AND sa.store_id=v.store_id
                        ORDER BY sa.created_at DESC,sa.id LIMIT 1) AS table_label
               FROM visits v
               WHERE v.store_id=%s AND v.status<>'cancelled'
                 AND NOT EXISTS (
                   SELECT 1 FROM reservations r
                   WHERE (r.id,r.store_id)=(v.reservation_id,v.store_id)
                     AND r.booked_by_account_id IS NULL AND r.store_customer_id IS NULL
                     AND nullif(trim(r.contact_name_snapshot),'') IS NOT NULL
                     AND nullif(regexp_replace(r.contact_phone_snapshot,'[^0-9]','','g'),'') IS NOT NULL)
                 AND NOT EXISTS (
                   SELECT 1 FROM visit_customers vc
                   JOIN store_customers sc ON (sc.id,sc.store_id)=(vc.store_customer_id,vc.store_id)
                   WHERE vc.visit_id=v.id AND vc.store_id=v.store_id
                     AND (sc.current_account_id IS NOT NULL OR EXISTS (
                       SELECT 1 FROM store_memberships sm
                       WHERE sm.store_id=sc.store_id AND sm.store_customer_id=sc.id
                         AND sm.status='active')))
               ORDER BY v.arrived_at DESC,v.id LIMIT %s""",
            (store_id, limit),
        ).fetchall()


@router.get("/phone-reservation-customers")
def list_phone_reservation_customers(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[dict]:
    """Group store-scoped phone bookings by entered phone and name, without asserting identity."""
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "crm.customers.read")
        return conn.execute(
            """SELECT max(trim(r.contact_name_snapshot)) AS display_name,
                      regexp_replace(r.contact_phone_snapshot,'[^0-9]','','g') AS phone,
                      count(*) AS reservation_count,
                      count(DISTINCT v.id) AS visit_count,
                      max(v.arrived_at) AS last_visited_at,
                      max(r.scheduled_start) AS last_reserved_at
               FROM reservations r LEFT JOIN visits v
                 ON (v.reservation_id,v.store_id)=(r.id,r.store_id) AND v.status<>'cancelled'
               WHERE r.store_id=%s AND r.booked_by_account_id IS NULL
                 AND r.store_customer_id IS NULL
                 AND nullif(trim(r.contact_name_snapshot),'') IS NOT NULL
                 AND nullif(regexp_replace(r.contact_phone_snapshot,'[^0-9]','','g'),'') IS NOT NULL
               GROUP BY regexp_replace(r.contact_phone_snapshot,'[^0-9]','','g'),
                        lower(trim(r.contact_name_snapshot))
               ORDER BY last_visited_at DESC NULLS LAST,last_reserved_at DESC,phone LIMIT %s""",
            (store_id, limit),
        ).fetchall()


@router.get("/customers/{customer_id}")
def get_customer(
    store_id: UUID, customer_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "crm.customers.read")
        customer = require_customer(conn, store_id, customer_id)
        visits = conn.execute(
            """SELECT v.id,v.entry_channel,v.status,v.arrived_at,v.completed_at
               FROM visit_customers vc JOIN visits v
                 ON (v.id,v.store_id)=(vc.visit_id,vc.store_id)
               WHERE vc.store_customer_id=%s AND vc.store_id=%s
               ORDER BY v.arrived_at DESC,v.id""",
            (customer_id, store_id),
        ).fetchall()
        personal_payments = conn.execute(
            """SELECT p.currency,sum(p.amount - coalesce(refunds.amount,0)) AS amount
               FROM visit_customers vc JOIN payment_customer_attributions pca
                 ON (pca.visit_customer_id,pca.visit_id,pca.store_id)=(vc.id,vc.visit_id,vc.store_id)
               JOIN payments p ON p.id=pca.payment_id
               LEFT JOIN LATERAL (
                   SELECT sum(amount) AS amount FROM payment_adjustments
                   WHERE payment_id=p.id AND store_id=p.store_id AND kind='refund'
               ) AS refunds ON true
               WHERE vc.store_customer_id=%s AND vc.store_id=%s AND p.status='paid'
               GROUP BY p.currency ORDER BY p.currency""",
            (customer_id, store_id),
        ).fetchall()
        return {"customer": customer, "visits": visits,
                "personal_payment_totals_by_currency": personal_payments}


@router.get("/customers/{customer_id}/notes")
def list_notes(
    store_id: UUID, customer_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "crm.notes.read")
        require_identified_customer(conn, store_id, customer_id)
        return conn.execute(
            """SELECT id,store_id,store_customer_id,visit_id,author_account_id,
                      body,created_at,updated_at FROM customer_notes
               WHERE store_id=%s AND store_customer_id=%s
               ORDER BY created_at DESC,id""",
            (store_id, customer_id),
        ).fetchall()


@router.post("/customers/{customer_id}/notes", status_code=201)
def create_note(
    store_id: UUID, customer_id: UUID, request: NoteBody,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    body = clean_body(request.body)
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "crm.notes.write")
        require_identified_customer(conn, store_id, customer_id)
        note_id = uuid4()
        return conn.execute(
            """INSERT INTO customer_notes
               (id,store_id,store_customer_id,author_account_id,body)
               VALUES (%s,%s,%s,%s,%s)
               RETURNING id,store_id,store_customer_id,visit_id,author_account_id,
                         body,created_at,updated_at""",
            (note_id, store_id, customer_id, account["id"], body),
        ).fetchone()


@router.patch("/customers/{customer_id}/notes/{note_id}")
def update_note(
    store_id: UUID, customer_id: UUID, note_id: UUID, request: NoteBody,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    body = clean_body(request.body)
    with auth.service_connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "crm.notes.write")
        require_identified_customer(conn, store_id, customer_id)
        note = conn.execute(
            """SELECT id,author_account_id FROM customer_notes
               WHERE id=%s AND store_id=%s AND store_customer_id=%s FOR UPDATE""",
            (note_id, store_id, customer_id),
        ).fetchone()
        if note is None:
            raise HTTPException(404, detail={"code": "NOTE_NOT_FOUND"})
        if staff["role_code"] != "owner" and note["author_account_id"] != account["id"]:
            raise HTTPException(403, detail={"code": "NOTE_EDIT_DENIED"})
        return conn.execute(
            """UPDATE customer_notes SET body=%s,updated_at=statement_timestamp()
               WHERE id=%s AND store_id=%s AND store_customer_id=%s
               RETURNING id,store_id,store_customer_id,visit_id,author_account_id,
                         body,created_at,updated_at""",
            (body, note_id, store_id, customer_id),
        ).fetchone()


@router.delete("/customers/{customer_id}/notes/{note_id}")
def delete_note(
    store_id: UUID, customer_id: UUID, note_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "crm.notes.write")
        require_identified_customer(conn, store_id, customer_id)
        note = conn.execute(
            """SELECT id,author_account_id FROM customer_notes
               WHERE id=%s AND store_id=%s AND store_customer_id=%s FOR UPDATE""",
            (note_id, store_id, customer_id),
        ).fetchone()
        if note is None:
            raise HTTPException(404, detail={"code": "NOTE_NOT_FOUND"})
        if staff["role_code"] != "owner" and note["author_account_id"] != account["id"]:
            raise HTTPException(403, detail={"code": "NOTE_EDIT_DENIED"})
        conn.execute(
            "DELETE FROM customer_notes WHERE id=%s AND store_id=%s AND store_customer_id=%s",
            (note_id, store_id, customer_id),
        )
        return {"note_id": note_id, "deleted": True}
