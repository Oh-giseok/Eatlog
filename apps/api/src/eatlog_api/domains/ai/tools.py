"""Read-only AI tools backed by scoped customer and CRM services."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from eatlog_api import auth
from eatlog_api.domains.booking.reservation_reads import list_customer_reservations
from eatlog_api.domains.booking.waitlist_reads import list_own_waitlist
from eatlog_api.domains.customer_crm.visit_reads import load_visit_history
from eatlog_api.domains.discovery.store_reads import load_store_detail, search_stores
from eatlog_api.domains.store_crm import get_store_summary
from eatlog_api.domains.store_visit_writes import authorize


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keyword: str = Field(min_length=1, max_length=80, pattern=r"\S")


class StoreArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID


class PeriodArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: Literal["today", "last_7", "last_30"] = "last_7"


SPECS = {
    "search_stores": (SearchArguments, "Search published stores by store or menu name."),
    "store_detail": (StoreArguments, "Read published store details and active menu."),
    "my_reservations": (NoArguments, "Read the signed-in customer's own reservations."),
    "my_waitlist": (NoArguments, "Read the signed-in customer's own waitlist entries."),
    "my_visits": (NoArguments, "Read the signed-in customer's confirmed visits."),
    "my_complaints": (NoArguments, "Read status of the signed-in customer's complaints."),
}
MERCHANT_SPECS = {
    "store_sales_summary": (PeriodArguments, "Read sales and visit totals for the authorized store."),
    "store_customer_overview": (NoArguments, "Read customer counts for the authorized store."),
    "store_complaint_summary": (NoArguments, "Read complaint status counts for the authorized store."),
}


def execute(name, arguments, account_id, mode="customer", store_id=None):
    """Account and merchant store scope always come from the authenticated server request."""
    if mode == "customer" and store_id is None:
        if name == "search_stores":
            rows = search_stores(arguments.keyword.strip())[:10]
            return {"status": "ok", "stores": [row.model_dump(mode="json") for row in rows]}
        if name == "store_detail":
            detail = load_store_detail(arguments.store_id)
            if detail is None:
                raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
            return {"status": "ok", "store": detail.model_dump(mode="json")}
        if name == "my_reservations":
            rows = list_customer_reservations(account_id)[:10]
            return {"status": "ok", "reservations": [row.model_dump(mode="json") for row in rows]}
        if name == "my_waitlist":
            rows = list_own_waitlist(account_id)[:10]
            return {"status": "ok", "waitlist": [row.model_dump(mode="json") for row in rows]}
        if name == "my_visits":
            rows = load_visit_history(account_id)[:10]
            return {"status": "ok", "visits": [row.model_dump(mode="json") for row in rows]}
        if name == "my_complaints":
            with auth.connection() as conn:
                rows = conn.execute(
                    "SELECT id,store_id,status,created_at,resolved_at FROM complaints "
                    "WHERE submitted_by_account_id=%s ORDER BY created_at DESC,id LIMIT 10",
                    (account_id,),
                ).fetchall()
            return {"status": "ok", "complaints": [dict(row) for row in rows]}
    if mode == "merchant" and store_id is not None:
        if name == "store_sales_summary":
            end = datetime.now(timezone.utc)
            start = (end.replace(hour=0, minute=0, second=0, microsecond=0)
                     if arguments.period == "today" else end - timedelta(days=7 if arguments.period == "last_7" else 30))
            return {"status": "ok", "summary": get_store_summary(
                store_id, {"id": account_id}, start, end,
            )}
        if name in ("store_customer_overview", "store_complaint_summary"):
            permission = "crm.customers.read" if name == "store_customer_overview" else "complaints.read"
            with auth.connection() as conn, conn.transaction():
                authorize(conn, account_id, store_id, permission)
                if name == "store_customer_overview":
                    row = conn.execute(
                        "SELECT count(*) AS customer_count FROM store_customers WHERE store_id=%s",
                        (store_id,),
                    ).fetchone()
                    return {"status": "ok", "customer_count": row["customer_count"]}
                rows = conn.execute(
                    "SELECT status,count(*) AS count FROM complaints WHERE store_id=%s "
                    "GROUP BY status ORDER BY status", (store_id,),
                ).fetchall()
                return {"status": "ok", "complaint_counts": [dict(row) for row in rows]}
    raise ValueError("Unknown or disallowed tool")
