"""Minimal, explicitly attributed merchant CRM analysis. No identity or notes leave this module."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo


from fastapi import HTTPException
from .... import auth
from ... import store_crm
from ...store_visit_writes import authorize


def _customer(conn, store_id: UUID, customer_id: UUID):
    store_crm.require_identified_customer(conn, store_id, customer_id)


def visit_analysis(account_id: UUID, store_id: UUID, customer_id: UUID, days=None, start_day=None, end_day=None):
    # Shared CRM owns the customer/visit relation and rechecks membership.
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        _customer(conn, store_id, customer_id)
        shared = store_crm.get_customer(store_id, customer_id, {"id": account_id})
        zone = ZoneInfo(conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"])
        period = None
        if days is not None or start_day is not None or end_day is not None:
            from .report_reads import _period
            period = _period(conn, store_id, days, start_day, end_day)
        member = conn.execute("""SELECT 1 FROM store_memberships
            WHERE store_id=%s AND store_customer_id=%s AND status='active' LIMIT 1""",
            (store_id,customer_id)).fetchone()
    records = {row["id"]:row for row in shared["visits"] if row["arrived_at"] is not None
               and (not period or period["start"] <= row["arrived_at"] < period["end"])}
    arrivals = sorted(row["arrived_at"] for row in records.values() if row["status"] != "cancelled")
    local = [value.astimezone(zone) for value in arrivals]
    intervals = [(b - a).total_seconds() / 86400 for a, b in zip(arrivals, arrivals[1:]) if b > a]
    weekdays = Counter(value.weekday() for value in local)
    hours = Counter(value.hour for value in local)
    cutoff = datetime.now(zone) - timedelta(days=30)
    return {"status": "ok", "customer_ref": str(customer_id), "visit_count": len(records),
            "period": {key:period[key] for key in ("start_date","end_date","timezone")} if period else None,
            "active_member":bool(member), "attended_count":len(arrivals),
            "cancelled_count":len(records)-len(arrivals), "repeat_by_records":len(records)>=2,
            "first_visit": arrivals[0].isoformat() if arrivals else None,
            "last_visit": arrivals[-1].isoformat() if arrivals else None,
            "average_interval_days": round(sum(intervals) / len(intervals), 1) if intervals else None,
            "weekday_names": ["월화수목금토일"[day]+"요일" for day, _ in weekdays.most_common(3)],
            "interval_sample": len(intervals), "top_weekdays": [day for day, _ in weekdays.most_common(3)],
            "top_hours": [hour for hour, _ in hours.most_common(3)],
            "visits_last_30_days": sum(value >= cutoff for value in local),
            "recent_visits": [value.isoformat() for value in reversed(arrivals[-10:])],
            "timezone": str(zone), "basis": "attributed_records_including_cancelled; patterns_attended_only; anonymous_excluded"}


def booking_analysis(account_id: UUID, store_id: UUID, customer_id: UUID):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        authorize(conn, account_id, store_id, "reservations.manage")
        _customer(conn, store_id, customer_id)
        reservations = conn.execute("""SELECT status,count(*) AS count FROM reservations
                                       WHERE store_id=%s AND store_customer_id=%s GROUP BY status""",
                                    (store_id, customer_id)).fetchall()
        waitlist = conn.execute("""SELECT status,count(*) AS count FROM waitlist_entries
                                   WHERE store_id=%s AND store_customer_id=%s GROUP BY status""",
                                (store_id, customer_id)).fetchall()
    rc = {row["status"]: int(row["count"]) for row in reservations}
    wc = {row["status"]: int(row["count"]) for row in waitlist}
    return {"status": "ok", "customer_ref": str(customer_id),
            "reservation_count": sum(rc.values()), "reservation_by_status": rc,
            "waitlist_count": sum(wc.values()), "waitlist_by_status": wc,
            "basis": "explicit_store_customer_id_only; account_or_name_only_records_excluded"}


def payment_menu_analysis(account_id: UUID, store_id: UUID, customer_id: UUID):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        authorize(conn, account_id, store_id, "pos.manage")
        _customer(conn, store_id, customer_id)
        shared = store_crm.get_customer(store_id, customer_id, {"id": account_id})
        payments = conn.execute("""SELECT p.id,p.currency,p.amount,p.paid_at,vc.visit_id,
                                        coalesce(sum(a.amount),0) AS refund_amount
                                  FROM visit_customers vc JOIN payment_customer_attributions pca
                                    ON (pca.visit_customer_id,pca.visit_id,pca.store_id)=(vc.id,vc.visit_id,vc.store_id)
                                  JOIN payments p ON (p.id,p.store_id)=(pca.payment_id,pca.store_id)
                                  LEFT JOIN payment_adjustments a ON (a.payment_id,a.store_id)=(p.id,p.store_id)
                                    AND a.kind='refund'
                                  WHERE vc.store_customer_id=%s AND vc.store_id=%s AND p.status='paid'
                                  GROUP BY p.id,vc.visit_id ORDER BY p.paid_at DESC,p.id DESC""",
                                (customer_id, store_id)).fetchall()
        menus = conn.execute("""SELECT i.name_snapshot,sum(a.attributed_quantity) AS quantity,
                                     count(DISTINCT i.order_id) AS order_count,max(i.created_at) AS last_ordered_at
                              FROM visit_customers vc JOIN item_customer_attributions a
                                ON (a.visit_customer_id,a.visit_id,a.store_id)=(vc.id,vc.visit_id,vc.store_id)
                              JOIN sales_order_items i ON (i.id,i.visit_id,i.store_id)=(a.order_item_id,a.visit_id,a.store_id)
                              JOIN sales_orders o ON (o.id,o.store_id)=(i.order_id,i.store_id)
                              WHERE vc.store_customer_id=%s AND vc.store_id=%s
                                AND o.status <> 'cancelled' AND i.status <> 'cancelled'
                              GROUP BY i.name_snapshot ORDER BY quantity DESC,i.name_snapshot LIMIT 10""",
                             (customer_id, store_id)).fetchall()
        # A payment identifies the payer, not who ate each item. Only report
        # whole, exclusively attributed orders as a separate fallback.
        paid_menus = []
        if payments and not menus:
            paid_menus = conn.execute("""
                WITH eligible AS (
                    SELECT DISTINCT p.order_id, p.store_id
                    FROM payments p
                    JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
                    WHERE p.store_id=%s AND p.id=ANY(%s) AND o.status='paid'
                      AND NOT EXISTS (
                          SELECT 1 FROM payments other
                          WHERE (other.store_id,other.order_id)=(p.store_id,p.order_id)
                            AND other.status='paid' AND NOT (other.id=ANY(%s)))
                )
                SELECT i.name_snapshot AS name, sum(i.quantity) AS quantity,
                       count(DISTINCT i.order_id) AS order_count
                FROM eligible e JOIN sales_order_items i USING (store_id,order_id)
                WHERE i.status <> 'cancelled'
                GROUP BY i.name_snapshot ORDER BY quantity DESC, name LIMIT 10
            """, (store_id, [p["id"] for p in payments if p["amount"] > p["refund_amount"]],
                  [p["id"] for p in payments])).fetchall()
    totals = defaultdict(lambda: {"gross": Decimal(0), "refund": Decimal(0), "visits": set(), "payments": 0})
    for row in payments:
        item = totals[row["currency"]]
        item["gross"] += row["amount"]
        item["refund"] += row["refund_amount"]
        item["visits"].add(row["visit_id"])
        item["payments"] += 1
    shared_net = {row["currency"]: row["amount"] for row in shared["personal_payment_totals_by_currency"]}
    if any(shared_net.get(currency) != item["gross"] - item["refund"] for currency, item in totals.items()):
        raise HTTPException(503, detail={"code": "CRM_PAYMENT_TOTAL_MISMATCH"})
    return {"status": "ok", "customer_ref": str(customer_id),
            "payment_totals": [{"currency": currency, "gross_amount": str(item["gross"]),
                                "refund_amount": str(item["refund"]),
                                "remaining_amount": str(shared_net[currency]),
                                "payment_count": item["payments"], "paid_visit_count": len(item["visits"]),
                                "average_per_paid_visit": str(round(shared_net[currency] / len(item["visits"]), 2))
                                if item["visits"] else None}
                               for currency, item in sorted(totals.items())],
            "recent_payments": [{"currency": row["currency"], "gross_amount": str(row["amount"]),
                                 "refund_amount": str(row["refund_amount"]),
                                 "remaining_amount": str(row["amount"] - row["refund_amount"]),
                                 "paid_at": row["paid_at"].isoformat()} for row in payments[:10]],
            "paid_order_menus": [{"name": m["name"], "quantity": str(m["quantity"]),
                                  "order_count": int(m["order_count"])} for m in paid_menus],
            "attributed_menus": [{"name": row["name_snapshot"], "quantity": str(row["quantity"]),
                                  "order_count": int(row["order_count"]),
                                  "last_ordered_at": row["last_ordered_at"].isoformat()}
                                 for row in menus],
            "basis": ("paid_order_menus_include_companions_not_personal_preferences; no_refund_menu_allocation"
                      if paid_menus else "explicit_payment_and_item_attribution; no_team_spend_or_refund_menu_allocation")}
