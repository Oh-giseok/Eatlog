"""Minimal merchant projections of existing authorized CRM, POS and feedback reads."""

from uuid import UUID
import re

from fastapi import HTTPException

from .... import auth
from ... import complaints, reviews, store_crm, store_visit_writes
from ...store_visit_writes import authorize
from .report_reads import _period


def daily_report(account_id, store_id, days=7):
    report = store_crm.get_daily_report(store_id, {"id": account_id}, days)
    return {"status": "ok", "days": days, "timezone": report["timezone"],
            "period_start": report["period_start"], "period_end": report["period_end"],
            "visit_count": report["visit_count"], "visitor_count": report["visitor_count"],
            "paid_totals_by_currency": report["paid_totals_by_currency"],
            "refund_totals_by_currency": report["refund_totals_by_currency"],
            "net_totals_by_currency": report["net_totals_by_currency"], "daily": report["daily"],
            "basis": "shared_store_crm_paid_on_payment_date_refunds_on_refund_date"}


def order_detail(account_id, store_id, record_id: UUID):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "pos.manage")
        exists = conn.execute("SELECT 1 FROM sales_orders WHERE id=%s AND store_id=%s",
                              (record_id, store_id)).fetchone()
        if not exists:
            return {"status": "not_found"}
        snapshot = store_visit_writes.order_snapshot(conn, record_id, store_id)
    return {"status": "ok", "order": {key: snapshot[key] for key in
            ("order_id", "visit_id", "revision", "status", "currency", "gross_amount", "discount_amount", "net_amount", "items")}}


