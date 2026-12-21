"""Bounded merchant visit and customer projections of shared authorized CRM GETs."""

from uuid import UUID

from fastapi import HTTPException

from ... import store_crm as shared
from .... import auth
from ...store_visit_writes import authorize

MAX_RESULTS = 20
SOURCE_LIMIT = 100


def _visit(row):
    return {"visit_id": str(row["id"]), "entry_channel": row["entry_channel"],
            "party_size": row["party_size"], "status": row["status"],
            "arrived_at": row["arrived_at"].isoformat(),
            "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None}


def store_visits(account_id: UUID, store_id: UUID):
    rows = shared.list_visits(store_id, {"id": account_id}, limit=SOURCE_LIMIT)
    return {"status": "ok" if rows else "no_results", "source": "store_crm_visits",
            "source_limit": SOURCE_LIMIT, "source_may_be_truncated": len(rows) == SOURCE_LIMIT,
            "visits": [_visit(row) for row in rows[:MAX_RESULTS]],
            "shown": min(len(rows), MAX_RESULTS), "more_results": len(rows) > MAX_RESULTS}


def store_visit(account_id: UUID, store_id: UUID, record_id: UUID):
    try:
        result = shared.get_visit(store_id, record_id, {"id": account_id})
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        return {"status": "not_found", "source": "store_crm_visits"}
    # This shared detail also contains identity and group-order/payment fields.
    # Neither those fields nor team payments are a customer's personal spend.
    return {"status": "ok", "source": "store_crm_visits", "visit": _visit(result["visit"]),
            "confirmed_customer_count": len(result["customers"])}


def _customer(row):
    return {"customer_ref": str(row["id"]), "status": row["status"],
            "visit_count": row["visit_count"],
            "last_visited_at": row["last_visited_at"].isoformat() if row["last_visited_at"] else None}


def store_customers(account_id: UUID, store_id: UUID):
    rows = shared.list_customers(store_id, {"id": account_id}, limit=SOURCE_LIMIT, identified_only=True)
    return {"status": "ok" if rows else "no_results", "source": "store_crm_customers",
            "source_limit": SOURCE_LIMIT, "source_may_be_truncated": len(rows) == SOURCE_LIMIT,
            "customers": [_customer(row) for row in rows[:MAX_RESULTS]],
            "shown": min(len(rows), MAX_RESULTS), "more_results": len(rows) > MAX_RESULTS}


def store_customer(account_id: UUID, store_id: UUID, record_id: UUID):
    try:
        with auth.connection() as conn, conn.transaction():
            authorize(conn,account_id,store_id,"crm.customers.read")
            shared.require_identified_customer(conn,store_id,record_id)
            result = shared.get_customer(store_id, record_id, {"id": account_id})
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        return {"status": "not_found", "source": "store_crm_customers"}
    visits = result["visits"]
    return {"status": "ok", "source": "store_crm_customers",
            "customer": {"customer_ref": str(result["customer"]["id"]),
                         "status": result["customer"]["status"],
                         "visit_count": len(visits),
                         "visits": [{"visit_id": str(row["id"]), "entry_channel": row["entry_channel"],
                                     "status": row["status"], "arrived_at": row["arrived_at"].isoformat(),
                                     "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None}
                                    for row in visits[:MAX_RESULTS]],
                         "more_visits": len(visits) > MAX_RESULTS}}


def store_customer_attributed_payments(account_id: UUID, store_id: UUID, record_id: UUID):
    # Hold the shared membership lock until the shared CRM lookup returns.
    # A concurrent revoke cannot complete between this check and the lookup.
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        authorize(conn, account_id, store_id, "pos.manage")
        try:
            shared.require_identified_customer(conn,store_id,record_id)
            result = shared.get_customer(store_id, record_id, {"id": account_id})
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return {"status": "not_found", "source": "store_crm_attributed_payments"}
        amounts = result["personal_payment_totals_by_currency"]
        return {"status": "ok", "source": "store_crm_attributed_payments",
                "customer_ref": str(result["customer"]["id"]),
                "attribution_status": "recorded" if amounts else "no_records",
                "personal_payment_totals_by_currency": [
                    {"currency": row["currency"], "amount": str(row["amount"])}
                    for row in amounts],
                "note": "Only explicitly attributed paid virtual POS payments; no attribution does not prove zero spend."}

def note_candidates(account_id: UUID, store_id: UUID, record_id: UUID):
    rows = shared.list_notes(store_id, record_id, {"id":account_id})
    return {"status":"ok","notes":[{"note_id":str(row["id"]), "created_at":row["created_at"].isoformat(),
                                    "updated_at":row["updated_at"].isoformat() if row["updated_at"] else None}
                                   for row in rows[:MAX_RESULTS]], "more_results":len(rows)>MAX_RESULTS}
