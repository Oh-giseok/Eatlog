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
from .merchant import reservation_reads as merchant_reservations, waitlist_reads as merchant_waitlist
from .merchant import crm_reads as merchant_crm
from .merchant import comparison_reads as merchant_comparison

store_reads = customer_store_reads
customer_reservations = customer_reservation_reads
customer_waitlist = customer_waitlist_reads
customer_visits = customer_visit_reads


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


class RecordArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: UUID


class AvailabilityArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    scheduled_start: AwareDatetime
    party_size: int = Field(ge=1, le=50)


class StoreSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=80, pattern=r"\S")


class StoreDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID


class OwnStoreOperations(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecordId(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: UUID


class ReservationAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    scheduled_start: AwareDatetime
    party_size: int = Field(ge=1, le=50)


class ComparisonArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_days: Literal[7, 15, 30] = 7


def my_complaints(account_id):
    with auth.connection() as conn:
        rows = conn.execute(
            "SELECT id,store_id,status,created_at,resolved_at FROM complaints "
            "WHERE submitted_by_account_id=%s ORDER BY created_at DESC,id LIMIT 10",
            (account_id,),
        ).fetchall()
    return {"status": "ok", "complaints": [dict(row) for row in rows]}


def store_sales_summary(account_id, store_id, period):
    end = datetime.now(timezone.utc)
    start = (end.replace(hour=0, minute=0, second=0, microsecond=0)
             if period == "today" else end - timedelta(days=7 if period == "last_7" else 30))
    return {"status": "ok", "summary": get_store_summary(store_id, {"id": account_id}, start, end)}


def store_customer_overview(account_id, store_id):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "crm.customers.read")
        row = conn.execute("SELECT count(*) AS customer_count FROM store_customers WHERE store_id=%s", (store_id,)).fetchone()
        return {"status": "ok", "customer_count": row["customer_count"]}


def store_complaint_summary(account_id, store_id):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "complaints.read")
        rows = conn.execute("SELECT status,count(*) AS count FROM complaints WHERE store_id=%s "
                            "GROUP BY status ORDER BY status", (store_id,)).fetchall()
        return {"status": "ok", "complaint_counts": [dict(row) for row in rows]}


SPECS = {
    "search_stores": {"schema": SearchArguments, "description": "Search published stores by store or menu name; limited public projection.", "permissions": ("authenticated_customer_chat",), "handler": store_reads.search_public_stores},
    "store_detail": {"schema": StoreDetail, "description": "Read bounded public store detail, active menu and hours.", "permissions": ("authenticated_customer_chat",), "handler": store_reads.get_public_store_detail},
    "my_complaints": {"schema": OwnStoreOperations, "description": "Read only status and timestamps of the signed-in customer's own complaints; no private complaint text.", "permissions": ("authenticated_customer_chat",), "handler": my_complaints},
    "search_public_stores": {
        "schema": StoreSearch,
        "description": "Search real public EatLog stores by store name, address region, or active menu name. For combined location and food requests, pass space-separated terms such as '수원 파스타 맛집'; all meaningful terms must match. At most five stores are shown; no match means no matching public store.",
        "permissions": ("authenticated_customer_chat",),
        "handler": store_reads.search_public_stores,
    },
    "get_public_store_detail": {
        "schema": StoreDetail,
        "description": "Read a real active published store's public name, address, introduction, active menu names, descriptions, prices, weekly hours and upcoming date exceptions. Menu is limited to ten; exceptions to fourteen in the next thirty days. Missing or unpublished stores return not_found. Do not infer current open status.",
        "permissions": ("authenticated_customer_chat",),
        "handler": store_reads.get_public_store_detail,
    },
    "my_reservations": {"schema": OwnStoreOperations, "description": "Read up to twenty of the authenticated customer's own reservations with actual times, party size and status; results may be truncated.", "permissions": ("authenticated_customer_chat",), "handler": customer_reservations.my_reservations},
    "my_reservation": {"schema": RecordId, "description": "Read one reservation only if owned by the authenticated customer; record_id is a reservation UUID. An unknown or another customer's ID yields not_found.", "permissions": ("authenticated_customer_chat",), "handler": customer_reservations.my_reservation},
    "my_waitlist": {"schema": OwnStoreOperations, "description": "Read up to twenty of the authenticated customer's own waitlist entries, with live queue position and call state; results may be truncated.", "permissions": ("authenticated_customer_chat",), "handler": customer_waitlist.my_waitlist},
    "my_waitlist_entry": {"schema": RecordId, "description": "Read one waitlist entry only if owned by the authenticated customer; record_id is an entry UUID. Another customer's ID yields not_found.", "permissions": ("authenticated_customer_chat",), "handler": customer_waitlist.my_waitlist_entry},
    "reservation_floor_plan": {"schema": ReservationAvailability, "description": "Check current public table availability for a store and timezone-aware reservation start and party size. Snapshot only; not a confirmed reservation. Returns at most thirty tables and may be truncated.", "permissions": ("authenticated_customer_chat",), "handler": customer_reservations.reservation_floor_plan},
    "my_visits": {"schema": OwnStoreOperations, "description": "Read up to twenty confirmed visits linked to the authenticated customer's confirmation-time account. Personal payments include only explicitly attributed paid payments, grouped by currency. An empty attribution is unknown spend, not zero. This shared history has no visit status field.", "permissions": ("authenticated_customer_chat",), "handler": customer_visits.my_visits},
    "my_visit": {"schema": RecordId, "description": "Read one visit only from the authenticated customer's confirmed visit history. Another person's or unknown visit ID returns not_found. Personal payment totals are explicitly attributed only.", "permissions": ("authenticated_customer_chat",), "handler": customer_visits.my_visit},
}

