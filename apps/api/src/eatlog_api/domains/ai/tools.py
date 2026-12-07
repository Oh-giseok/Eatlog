"""Read-only AI tools backed by scoped customer and CRM services."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from eatlog_api import auth
from eatlog_api.domains.booking.reservation_reads import list_customer_reservations
from eatlog_api.domains.booking.waitlist_reads import list_own_waitlist
from eatlog_api.domains.customer_crm.visit_reads import load_visit_history
from eatlog_api.domains.discovery.store_reads import load_store_detail, search_stores
from eatlog_api.domains.store_crm import get_store_summary
from eatlog_api.domains.store_visit_writes import authorize
from .customer import store_reads as customer_store_reads
from .customer import reservation_reads as customer_reservation_reads
from .customer import waitlist_reads as customer_waitlist_reads
from .customer import visit_reads as customer_visit_reads
from .merchant import store_reads as merchant_store_reads
from .merchant import reservation_reads as merchant_reservation_reads
from .merchant import waitlist_reads as merchant_waitlist_reads
from .merchant import crm_reads as merchant_crm_reads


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


class PublicSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=80, pattern=r"\S")


class RecordArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: UUID


class AvailabilityArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    scheduled_start: AwareDatetime
    party_size: int = Field(ge=1, le=50)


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

# Jisoo's bounded projections extend the earlier aggregate tools. The shared
# services still own visibility and per-call authorization.
CUSTOMER_DETAIL_SPECS = {
    "search_public_stores": (PublicSearchArguments, "Search published stores by store or menu name; at most five results.", customer_store_reads.search_public_stores),
    "get_public_store_detail": (StoreArguments, "Read published store details with bounded menu and hours.", customer_store_reads.get_public_store_detail),
    "my_reservation": (RecordArguments, "Read one reservation owned by the authenticated customer.", customer_reservation_reads.my_reservation),
    "my_waitlist_entry": (RecordArguments, "Read one waitlist entry owned by the authenticated customer.", customer_waitlist_reads.my_waitlist_entry),
    "reservation_floor_plan": (AvailabilityArguments, "Check public reservation availability; this does not book a table.", customer_reservation_reads.reservation_floor_plan),
    "my_visit": (RecordArguments, "Read one confirmed visit of the authenticated customer.", customer_visit_reads.my_visit),
}
MERCHANT_DETAIL_SPECS = {
    "get_own_store_operations": (NoArguments, "Read authorized selected-store settings and hours.", merchant_store_reads.get_own_store_operations, ("stores.settings.read",)),
    "store_reservations": (NoArguments, "Read bounded selected-store reservations without customer identity.", merchant_reservation_reads.store_reservations, ("reservations.manage",)),
    "store_waitlist": (NoArguments, "Read bounded selected-store waitlist without customer identity.", merchant_waitlist_reads.store_waitlist, ("reservations.manage",)),
    "store_reservation": (RecordArguments, "Read one reservation in the selected store.", merchant_reservation_reads.store_reservation, ("reservations.manage",)),
    "store_waitlist_entry": (RecordArguments, "Read one waitlist entry in the selected store.", merchant_waitlist_reads.store_waitlist_entry, ("reservations.manage",)),
    "store_visits": (NoArguments, "Read bounded selected-store visits; not a full-period count.", merchant_crm_reads.store_visits, ("visits.read",)),
    "store_visit": (RecordArguments, "Read one visit without customer identities or team payments.", merchant_crm_reads.store_visit, ("visits.read", "crm.customers.read")),
    "store_customers": (NoArguments, "Read bounded anonymous customer references and visit counts.", merchant_crm_reads.store_customers, ("crm.customers.read",)),
    "store_customer": (RecordArguments, "Read one store-scoped customer reference and bounded visit history.", merchant_crm_reads.store_customer, ("crm.customers.read",)),
    "store_customer_attributed_payments": (RecordArguments, "Read only explicitly attributed personal payments for a store customer.", merchant_crm_reads.store_customer_attributed_payments, ("crm.customers.read", "pos.manage")),
}


def execute(name, arguments, account_id, mode="customer", store_id=None):
    """Account and merchant store scope always come from the authenticated server request."""
    if mode == "customer" and store_id is None and account_id is not None and name in CUSTOMER_DETAIL_SPECS:
        schema, _, handler = CUSTOMER_DETAIL_SPECS[name]
        args = schema.model_validate(arguments)
        if name == "search_public_stores":
            return handler(args.query.strip())
        if name in ("get_public_store_detail",):
            return handler(args.store_id)
        if name == "reservation_floor_plan":
            return handler(args.store_id, args.scheduled_start, args.party_size)
        return handler(account_id, args.record_id)
    if mode == "merchant" and store_id is not None and account_id is not None and name in MERCHANT_DETAIL_SPECS:
        schema, _, handler, _ = MERCHANT_DETAIL_SPECS[name]
        args = schema.model_validate(arguments)
        if isinstance(args, RecordArguments):
            return handler(account_id, store_id, args.record_id)
        return handler(account_id, store_id)
    if account_id is None:
        raise ValueError("Unknown or disallowed tool")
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
            return customer_reservation_reads.my_reservations(account_id)
        if name == "my_waitlist":
            return customer_waitlist_reads.my_waitlist(account_id)
        if name == "my_visits":
            return customer_visit_reads.my_visits(account_id)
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