def customer_name_candidates(account_id, store_id, query: str, offset: int = 0):
    # Never send a name, phone, account identifier or note back to the model.
    # Exact matches rank first; partial matches are candidates, never identity proof.
    normalized = "".join(query.split()).casefold()
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    if len(normalized) < 2 or not re.fullmatch(r"[가-힣A-Za-z0-9]+", normalized):
        raise HTTPException(422, detail={"code": "CUSTOMER_NAME_TOO_SHORT"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        rows = conn.execute(
            """SELECT sc.id,sc.display_name,sc.status,count(DISTINCT v.id) AS visit_count,
                      count(*) OVER() AS total,
                      max(v.arrived_at) AS last_visited_at
               FROM store_customers sc LEFT JOIN visit_customers vc
                 ON (vc.store_customer_id,vc.store_id)=(sc.id,sc.store_id)
               LEFT JOIN visits v ON (v.id,v.store_id)=(vc.visit_id,vc.store_id)
               WHERE sc.store_id=%s AND (sc.current_account_id IS NOT NULL OR EXISTS (
                     SELECT 1 FROM store_memberships sm WHERE sm.store_id=sc.store_id
                       AND sm.store_customer_id=sc.id AND sm.status='active'))
                 AND lower(regexp_replace(sc.display_name,'\\s+','','g')) LIKE %s
               GROUP BY sc.id ORDER BY
                 (lower(regexp_replace(sc.display_name,'\\s+','','g'))=%s) DESC,
                 last_visited_at DESC NULLS LAST,sc.id LIMIT 21 OFFSET %s""",
            (store_id, f"%{normalized}%", normalized, offset)).fetchall()
    return {"status": "ok" if rows else "no_results", "ambiguous": len(rows) > 1,
            "total": int(rows[0]["total"]) if rows else 0,
            "offset": offset, "more_results": len(rows) > 20,
            "candidates": [{"customer_ref": str(row["id"]), "status": row["status"],
                            "visit_count": int(row["visit_count"]),
                            "last_visited_at": row["last_visited_at"].isoformat() if row["last_visited_at"] else None}
                           for row in rows[:20]],
            "note": "Partial matches are candidates only. Select explicitly; no name or contact was returned."}


def booking_name_candidates(account_id, store_id, kind: str, query: str):
    normalized = "".join(query.split()).casefold()
    if len(normalized) < 2 or kind not in ("reservation", "waitlist"):
        raise HTTPException(422, detail={"code": "INVALID_BOOKING_SEARCH"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reservations.manage")
        if kind == "reservation":
            rows = conn.execute(
                """SELECT r.id,r.status,r.party_size,r.scheduled_start AS event_at
                   FROM reservations r LEFT JOIN accounts a ON a.id=r.booked_by_account_id LEFT JOIN store_customers sc
                     ON (sc.id,sc.store_id)=(r.store_customer_id,r.store_id)
                   WHERE r.store_id=%s AND
                     lower(regexp_replace(coalesce(a.display_name,sc.display_name,r.contact_name_snapshot,''),'\\s+','','g'))=%s
                   ORDER BY r.scheduled_start DESC,r.id LIMIT 21""", (store_id, normalized)).fetchall()
        else:
            rows = conn.execute(
                """SELECT w.id,w.status,w.party_size,w.registered_at AS event_at
                   FROM waitlist_entries w LEFT JOIN store_customers sc
                     ON (sc.id,sc.store_id)=(w.store_customer_id,w.store_id)
                   WHERE w.store_id=%s AND
                     lower(regexp_replace(coalesce(sc.display_name,w.contact_snapshot,''),'\\s+','','g'))=%s
                   ORDER BY w.registered_at DESC,w.id LIMIT 21""", (store_id, normalized)).fetchall()
    return {"status": "ok" if rows else "no_results", "kind": kind, "ambiguous": len(rows) > 1,
            "more_results": len(rows) > 20,
            "candidates": [{"record_id": str(row["id"]), "status": row["status"],
                            "party_size": row["party_size"], "event_at": row["event_at"].isoformat()}
                           for row in rows[:20]],
            "note": "Name matched on server; no name, phone or account data returned. Confirm the target in CRM."}


def field_customer_candidates(account_id, store_id, query: str, offset: int = 0):
    """Search booking snapshots, including unregistered walk-ins; never infer identity."""
    if not 0 <= offset <= 10000:
        raise HTTPException(422, detail={"code": "INVALID_OFFSET"})
    normalized = "".join(query.split()).casefold()
    if len(normalized) < 2 or not re.fullmatch(r"[가-힣A-Za-z0-9]+", normalized):
        raise HTTPException(422, detail={"code": "INVALID_BOOKING_SEARCH"})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reservations.manage")
        rows = conn.execute("""SELECT id,kind,status,party_size,event_at,customer_label,
                            count(*) OVER() AS total FROM (
            SELECT r.id,'reservation' AS kind,r.status,r.party_size,r.scheduled_start AS event_at,
                   coalesce(a.display_name,sc.display_name,r.contact_name_snapshot) AS customer_label,
                   ARRAY[r.contact_name_snapshot,sc.display_name] AS aliases
            FROM reservations r LEFT JOIN accounts a ON a.id=r.booked_by_account_id LEFT JOIN store_customers sc
              ON (sc.id,sc.store_id)=(r.store_customer_id,r.store_id)
            WHERE r.store_id=%s
            UNION ALL
            SELECT w.id,'waitlist' AS kind,w.status,w.party_size,w.registered_at AS event_at,
                   coalesce(sc.display_name,w.contact_snapshot) AS customer_label,
                   ARRAY[w.contact_snapshot] AS aliases
            FROM waitlist_entries w LEFT JOIN store_customers sc
              ON (sc.id,sc.store_id)=(w.store_customer_id,w.store_id)
            WHERE w.store_id=%s
        ) candidates WHERE lower(regexp_replace(coalesce(customer_label,''), '[[:space:]]+', '', 'g')) LIKE %s
                 OR EXISTS (SELECT 1 FROM unnest(aliases) AS alias(label)
                            WHERE lower(regexp_replace(alias.label, '[[:space:]]+', '', 'g')) LIKE %s)
        ORDER BY (lower(regexp_replace(coalesce(customer_label,''), '[[:space:]]+', '', 'g'))=%s) DESC,
                 event_at DESC,id LIMIT 21 OFFSET %s""", (store_id, store_id, f"%{normalized}%", f"%{normalized}%", normalized, offset)).fetchall()
    return {"status": "ok" if rows else "no_results", "ambiguous": len(rows) > 1,
            "total": rows[0]["total"] if rows else 0, "offset": offset,
            "more_results": len(rows) > 20,
            "candidates": [{"record_id": str(row["id"]), "kind": row["kind"],
                            "status": row["status"], "party_size": row["party_size"],
                            "event_at": row["event_at"].isoformat()} for row in rows[:20]],
            "basis": "individual_booking_records_not_crm_identity; no cross-record aggregation"}


def crm_display_names(conn, account_id, store_id, ids):
    authorize(conn, account_id, store_id, "crm.customers.read")
    rows = conn.execute(
        "SELECT id, display_name FROM store_customers WHERE store_id=%s AND id=ANY(%s)",
        (store_id, ids),
    ).fetchall()
    return {str(row["id"]): (row["display_name"] or "").strip() for row in rows}


def distinguish_names(conn, account_id, store_id, names):
    """Authorized UI only. Retrieve just four digits for verified homonyms."""
    from collections import Counter
    import psycopg
    from ...store_memberships import phone_key
    labels = {k:"".join(v.split()).casefold() for k,v in names.items() if v}
    counts = Counter(labels.values())
    ids = [UUID(k) for k,v in labels.items() if counts[v] > 1]
    if not ids:
        return names
    authorize(conn,account_id,store_id,"crm.customers.read")
    try:
        key = phone_key()
    except HTTPException:
        return names
    try:
        with conn.transaction():
            rows = conn.execute("""SELECT sc.id,right(pgp_sym_decrypt(sc.phone_cipher::bytea,%s),4) AS suffix
                FROM store_customers sc JOIN store_memberships sm
                ON (sm.store_id,sm.store_customer_id)=(sc.store_id,sc.id)
                WHERE sc.store_id=%s AND sc.id=ANY(%s) AND sc.phone_verified_at IS NOT NULL
                  AND sc.phone_cipher IS NOT NULL AND sc.status='active' AND sm.status='active'""",
                (key,store_id,ids)).fetchall()
    except psycopg.Error:
        return names
    result = dict(names)
    for row in rows:
        ref = str(row["id"])
        if re.fullmatch("[0-9]{4}",row["suffix"] or ""):
            result[ref] = f"{names[ref]} · 끝 {row['suffix']}"
    return result


def customer_card_labels(account_id, store_id, kind: str, record_ids: list[str]):
    """Resolve names only after tool execution, for the authorized UI projection."""
    if not record_ids:
        return {}
    ids = [UUID(value) for value in record_ids[:20]]
    with auth.connection() as conn, conn.transaction():
        if kind == "crm":
            labels = crm_display_names(conn, account_id, store_id, ids)
            labels = distinguish_names(conn,account_id,store_id,labels)
            return {key: value or "익명 고객" for key, value in labels.items()}
        else:
            authorize(conn, account_id, store_id, "reservations.manage")
            rows = conn.execute("""SELECT r.id,coalesce(a.display_name,sc.display_name,r.contact_name_snapshot) AS label
                FROM reservations r LEFT JOIN accounts a ON a.id=r.booked_by_account_id LEFT JOIN store_customers sc
                ON (sc.id,sc.store_id)=(r.store_customer_id,r.store_id)
                WHERE r.store_id=%s AND r.id=ANY(%s)""", (store_id, ids)).fetchall()
            rows += conn.execute("""SELECT w.id,coalesce(sc.display_name,w.contact_snapshot) AS label
                FROM waitlist_entries w LEFT JOIN store_customers sc
                ON (sc.id,sc.store_id)=(w.store_customer_id,w.store_id)
                WHERE w.store_id=%s AND w.id=ANY(%s)""", (store_id, ids)).fetchall()
    return {str(row["id"]): row["label"] or "익명 고객" for row in rows}


def store_reviews(account_id, store_id):
    rows = reviews.store_reviews(store_id, {"id": account_id})
    return {"status": "ok" if rows else "no_results", "source_limit": 100,
            "source_may_be_truncated": len(rows) == 100,
            "reviews": [{"review_id": str(row["id"]), "rating": row["rating"],
                         "status": row["status"], "created_at": row["created_at"].isoformat(),
                         "reply_published": bool(row.get("store_reply"))}
                        for row in rows[:20]],
            "more_results": len(rows) > 20}


def review_report(account_id, store_id, days=7, start_day=None, end_day=None):
    # The shared review service supplies public reply state. Full totals use DB,
    # since its authorized list intentionally stops after 100 records.
    rows = reviews.store_reviews(store_id, {"id": account_id})
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reviews.read")
        p = _period(conn, store_id, days, start_day, end_day)
        total = conn.execute("""SELECT count(*) AS count,avg(rating) AS rating,
                                    count(*) FILTER (WHERE rr.id IS NOT NULL) AS replied
                                FROM reviews r LEFT JOIN review_replies rr
                                  ON rr.review_id=r.id AND rr.store_id=r.store_id AND rr.status='published'
                                WHERE r.store_id=%s AND r.status='published'
                                  AND r.created_at >= %s AND r.created_at < %s""",
                             (store_id, p["start"], p["end"])).fetchone()
    selected = [row for row in rows if row["status"] == "published"
                and p["start"] <= row["created_at"] < p["end"]][:20]
    return {"status": "ok" if total["count"] else "no_results",
            "period": {key: p[key] for key in ("start_date", "end_date", "timezone")},
            "review_count": int(total["count"]), "replied_count": int(total["replied"]),
            "unanswered_count": int(total["count"] - total["replied"]),
            "average_rating": round(total["rating"], 2) if total["rating"] is not None else None,
            "reviews": [{"review_ref": str(row["id"]), "rating": row["rating"],
                         "created_at": row["created_at"].isoformat(),
                         "reply_published": bool(row.get("store_reply")),
                         "store_reply": {"body": row["store_reply"]["body"],
                                         "created_at": row["store_reply"]["created_at"].isoformat()}
                         if row.get("store_reply") else None} for row in selected],
            "source_may_be_truncated": len(rows) == 100,
            "basis": "published_reviews_and_published_store_replies; full_db_counts"}


def store_complaints(account_id, store_id):
    rows = complaints.list_store_complaints(store_id, {"id": account_id})
    return {"status": "ok" if rows else "no_results", "source_limit": 100,
            "source_may_be_truncated": len(rows) == 100,
            "complaints": [{"complaint_id": str(row["id"]),
                            "status": row["status"], "created_at": row["created_at"].isoformat()}
                           for row in rows[:20]], "more_results": len(rows) > 20}


def store_complaint(account_id, store_id, record_id: UUID):
    try:
        row = complaints.get_store_complaint(store_id, record_id, {"id": account_id})
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"status": "not_found"}
        raise
    return {"status": "ok", "complaint": {"complaint_id": str(row["id"]),
            "status": row["status"],
            "created_at": row["created_at"].isoformat(), "resolved_at": row["resolved_at"].isoformat() if row["resolved_at"] else None}}