MERCHANT_SPECS = {
    "store_today_operations": {"schema": OwnStoreOperations, "description": "Get accurate full-store counts for today's Korean calendar date: scheduled reservations, confirmed not-yet-admitted reservations, currently waiting and called teams, actual visit records and guests. Requires reservations.manage and visits.read. Does not include canceled/no-show reservations as admitted visits.", "permissions": ("reservations.manage", "visits.read"), "handler": merchant_comparison.store_today_operations},
    "store_visit_comparison": {"schema": ComparisonArguments, "description": "Compare actual arrived visit counts and guest counts for the last 7, 15 or 30 complete Korea calendar days against the immediately preceding equal period. Requires reports.read. Zero counts are real; percentage is unavailable if the previous guest count is zero. No sales inference.", "permissions": ("reports.read",), "handler": merchant_comparison.store_visit_comparison},
    "store_sales_summary": {"schema": PeriodArguments, "description": "Read shared store visit and paid totals by currency for the selected period; team payments are not personal spend. Requires reports.read.", "permissions": ("reports.read",), "handler": store_sales_summary},
    "store_customer_overview": {"schema": OwnStoreOperations, "description": "Count CRM customers in the authorized selected store.", "permissions": ("crm.customers.read",), "handler": store_customer_overview},
    "store_complaint_summary": {"schema": OwnStoreOperations, "description": "Read only complaint status counts in the authorized selected store.", "permissions": ("complaints.read",), "handler": store_complaint_summary},
    "get_own_store_operations": {
        "schema": OwnStoreOperations,
        "description": "Read the authenticated staff member's selected store settings and scheduled hours. Requires active membership and stores.settings.read permission. Never accept a model-supplied store ID. Does not verify current open status.",
        "permissions": ("stores.settings.read",),
        "handler": merchant_store_reads.get_own_store_operations,
    },
    "store_reservations": {"schema": OwnStoreOperations, "description": "Read up to twenty reservations in the selected authenticated store. Requires reservations.manage; source contains at most 200 bookings from seven days ago onward and is not a full historical total.", "permissions": ("reservations.manage",), "handler": merchant_reservations.store_reservations},
    "store_waitlist": {"schema": OwnStoreOperations, "description": "Read up to twenty waitlist entries in the selected authenticated store. Requires reservations.manage; source contains at most 200 entries from server yesterday onward and is not a full historical total.", "permissions": ("reservations.manage",), "handler": merchant_waitlist.store_waitlist},
    "store_reservation": {"schema": RecordId, "description": "Read one actual reservation in the authenticated selected store by record_id. Requires reservations.manage. Unknown or another store's ID returns not_found. No customer identity is returned.", "permissions": ("reservations.manage",), "handler": merchant_reservations.store_reservation},
    "store_waitlist_entry": {"schema": RecordId, "description": "Read one actual waitlist entry and its call/admission timestamps in the authenticated selected store by record_id. Requires reservations.manage. Unknown or another store's ID returns not_found. No customer identity is returned.", "permissions": ("reservations.manage",), "handler": merchant_waitlist.store_waitlist_entry},
    "store_visits": {"schema": OwnStoreOperations, "description": "Read at most twenty of the selected store's actual visits from a source limited to 100; requires visits.read. This is not a full-period count.", "permissions": ("visits.read",), "handler": merchant_crm.store_visits},
    "store_visit": {"schema": RecordId, "description": "Read one selected-store visit and confirmed customer count without identities or team payments. Requires visits.read and crm.customers.read, as in shared CRM detail.", "permissions": ("visits.read", "crm.customers.read"), "handler": merchant_crm.store_visit},
    "store_customers": {"schema": OwnStoreOperations, "description": "Read at most twenty anonymous references and visit counts from up to 100 selected-store CRM customers. Requires crm.customers.read. No names or account IDs.", "permissions": ("crm.customers.read",), "handler": merchant_crm.store_customers},
    "store_customer": {"schema": RecordId, "description": "Read one store-scoped customer reference and bounded confirmed visit history, without names, account IDs, notes or personal payment amounts. Requires crm.customers.read.", "permissions": ("crm.customers.read",), "handler": merchant_crm.store_customer},
    "store_customer_attributed_payments": {"schema": RecordId, "description": "Read only a selected store customer's explicitly attributed paid virtual POS payment totals by currency. Requires crm.customers.read AND pos.manage at execution. No attribution is unknown spend, not zero; no contact, account or raw payment fields.", "permissions": ("crm.customers.read", "pos.manage"), "handler": merchant_crm.store_customer_attributed_payments},
}


