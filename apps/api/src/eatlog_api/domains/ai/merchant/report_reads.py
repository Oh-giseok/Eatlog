"""Store-scoped provisional READ aggregates for the merchant assistant.

These figures describe recorded events, not forecasts or occupancy.
The service owns the provisional definitions; the agent and UI only display them.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .... import auth
from .waitlist_reads import queue_counts
from ... import store_crm
from ...store_visit_writes import authorize


def _window(conn, store_id, start_day: date, end_day: date):
    if end_day < start_day or (end_day - start_day).days > 90:
        raise HTTPException(422, detail={"code": "INVALID_REPORT_PERIOD"})
    row = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
    zone = ZoneInfo(row["timezone"])
    start = datetime.combine(start_day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(end_day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    return row["timezone"], start, end


def _period(conn, store_id, days, start_day, end_day):
    if (start_day is None) != (end_day is None):
        raise HTTPException(422, detail={"code": "INVALID_REPORT_PERIOD"})
    if start_day is None:
        zone_row = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
        if zone_row is None:
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        today = datetime.now(ZoneInfo(zone_row["timezone"])).date()
        start_day, end_day = today - timedelta(days=days - 1), today
    zone, start, end = _window(conn, store_id, start_day, end_day)
    return {"start_date": start_day.isoformat(), "end_date": end_day.isoformat(),
            "timezone": zone, "start": start, "end": end}


def operations_report(account_id, store_id, days=7, start_day=None, end_day=None):
    """Full-store counts; no bounded list is used as a denominator."""
    with auth.connection() as conn, conn.transaction():
        for permission in ("reservations.manage", "visits.read", "reports.read"):
            authorize(conn, account_id, store_id, permission)
        p = _period(conn, store_id, days, start_day, end_day)
        reservations = conn.execute(
            """SELECT status,count(*) AS count FROM reservations
               WHERE store_id=%s AND scheduled_start >= %s AND scheduled_start < %s
               GROUP BY status ORDER BY status""", (store_id, p["start"], p["end"])).fetchall()
        waitlist = conn.execute(
            """SELECT status,count(*) AS count FROM waitlist_entries
               WHERE store_id=%s AND service_date >= %s AND service_date <= %s
               GROUP BY status ORDER BY status""", (store_id, p["start_date"], p["end_date"])).fetchall()
        visits = conn.execute(
            """SELECT count(*) AS count,coalesce(sum(party_size),0) AS guests FROM visits
               WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s""",
            (store_id, p["start"], p["end"])).fetchone()
        hourly = conn.execute(
            """SELECT extract(hour from arrived_at AT TIME ZONE %s)::integer AS hour,
                      count(*) AS visit_count,coalesce(sum(party_size),0) AS guest_count
               FROM visits WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s
               GROUP BY hour ORDER BY hour""", (p["timezone"], store_id, p["start"], p["end"])).fetchall()
        timing = conn.execute(
            """SELECT count(*) FILTER (WHERE admitted_at IS NOT NULL AND admitted_at >= registered_at) AS admitted_sample,
                      avg(extract(epoch from admitted_at-registered_at)/60)
                        FILTER (WHERE admitted_at IS NOT NULL AND admitted_at >= registered_at) AS wait_minutes,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch from admitted_at-registered_at)/60)
                        FILTER (WHERE admitted_at >= registered_at) AS median_minutes,
                      max(extract(epoch from admitted_at-registered_at)/60)
                        FILTER (WHERE admitted_at >= registered_at) AS max_minutes,
                      count(*) FILTER (WHERE admitted_at-registered_at>interval '24 hours') AS over_day_count,
                      count(*) FILTER (WHERE admitted_at IS NOT NULL AND last_call IS NOT NULL
                                            AND admitted_at >= last_call) AS call_sample,
                      avg(extract(epoch from admitted_at-last_call)/60)
                        FILTER (WHERE admitted_at IS NOT NULL AND last_call IS NOT NULL
                                     AND admitted_at >= last_call) AS call_minutes
               FROM (SELECT w.registered_at,w.admitted_at,
                            (SELECT max(e.occurred_at) FROM waitlist_events e
                             WHERE e.waitlist_entry_id=w.id AND e.occurred_at <= w.admitted_at
                               AND e.event_type IN ('waitlist_called','waitlist_recalled')) AS last_call
                     FROM waitlist_entries w WHERE w.store_id=%s
                       AND w.service_date >= %s AND w.service_date <= %s
                       AND w.status='admitted') x""",
            (store_id, p["start_date"], p["end_date"])).fetchone()
        r_counts = {row["status"]: int(row["count"]) for row in reservations}
        w_counts = {row["status"]: int(row["count"]) for row in waitlist}
        total = sum(r_counts.values())
        return {"status": "ok", "period": {k: p[k] for k in ("start_date", "end_date", "timezone")},
                "reservation_total": total, "reservation_by_status": r_counts,
                "cancellation_percent": round(100 * r_counts.get("cancelled", 0) / total, 1) if total else None,
                "no_show_percent": round(100 * r_counts.get("no_show", 0) / total, 1) if total else None,
                "waitlist_total": sum(w_counts.values()), "waitlist_by_status": w_counts,
                "visit_count": int(visits["count"]), "guest_count": int(visits["guests"]),
                "hourly_arrivals": [dict(row) for row in hourly],
                "admitted_sample": int(timing["admitted_sample"]),
                "median_wait_minutes": round(timing["median_minutes"],1) if timing.get("median_minutes") is not None else None,
                "max_wait_minutes": round(timing["max_minutes"],1) if timing.get("max_minutes") is not None else None,
                "over_day_count": timing.get("over_day_count"),
                "average_wait_minutes": round(timing["wait_minutes"], 1) if timing["wait_minutes"] is not None else None,
                "call_sample": int(timing["call_sample"]),
                "average_call_to_admit_minutes": round(timing["call_minutes"], 1) if timing["call_minutes"] is not None else None,
                "basis": "provisional_current_status_and_actual_arrival; last_valid_call_event"}


def unsettled_orders(account_id, store_id, start_day=None, end_day=None):
    """A placed virtual POS order has not completed settlement; partial payments may exist."""
    if (start_day is None) != (end_day is None):
        raise HTTPException(422, detail={"code": "INVALID_REPORT_PERIOD"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "pos.manage")
        period = _period(conn, store_id, 7, start_day, end_day) if start_day else None
        start = period['start'] if period else None
        end = period['end'] if period else None
        rows = conn.execute(
            """SELECT count(*) AS count FROM sales_orders
               WHERE store_id=%s AND origin='virtual_pos' AND status='placed'
                 AND (%s::timestamptz IS NULL OR ordered_at >= %s)
                 AND (%s::timestamptz IS NULL OR ordered_at < %s)""",
            (store_id, start, start, end, end)).fetchone()
    return {"status": "ok", "unsettled_count": rows["count"],
            "start_date": period["start_date"] if period else None,
            "end_date": period["end_date"] if period else None,
            "basis": "placed virtual POS orders, including partially paid orders"}


def pos_report(account_id, store_id, days=7, start_day=None, end_day=None):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reports.read")
        p = _period(conn, store_id, days, start_day, end_day)
        orders = conn.execute(
            """SELECT status,count(*) AS count FROM sales_orders WHERE store_id=%s
               AND ordered_at >= %s AND ordered_at < %s GROUP BY status ORDER BY status""",
            (store_id, p["start"], p["end"])).fetchall()
        popular = conn.execute(
            """SELECT i.name_snapshot AS name,o.currency,sum(i.quantity) AS quantity,
                      count(DISTINCT o.id) AS orders, min(i.unit_price) AS min_price,
                      max(i.unit_price) AS max_price, sum(i.line_amount) AS item_amount,
                      sum(i.discount_amount) AS item_discount
               FROM sales_order_items i JOIN sales_orders o ON (o.id,o.store_id)=(i.order_id,i.store_id)
               WHERE o.store_id=%s AND o.ordered_at >= %s AND o.ordered_at < %s
                 AND o.status <> 'cancelled' AND i.status <> 'cancelled'
               GROUP BY i.name_snapshot,o.currency ORDER BY quantity DESC,i.name_snapshot LIMIT 20""",
            (store_id, p["start"], p["end"])).fetchall()
        return {"status": "ok", "period": {k: p[k] for k in ("start_date", "end_date", "timezone")},
                "orders_by_status": {row["status"]: int(row["count"]) for row in orders},
                "popular_menu": [{"name": row["name"], "currency": row["currency"],
                                  "quantity": str(row["quantity"]), "orders":row["orders"],
                                  **{k:str(row[k]) for k in ("min_price","max_price","item_amount","item_discount")}}
                                 for row in popular],
                "basis": "recorded_pos_item_quantity_excluding_cancelled; no_refund_adjustment"}


def recorded_payments(account_id, store_id, days=7, start_day=None, end_day=None):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reports.read")
        p = _period(conn, store_id, days, start_day, end_day)
        start, end = p["start"], p["end"]
        first = date.fromisoformat(p["start_date"])
        length = (date.fromisoformat(p["end_date"]) - first).days + 1
        _, previous_start, _ = _window(conn, store_id, first - timedelta(days=length), first - timedelta(days=1))
    current = store_crm.get_store_summary(store_id, {"id": account_id}, start, end)
    previous = store_crm.get_store_summary(store_id, {"id": account_id}, previous_start, start)
    def amounts(summary):
        return [{"currency": row["currency"], "paid_amount": str(row["paid_amount"]),
                 "refund_amount": str(row["refund_amount"]), "net_amount": str(row["net_amount"])}
                for row in summary["paid_totals_by_currency"]]
    return {"status": "ok", "period": {k: p[k] for k in ("start_date", "end_date", "timezone")},
            "current": amounts(current), "previous": amounts(previous),
            "previous_start": previous_start.isoformat(), "previous_end": start.isoformat(),
            "basis": "payment_date_paid_minus_refund_date_refunds; recorded_virtual_pos_not_settled_revenue"}


def refund_records(account_id, store_id, days=7, start_day=None, end_day=None, offset=0):
    """Store-scoped refund events; full/partial means cumulative state after each event."""
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reports.read")
        authorize(conn, account_id, store_id, "pos.manage")
        p = _period(conn, store_id, days, start_day, end_day)
        base = """WITH ordered AS (
            SELECT a.id,a.payment_id,a.amount,a.occurred_at,p.amount AS paid_amount,p.currency,
                   sum(a.amount) OVER (PARTITION BY a.payment_id ORDER BY a.occurred_at,a.id) AS cumulative
            FROM payment_adjustments a JOIN payments p ON (p.id,p.store_id)=(a.payment_id,a.store_id)
            JOIN sales_orders o ON (o.id,o.store_id)=(p.order_id,p.store_id)
            WHERE a.store_id=%s AND a.kind='refund' AND p.status='paid' AND o.visit_id IS NOT NULL
        )"""
        totals = conn.execute(base + """
            SELECT currency,count(*) AS count,sum(amount) AS amount,
                   count(*) FILTER (WHERE cumulative >= paid_amount) AS full_count,
                   count(*) FILTER (WHERE cumulative < paid_amount) AS partial_count
            FROM ordered WHERE occurred_at >= %s AND occurred_at < %s
            GROUP BY currency ORDER BY currency""", (store_id, p["start"], p["end"])).fetchall()
        rows = conn.execute(base + """
            SELECT id,payment_id,amount,paid_amount,currency,occurred_at,cumulative
            FROM ordered WHERE occurred_at >= %s AND occurred_at < %s
            ORDER BY occurred_at DESC,id DESC LIMIT 21 OFFSET %s""", (store_id, p["start"], p["end"], offset)).fetchall()
    total_count = sum(int(row["count"]) for row in totals)
    return {"status": "ok" if totals else "no_results",
            "period": {k: p[k] for k in ("start_date", "end_date", "timezone")},
            "total": total_count, "offset": offset,
            "totals": [{"currency": r["currency"], "count": int(r["count"]), "amount": str(r["amount"]),
                        "full_count": int(r["full_count"]), "partial_count": int(r["partial_count"])} for r in totals],
            "refunds": [{"refund_ref": str(r["id"]), "payment_ref": str(r["payment_id"]),
                         "amount": str(r["amount"]), "currency": r["currency"],
                         "occurred_at": r["occurred_at"].isoformat(),
                         "type": "full_after_refund" if r["cumulative"] >= r["paid_amount"] else "partial_after_refund"}
                        for r in rows[:20]], "more_results": total_count > offset + 20,
            "basis": "refund_event_date; cumulative_payment_refunds; recorded_virtual_pos_only"}


def no_show_report(account_id, store_id, days=7, start_day=None, end_day=None):
    """Use shared 7/30 day contract; retain the same state/date basis for other ranges."""
    if start_day is None and end_day is None and days in (7, 30):
        shared = store_crm.get_no_show_report(store_id, {"id": account_id}, days)
        return {"status": "ok", **{k: shared[k] for k in
                ("timezone", "days", "period_start", "period_end", "reservation_count",
                 "no_show_count", "grace_expired_count", "cancelled_count", "daily")},
                "basis": "shared_store_crm_scheduled_date_current_status; no_rate"}
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reports.read")
        p = _period(conn, store_id, days, start_day, end_day)
        rows = conn.execute("""SELECT (scheduled_start AT TIME ZONE %s)::date AS local_date,
                                    status,count(*) AS count FROM reservations
                               WHERE store_id=%s AND scheduled_start >= %s AND scheduled_start < %s
                               GROUP BY local_date,status ORDER BY local_date,status""",
                            (p["timezone"], store_id, p["start"], p["end"])).fetchall()
    first, last = date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"])
    daily = [{"date": (first + timedelta(days=i)).isoformat(), "reservation_count": 0,
              "no_show_count": 0, "grace_expired_count": 0, "cancelled_count": 0}
             for i in range((last - first).days + 1)]
    for row in rows:
        bucket = daily[(row["local_date"] - first).days]
        bucket["reservation_count"] += int(row["count"])
        field = {"no_show": "no_show_count", "grace_expired": "grace_expired_count",
                 "cancelled": "cancelled_count"}.get(row["status"])
        if field:
            bucket[field] += int(row["count"])
    return {"status": "ok", "timezone": p["timezone"], "days": len(daily),
            "period_start": p["start"].isoformat(), "period_end": p["end"].isoformat(),
            **{field: sum(day[field] for day in daily) for field in
               ("reservation_count", "no_show_count", "grace_expired_count", "cancelled_count")},
            "daily": daily, "basis": "shared_store_crm_equivalent_scheduled_date_current_status; no_rate"}


def current_waiting(account_id, store_id):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reservations.manage")
        zone = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"]
        today = datetime.now(ZoneInfo(zone)).date()
        counts = queue_counts(conn, store_id)
    return {"status": "ok", "date": today.isoformat(), "timezone": zone,
            **counts,
            "estimated_minutes": None, "basis": "currently_active_queue_across_service_dates; no_reliable_live_eta"}


def current_visits(account_id, store_id, offset=0):
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "visits.read")
        total = conn.execute(
            """SELECT count(*) AS visit_count,coalesce(sum(party_size),0) AS guest_count
               FROM visits WHERE store_id=%s AND status='arrived' AND completed_at IS NULL""",
            (store_id,)).fetchone()
        rows = conn.execute(
            """SELECT id,party_size,entry_channel,arrived_at FROM visits
               WHERE store_id=%s AND status='arrived' AND completed_at IS NULL
               ORDER BY arrived_at DESC,id LIMIT 20 OFFSET %s""", (store_id, offset)).fetchall()
    return {"status": "ok", "visit_count": int(total["visit_count"]),
            "guest_count": int(total["guest_count"]), "offset": offset,
            "more_results": total["visit_count"] > offset + 20,
            "visits": [{"visit_id": str(row["id"]), "party_size": row["party_size"],
                        "entry_channel": row["entry_channel"], "arrived_at": row["arrived_at"].isoformat()}
                       for row in rows],
            "basis": "actual_arrived_visits_not_completed; no_customer_identity"}


def current_visitor_people(account_id, store_id, offset=0):
    """Current stayers with only explicitly linked CRM or source booking labels."""
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    with auth.connection() as conn, conn.transaction():
        for permission in ("visits.read", "crm.customers.read", "reservations.manage"):
            authorize(conn, account_id, store_id, permission)
        total = conn.execute("""SELECT count(*) AS count FROM visits
            WHERE store_id=%s AND status='arrived' AND completed_at IS NULL""", (store_id,)).fetchone()["count"]
        rows = conn.execute("""SELECT v.id,v.party_size,v.arrived_at,
                r.contact_name_snapshot AS reservation_label,
                w.contact_snapshot AS waitlist_label
            FROM visits v LEFT JOIN reservations r ON r.id=v.reservation_id AND r.store_id=v.store_id
            LEFT JOIN waitlist_entries w ON w.id=v.waitlist_entry_id AND w.store_id=v.store_id
            WHERE v.store_id=%s AND v.status='arrived' AND v.completed_at IS NULL
            ORDER BY v.arrived_at DESC,v.id LIMIT 20 OFFSET %s""", (store_id, offset)).fetchall()
        visits = []
        for row in rows:
            people = conn.execute("""SELECT sc.display_name FROM visit_customers vc
                JOIN store_customers sc ON (sc.id,sc.store_id)=(vc.store_customer_id,vc.store_id)
                WHERE vc.store_id=%s AND vc.visit_id=%s ORDER BY sc.id LIMIT 20""",
                (store_id, row["id"])).fetchall()
            labels = [person["display_name"] for person in people if person["display_name"]]
            if not labels:
                source = row["reservation_label"] or row["waitlist_label"]
                labels = [source] if source else ["익명 고객"]
            visits.append({"visit_id": str(row["id"]), "party_size": row["party_size"],
                           "arrived_at": row["arrived_at"].isoformat(), "customer_labels": labels})
    return {"status": "ok" if total else "no_results", "visit_count": int(total), "offset": offset,
            "more_results": total > offset + 20, "visits": visits,
            "basis": "current_arrived_visits; linked_crm_names_or_source_booking_label_not_personal_identity_proof"}


def repeat_visits(account_id, store_id, days=30, start_day=None, end_day=None):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        p = _period(conn, store_id, days, start_day, end_day)
        row = conn.execute(
            """SELECT count(*) AS customer_count,
                      count(*) FILTER (WHERE visit_count >= 2) AS returning_count,
                      coalesce(sum(cancelled),0) AS cancelled
               FROM (SELECT vc.store_customer_id,count(DISTINCT v.id) AS visit_count,
                            count(DISTINCT v.id) FILTER (WHERE v.status='cancelled') AS cancelled
                     FROM visit_customers vc JOIN visits v
                       ON (v.id,v.store_id)=(vc.visit_id,vc.store_id)
                     JOIN store_customers sc ON (sc.id,sc.store_id)=(vc.store_customer_id,vc.store_id)
                     WHERE vc.store_id=%s AND sc.status='active'
                       AND EXISTS (SELECT 1 FROM store_memberships sm WHERE sm.store_id=sc.store_id
                                   AND sm.store_customer_id=sc.id AND sm.status='active')
                       AND v.arrived_at >= %s AND v.arrived_at < %s
                     GROUP BY vc.store_customer_id) x""", (store_id, p["start"], p["end"])).fetchone()
    return {"status": "ok", "period": {k: p[k] for k in ("start_date", "end_date", "timezone")},
            "identified_customers": int(row["customer_count"]), "returning_customers": int(row["returning_count"]),
            "return_rate_pct": round(100 * row["returning_count"] / row["customer_count"], 2) if row["customer_count"] else None,
            "cancelled_count": int(row["cancelled"]),
            "basis": "attributed_records_including_cancelled; anonymous_visits_excluded"}


def operations_comparison(account_id, store_id, days=7, start_day=None, end_day=None):
    if start_day is None and end_day is None:
        with auth.connection() as conn, conn.transaction():
            authorize(conn, account_id, store_id, "reports.read")
            row = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
            if row is None:
                raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
            end_day = datetime.now(ZoneInfo(row["timezone"])).date() - timedelta(days=1)
            start_day = end_day - timedelta(days=days - 1)
    current = operations_report(account_id, store_id, days, start_day, end_day)
    first = date.fromisoformat(current["period"]["start_date"])
    last = date.fromisoformat(current["period"]["end_date"])
    length = (last - first).days + 1
    previous = operations_report(account_id, store_id, days,
                                 first - timedelta(days=length), first - timedelta(days=1))
    fields = ("reservation_total", "waitlist_total", "visit_count", "guest_count")
    return {"status": "ok", "current_period": current["period"], "previous_period": previous["period"],
            "current": {key: current[key] for key in fields},
            "previous": {key: previous[key] for key in fields},
            "basis": "equal_store_local_calendar_periods; booking_records_and_actual_arrivals"}


def booking_status_list(account_id, store_id, kind, status, days=7, start_day=None, end_day=None, offset=0):
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    if kind not in ("reservation", "waitlist"):
        raise HTTPException(422, detail={"code": "INVALID_BOOKING_KIND"})
    allowed = {"reservation": {"confirmed", "called", "grace_expired", "admitted", "cancelled", "no_show"},
               "waitlist": {"waiting", "called", "call_expired", "admitted", "cancelled"}}
    if status is not None and status not in allowed[kind]:
        raise HTTPException(422, detail={"code": "INVALID_BOOKING_STATUS"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reservations.manage")
        p = _period(conn, store_id, days, start_day, end_day)
        if kind == "reservation":
            rows = conn.execute(
                """SELECT id,status,party_size,scheduled_start AS event_at,count(*) OVER() AS total FROM reservations
                   WHERE store_id=%s AND scheduled_start >= %s AND scheduled_start < %s
                     AND (%s::varchar IS NULL OR status=%s)
                   ORDER BY scheduled_start DESC,id LIMIT 21 OFFSET %s""",
                (store_id, p["start"], p["end"], status, status, offset)).fetchall()
        else:
            rows = conn.execute(
                """SELECT id,status,party_size,registered_at AS event_at,count(*) OVER() AS total FROM waitlist_entries
                   WHERE store_id=%s AND service_date >= %s AND service_date <= %s
                     AND (%s::varchar IS NULL OR status=%s)
                   ORDER BY registered_at DESC,id LIMIT 21 OFFSET %s""",
                (store_id, p["start_date"], p["end_date"], status, status, offset)).fetchall()
    return {"status": "ok" if rows else "no_results", "period": {k: p[k] for k in ("start_date", "end_date", "timezone")},
            "kind": kind, "status_filter": status, "total": int(rows[0]["total"]) if rows else 0,
            "offset": offset, "more_results": len(rows) > 20,
            "records": [{"record_id": str(row["id"]), "status": row["status"],
                         "party_size": row["party_size"], "event_at": row["event_at"].isoformat()}
                        for row in rows[:20]],
            "note": "List is bounded; use store_operations_report for full-period counts."}