CUSTOMER_DETAIL_SPECS = {name: SPECS[name] for name in (
    "search_public_stores", "get_public_store_detail", "my_reservation",
    "my_waitlist_entry", "reservation_floor_plan", "my_visit",
)}
MERCHANT_DETAIL_SPECS = {name: MERCHANT_SPECS[name] for name in (
    "get_own_store_operations", "store_reservations", "store_waitlist",
    "store_reservation", "store_waitlist_entry", "store_visits", "store_visit",
    "store_customers", "store_customer", "store_customer_attributed_payments",
)}


def execute(name, arguments, account_id, mode="customer", store_id=None):
    if mode == "merchant":
        if account_id is None or store_id is None or name not in MERCHANT_SPECS:
            raise ValueError("Unknown or disallowed tool")
        args = MERCHANT_SPECS[name]["schema"].model_validate(arguments)
        if name == "store_sales_summary":
            return store_sales_summary(account_id, store_id, args.period)
        if name == "store_visit_comparison":
            return merchant_comparison.store_visit_comparison(account_id, store_id, args.period_days)
        if name in ("store_reservation", "store_waitlist_entry", "store_visit", "store_customer", "store_customer_attributed_payments"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.record_id)
        return MERCHANT_SPECS[name]["handler"](account_id, store_id)
    if mode != "customer" or store_id is not None or name not in SPECS or account_id is None:
        raise ValueError("Unknown or disallowed tool")
    args = SPECS[name]["schema"].model_validate(arguments)
    if name == "search_stores":
        return store_reads.search_public_stores(args.keyword.strip())
    if name == "store_detail":
        return store_reads.get_public_store_detail(args.store_id)
    if name == "search_public_stores":
        return SPECS[name]["handler"](args.query.strip())
    if name == "get_public_store_detail":
        return SPECS[name]["handler"](args.store_id)
    if name in ("my_reservations", "my_waitlist", "my_visits", "my_complaints"):
        return SPECS[name]["handler"](account_id)
    if name in ("my_reservation", "my_waitlist_entry", "my_visit"):
        return SPECS[name]["handler"](account_id, args.record_id)
    if name == "reservation_floor_plan":
        return SPECS[name]["handler"](args.store_id, args.scheduled_start, args.party_size)
    raise ValueError("Unknown or disallowed tool")
