"""Read-only AI tools backed by scoped customer and CRM services."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from eatlog_api import auth
from eatlog_api.domains.booking.reservation_reads import list_customer_reservations
from eatlog_api.domains.booking.waitlist_reads import list_own_waitlist
from eatlog_api.domains.customer_crm.visit_reads import load_visit_history
from eatlog_api.domains.discovery.store_reads import load_store_detail, search_stores
from eatlog_api.domains.discovery.store_discovery import StoreDiscoveryQuery
from eatlog_api.domains.store_crm import get_store_summary
from eatlog_api.domains.store_visit_writes import authorize
from . import benefit_reads
from .economic_analysis import PromotionInputs
from .customer import store_reads as customer_store_reads
from .customer import reservation_reads as customer_reservation_reads
from .customer import waitlist_reads as customer_waitlist_reads
from .customer import visit_reads as customer_visit_reads
from .customer import extra_reads as customer_extra_reads
from .merchant import store_reads as merchant_store_reads
from .merchant import reservation_reads as merchant_reservations, waitlist_reads as merchant_waitlist
from .merchant import crm_reads as merchant_crm
from .merchant import comparison_reads as merchant_comparison
from .merchant import catalog_reads as merchant_catalog, seat_reads as merchant_seats
from .merchant import report_reads as merchant_reports, extra_reads as merchant_extra
from .merchant import customer_analysis as merchant_customer_analysis
from .merchant import membership_reads as merchant_membership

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


class MenuPriceSearch(BaseModel):
    store_id: UUID | None = None
    region: str | None = Field(default=None, min_length=1, max_length=80)
    category: str | None = Field(default=None, min_length=1, max_length=80, description="Public food category within the requested region")
    model_config = ConfigDict(extra='forbid')
    max_price: int = Field(gt=0, le=10_000_000)
    inclusive: bool = True
    query: str | None = Field(default=None, min_length=1, max_length=80)


class OwnDayFilter(BaseModel):
    model_config = ConfigDict(extra='forbid')
    day: date | None = None


class OwnStatusFilters(OwnDayFilter):
    status: str | None = Field(default=None, min_length=1, max_length=32)


class OwnWaitlistFilters(OwnStatusFilters):
    current_only: bool = False
    store_id: UUID | None = None


class NotificationFilters(OwnDayFilter):
    reservation_calls_only: bool = False
    unread_only: bool = False


class StoreDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID


class WaitlistEligibility(StoreDetail):
    party_size: int | None = Field(default=None, ge=1, le=100)
    after_call: bool = Field(default=False, description="Only for a question about arriving after a call or guidance for a called customer.")


class OwnReservationFilters(BaseModel):
    model_config = ConfigDict(extra='forbid')
    day: date | None = None
    date_basis: Literal['scheduled', 'created'] = 'scheduled'
    status: str | None = Field(default=None, max_length=50)


class OwnStoreOperations(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StaffSummary(OwnStoreOperations):
    show_roster: bool = False


class RecordId(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: UUID


class VisitPeriod(BaseModel):
    period_days: int | None = Field(default=None, ge=1, le=91)
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_window(self):
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Both dates required")
        if self.start_date and not 0 <= (self.end_date-self.start_date).days <= 90:
            raise ValueError("Expected 1 to 91 store-local days")
        return self


class CustomerVisitArguments(RecordId, VisitPeriod):
    model_config = ConfigDict(extra="forbid")


class RepeatVisitArguments(VisitPeriod):
    model_config = ConfigDict(extra="forbid")
    period_days: int = Field(default=30, ge=1, le=91)


class ReservationAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    scheduled_start: AwareDatetime
    party_size: int = Field(ge=1, le=50)


class ReservationDateAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    service_date: date
    party_size: int = Field(ge=1, le=50)


class ComparisonArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_days: Literal[7, 15, 30] = 7


class DailyArguments(ComparisonArguments):
    promotion_inputs: PromotionInputs | None = Field(default=None, description="Only with promotion_scope. Copy exact quantities including 원, 명, % from the scoped user request.")
    promotion_scope: Literal["current", "followup"] | None = Field(default=None,
        description="Only for requested weekday promotion scenarios. Use current for this question, "
                    "followup to include the previous user proposal. Omit for ordinary reports.")


class MenuQueryArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, min_length=1, max_length=80)
    offset: int = Field(default=0, ge=0, le=10000)


class PageArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    offset: int = Field(default=0, ge=0, le=10000)


class ActiveQueueArguments(PageArguments):
    status: Literal["all", "waiting", "called"] = "all"


class ReportArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_days: Literal[7, 15, 30] = 7
    start_date: date | None = None
    end_date: date | None = None


class UnsettledOrderScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_date: date | None = None
    end_date: date | None = None


class PagedReportArguments(ReportArguments):
    offset: int = Field(default=0, ge=0, le=10000)


class CustomerNameArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=80)
    offset: int = Field(default=0, ge=0, le=10000)


class FieldCustomerNameArguments(CustomerNameArguments):
    offset: int = Field(default=0, ge=0, le=10000)


class BookingNameArguments(CustomerNameArguments):
    kind: Literal["reservation", "waitlist"]


class ReservationPeopleArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["all", "not_admitted", "cancelled", "no_show"] = "all"
    offset: int = Field(default=0, ge=0, le=10000)


class BookingListArguments(ReportArguments):
    kind: Literal["reservation", "waitlist"]
    status: str | None = Field(default=None, min_length=1, max_length=40, pattern=r"^[a-z_]+$")
    offset: int = Field(default=0, ge=0, le=10000)


class HoursArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exception_days: int = Field(default=30, ge=1, le=90)
    exception_offset: int = Field(default=0, ge=0, le=1000)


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
    if period == "today":
        from zoneinfo import ZoneInfo
        with auth.connection() as conn:
            zone = ZoneInfo(conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"])
        start = end.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    else:
        start = end - timedelta(days=7 if period == "last_7" else 30)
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
    "my_memberships": {"schema": PageArguments, "description": "Read my explicitly linked store memberships, actual points balance and earn rate in basis points.", "permissions": ("authenticated_customer_chat",), "handler": benefit_reads.memberships},
    "my_coupons": {"schema": PageArguments, "description": "Read my issued coupons, actual terms, validity and redemption status.", "permissions": ("authenticated_customer_chat",), "handler": benefit_reads.coupons},
    "my_store_campaigns": {"schema": PageArguments, "description": "Read app-visible events for my active memberships or interested stores with active promotional consent.", "permissions": ("authenticated_customer_chat",), "handler": benefit_reads.customer_campaigns},
    "search_stores": {"schema": SearchArguments, "description": "Search published stores by store or menu name; limited public projection.", "permissions": ("authenticated_customer_chat",), "handler": store_reads.search_public_stores},
    "store_detail": {"schema": StoreDetail, "description": "Read bounded public store detail, active menu and hours.", "permissions": ("authenticated_customer_chat",), "handler": store_reads.get_public_store_detail},
    "my_complaints": {"schema": OwnStoreOperations, "description": "Read only status and timestamps of the signed-in customer's own complaints; no private complaint text.", "permissions": ("authenticated_customer_chat",), "handler": my_complaints},
    "search_public_stores": {
        "schema": StoreSearch,
        "description": "Search real public EatLog stores by store name, address region, or active menu name. For combined location and food requests, pass space-separated terms such as '수원 파스타 맛집'; all meaningful terms must match. Model preview 5, UI shows up to 20 in batches of 5. Use card_count for the displayed list, not the total catalog; no match means no matching public store.",
        "permissions": ("authenticated_customer_chat",),
        "handler": store_reads.search_public_stores,
    },
    "search_public_menus_by_price": {"schema": MenuPriceSearch,
        "description": "Search active public KRW menus. max_price is won; inclusive=true for 이하, false for 미만. Put the dish in query, use the verified store_id for a selected store or its exact full name. Keep explicit region and category filters. Drinks and alcohol are excluded. Matching menus for five preview stores. UI cards show up to 20 via more.",
        "permissions": ("authenticated_customer_chat",), "handler": customer_store_reads.search_public_menus_by_price},
    "discover_public_stores": {"schema": StoreDiscoveryQuery,
        "description": "Find real active published EatLog stores using the shared C01 discovery service by a region or coordinates, optionally exact food category. Five preview stores, up to 20 cards via more; no live open or booking claim.",
        "permissions": ("authenticated_customer_chat",), "handler": customer_store_reads.discover_public_stores},
    "get_public_store_detail": {
        "schema": StoreDetail,
        "description": "Read a real active published store's public name, address, introduction, active menu names, descriptions, prices, weekly hours and upcoming date exceptions. Menu is limited to ten; exceptions to fourteen in the next thirty days. Missing or unpublished stores return not_found. Use scheduled_open_now for the current schedule; null means unknown. Separate breaks, dated exceptions and live intake.",
        "permissions": ("authenticated_customer_chat",),
        "handler": store_reads.get_public_store_detail,
    },
    "my_reservations": {"schema": OwnReservationFilters, "description": "Read up to twenty of the authenticated customer's own reservations with actual times, party size and status; results may be truncated.", "permissions": ("authenticated_customer_chat",), "handler": customer_reservations.my_reservations},
    "my_reservation": {"schema": RecordId, "description": "Read one reservation only if owned by the authenticated customer; record_id is a reservation UUID. An unknown or another customer's ID yields not_found.", "permissions": ("authenticated_customer_chat",), "handler": customer_reservations.my_reservation},
    "my_waitlist": {"schema": OwnWaitlistFilters, "description": "For current position or status use current_only=true, scoped to the verified store if named. Read the authenticated customer's own waitlist entries, optionally filtered by local service day and status. Includes personal queue position, elapsed waiting minutes and call state.", "permissions": ("authenticated_customer_chat",), "handler": customer_waitlist.my_waitlist},
    "my_waitlist_entry": {"schema": RecordId, "description": "Read one waitlist entry only if owned by the authenticated customer; record_id is an entry UUID. Another customer's ID yields not_found.", "permissions": ("authenticated_customer_chat",), "handler": customer_waitlist.my_waitlist_entry},
    "reservation_floor_plan": {"schema": ReservationAvailability, "description": "Check current public table availability for a store and timezone-aware reservation start and party size. Snapshot only; not a confirmed reservation. Returns at most thirty tables and may be truncated.", "permissions": ("authenticated_customer_chat",), "handler": customer_reservations.reservation_floor_plan},
    "my_review_receipts": {"schema": NoArguments, "permissions":("authenticated_customer_chat",), "description":"List only receipt photos previously submitted with my own reviews. Never claim to issue a payment receipt or read image contents.", "handler":customer_visits.my_review_receipts},
    "my_reviewable_visits": {"schema": NoArguments, "description": "List my verified visits eligible for a first review. Use for writing a new review; let the customer select a visit and enter stars, text and evidence in the form.", "permissions": ("authenticated_customer_chat",), "handler": customer_visits.reviewable_visits},
    "my_visits": {"schema": OwnDayFilter, "description": "Read up to twenty confirmed visits linked to the authenticated customer's confirmation-time account. Personal payments include only explicitly attributed paid payments, grouped by currency. An empty attribution is unknown spend, not zero. This shared history has no visit status field.", "permissions": ("authenticated_customer_chat",), "handler": customer_visits.my_visits},
    "my_visit": {"schema": RecordId, "description": "Read one visit only from the authenticated customer's confirmed visit history. Another person's or unknown visit ID returns not_found. Personal payment totals are explicitly attributed only.", "permissions": ("authenticated_customer_chat",), "handler": customer_visits.my_visit},
    "reservation_available_times": {"schema": ReservationDateAvailability, "description": "Read actual future reservation starts and available table counts for a public EatLog store, local service date and party size through the shared reservation-slot service. Availability is a snapshot, not a booking; unavailable settings return unavailable.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.available_times},
    "public_booking_policy": {"schema": StoreDetail, "description": "Read customer reservation conditions for a published store: duration, slot interval and reservation grace. Unconfigured or ambiguous policy is unavailable.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.public_booking_policy},
    "public_waitlist_policy": {"schema": WaitlistEligibility, "description": "Check current customer waitlist intake for the known party size. Set after_call only for a requested call deadline. Do not infer a reason, wait estimate or completed registration.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.customer_waitlist_terms},
    "my_notifications": {"schema": NotificationFilters, "description": "Read the authenticated account's own recent app notifications and full unread count. Use reservation_calls_only for reservation start reminders. These do not mean admission or no-show. Notification read state is not changed.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.own_notifications},
    "my_reviews": {"schema": OwnDayFilter, "description": "Read the authenticated account's own reviews with rating and published reply. Review body is for the user's card only; no write is available.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.own_reviews},
    "public_store_reviews": {"schema": StoreDetail, "description": "Read only published public reviews and published store replies for a visible EatLog store. Results are bounded; do not expose private reviews.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.public_store_reviews},
    "my_complaint_list": {"schema": OwnStatusFilters, "description": "Read the authenticated account's own complaint subjects and status. Results may be truncated; no other customer's complaint is exposed.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.own_complaints},
    "my_complaint_detail": {"schema": RecordId, "description": "Read one complaint owned by the authenticated account with its public replies. Internal store notes are excluded; unknown and other-account records return not_found.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.own_complaint},
    "search_external_places": {"schema": StoreSearch, "description": "Request a live restaurant list in the customer result card. The browser retrieves place details and shows the verified count. Summarize the search conditions.", "permissions": ("authenticated_customer_chat",), "handler": customer_extra_reads.external_places},
}

from .staff_customer_forms import phone_form_read

from .merchant import operations_reads


class SegmentArguments(ReportArguments):
    dimension: Literal["weekday", "hour"] = "weekday"
    menu_name: str | None = Field(default=None, min_length=1, max_length=100)


class ArrivalArguments(PageArguments):
    scope: Literal["live", "completed", "cancelled"] = "live"
    business_date: date | None = None


MERCHANT_SPECS = {
    "store_conversation_index": {"schema": PageArguments, "description":"Page through shared folders and own chat record titles and categories for explicit organization tasks. Use record_id, never a chat session ID.", "permissions":("reports.read",),"handler":operations_reads.conversation_index},
    "store_pos_tables": {"schema":OwnStoreOperations,"description":"Current store POS tables, capacity, status and upcoming reservations for reception and calls.", "permissions":("seating.manage",),"handler":operations_reads.pos_tables},
    "store_pos_arrivals": {"schema": ArrivalArguments, "description": "POS reception queue for the current store including reservation start reminders, calls and admission eligibility. Read only; no arrival or visit inferred from calls. Offset pages of 20, not totals.", "permissions": ("visits.read",), "handler": operations_reads.arrivals},
    "store_staff_summary": {"schema": StaffSummary, "description": "Owner only. Set show_roster=true for employee names, staff list, roles or permissions. The private card resolves current names and permissions locally. Never request names in chat. Count active staff by role and list pending invitations with creation and expiry timestamps and IDs for explicit revocation. Do not guess the target.", "permissions": ("staff.owner",), "handler": operations_reads.staff_summary},
    "store_phone_groups": {"schema": OwnStoreOperations, "description": "CRM phone reservation groups, bookings and visits. Not individual customers or full history.", "permissions": ("crm.customers.read",), "handler": operations_reads.phone_groups},
    "store_anonymous_visits": {"schema": OwnStoreOperations, "description": "CRM anonymous visits and guests excluding phone reservation groups. Recent sample only.", "permissions": ("crm.customers.read",), "handler": operations_reads.anonymous_visits},
    "store_pos_segments": {"schema": SegmentArguments, "description": "Compare POS order counts, menu units, item amounts, discounts and historical unit price range by ISO weekday or local hour. Optional exact menu_name. Not payments, visitors or net revenue.", "permissions": ("reports.read",), "handler": operations_reads.pos_segments},
    "store_reservation_tables": {"schema":NoArguments, "permissions":("reservations.manage",), "description":"List registered tables available for staff booking selection with their names and capacity; not a future slot availability guarantee.", "handler":merchant_catalog.reservation_tables},
    "store_visit_orders": {"schema":RecordId, "permissions":("visits.read",), "description":"Read actual orders, payment and refund totals for a selected visit, preserving visit-level attribution.", "handler":merchant_catalog.visit_orders},
    "store_policy_versions": {"schema":NoArguments, "permissions":("stores.settings.read",), "description":"Read scheduled and past versions of reservation and waiting policies. Distinguish scheduled from currently effective.", "handler":merchant_catalog.policy_versions},
    "store_floor_plan_versions": {"schema":NoArguments, "permissions":("stores.settings.read",), "description":"List registered draft and published floor plan versions and table counts. Read only.", "handler":merchant_catalog.floor_plan_versions},
    "store_phone_booking_form": {"schema":NoArguments, "permissions":("reservations.manage",), "description":"Open the verified staff input form for a NEW telephone reservation. Never collect caller contact details in chat.", "handler":phone_form_read},
    "store_publication_readiness": {"schema":NoArguments, "permissions":("stores.settings.read",), "description":"Check real publication readiness and missing prerequisites for this store.", "handler":merchant_catalog.publication_readiness},
    "store_pos_hours": {"schema":NoArguments, "permissions":("pos.manage",), "description":"Read actual POS current open, break or closed status, today's exceptions and weekly hours.", "handler":merchant_catalog.pos_operating_hours},
    "store_reservation_journey": {"schema":RecordId, "permissions":("reservations.manage",), "description":"Read selected reservation event timeline and explicitly linked waiting queue history.", "handler":merchant_catalog.reservation_journey},
    "store_booking_comparison": {"schema": ReportArguments, "description": "Compare full-store reservation records, waitlist records and actual visit counts in equal-length store-local calendar periods. Default 7/15/30 days are completed days excluding today, matching the existing visit comparison; explicit custom dates are inclusive. Requires reservations.manage, visits.read and reports.read.", "permissions": ("reservations.manage", "visits.read", "reports.read"), "handler": merchant_reports.operations_comparison},
    "store_booking_status_list": {"schema": BookingListArguments, "description": "List up to 20 selected-store reservations or waitlist entries in a store-local period, optionally filtered by stored status. This bounded list is not an aggregate. Requires reservations.manage.", "permissions": ("reservations.manage",), "handler": merchant_reports.booking_status_list},
    "store_booking_name_candidates": {"schema": BookingNameArguments, "description": "Search reservation or waitlist contact name on server and return only opaque record candidates. Do not select a homonym; confirm in CRM. Requires reservations.manage.", "permissions": ("reservations.manage",), "handler": merchant_extra.booking_name_candidates},
    "store_field_customer_candidates": {"schema": FieldCustomerNameArguments, "description": "Search both reservation and waitlist name snapshots, including CRM-unregistered walk-ins, in the selected store. Returns separate record candidates, never a combined customer identity. Use for name-only follow-up or when CRM has no match. Requires reservations.manage.", "permissions": ("reservations.manage",), "handler": merchant_extra.field_customer_candidates},
    "store_today_reservation_people": {"schema": ReservationPeopleArguments, "description": "Read today's store-local reservation list with full count and actual scheduled_start, party size and status, including confirmed or called not-admitted, cancelled or no-show scope. Use for a question about which or when a reservation is scheduled; store_today_operations has counts but no individual times. Names are authorized UI-only. Requires reservations.manage.", "permissions": ("reservations.manage",), "handler": merchant_reservations.today_reservation_people},
    "store_operations_report": {"schema": ReportArguments, "description": "Full-store reservation and waitlist status counts, provisional cancellation/no-show rates, actual visits and hourly arrivals, and admitted waitlist timing. Use 7/15/30 store-local days or explicit inclusive start_date/end_date (up to 91 days). No bounded list denominator. Requires reservations.manage, visits.read and reports.read.", "permissions": ("reservations.manage", "visits.read", "reports.read"), "handler": merchant_reports.operations_report},
    "store_unsettled_orders": {"schema": UnsettledOrderScope, "description": "Count not fully settled virtual POS orders. Preserve the preceding order inquiry's order date range. Omit both dates only for all outstanding orders. Partial payments may exist.", "permissions": ("pos.manage",), "handler": merchant_reports.unsettled_orders},
    "store_pos_report": {"schema": ReportArguments, "description": "Read recorded POS order status counts and top menu quantities for a store-local period. Excludes cancelled orders/items; quantity is not sales revenue. Requires reports.read.", "permissions": ("reports.read",), "handler": merchant_reports.pos_report},
    "store_recorded_payments": {"schema": ReportArguments, "description": "Compare shared CRM recorded paid, refund and net amounts by currency for equal store-local periods. Payments use payment date; refunds use refund date. These are virtual POS records, not settled accounts. Requires reports.read.", "permissions": ("reports.read",), "handler": merchant_reports.recorded_payments},
    "store_refunds": {"schema": PagedReportArguments, "description": "Read full-store refund event counts and amounts by currency plus at most 20 events in a store-local period. Full/partial describes cumulative payment refund state after an event. No reason or customer identity. Requires reports.read and pos.manage.", "permissions": ("reports.read", "pos.manage"), "handler": merchant_reports.refund_records},
    "store_no_show_report": {"schema": ReportArguments, "description": "Read scheduled-date reservation, grace-expired, confirmed no-show and cancelled counts. Default 7/30 day range reuses shared CRM service; 15 days or explicit dates follow its store-local current-status basis. Counts only; no agreed no-show rate. Requires reports.read.", "permissions": ("reports.read",), "handler": merchant_reports.no_show_report},
    "store_review_report": {"schema": ReportArguments, "description": "Read full-store published review rating and published-reply counts plus bounded review cards. Public reply body is shown only in application card, not model input. Requires reviews.read.", "permissions": ("reviews.read",), "handler": merchant_extra.review_report},
    "store_current_waiting": {"schema": OwnStoreOperations, "description": "Summary only for overall queue or explicit count requests. For a specific live queue status use store_active_waitlist. No reliable live estimated minutes; never invent one. Requires reservations.manage.", "permissions": ("reservations.manage",), "handler": merchant_reports.current_waiting},
    "store_note_candidates": {"schema": RecordId, "description": "Find note references and creation dates for a selected CRM customer before editing a note. Ask which note if several match. No private note contents.", "permissions": ("crm.notes.read",), "handler": merchant_crm.note_candidates},
    "store_recall_candidates": {"schema": OwnStoreOperations, "description": "Policy only for explicit expired-call policy questions. Never determines a team's status. For live or first-in-line calls use store_active_waitlist.", "permissions": ("reservations.manage",), "handler": merchant_waitlist.recall_candidates},
    "store_active_waitlist": {"schema": ActiveQueueArguments, "description": "List live teams and automatic call status. No manual waitlist calls in chat. For waiting teams (including short status follow-ups) use status=waiting, called teams status=called, both status=all. Includes team and people counts. Names stay in authorized UI only. Use status=all for the first waiting candidate and distinguish already called teams. Requires reservations.manage.", "permissions": ("reservations.manage",), "handler": merchant_waitlist.active_waitlist},
    "store_current_visitor_people": {"schema": PageArguments, "description": "Read currently arrived, not completed visits and only linked CRM or source-booking name labels in authorized UI. A booking label is not proof of personal attribution. Requires visits.read, crm.customers.read and reservations.manage.", "permissions": ("visits.read", "crm.customers.read", "reservations.manage"), "handler": merchant_reports.current_visitor_people},
    "store_current_visits": {"schema": PageArguments, "description": "Read current arrived and not-yet-completed visits and guest counts in selected store, in authorized 20-record pages. No customer identity. Requires visits.read.", "permissions": ("visits.read",), "handler": merchant_reports.current_visits},
    "store_repeat_visits": {"schema": RepeatVisitArguments, "description": "Active store members only. Count customers with >=2 attributed visit records / >=1 in a period including cancelled visits. Not attendance. Exclude anonymous visitors. Requires crm.customers.read.", "permissions": ("crm.customers.read",), "handler": merchant_reports.repeat_visits},
    "store_daily_report": {"schema": DailyArguments, "description": "Shared daily report of visits, recorded paid, refund and net amounts by currency for 7/15/30 store-local days. Virtual POS records, not settled accounts. Requires reports.read.", "permissions": ("reports.read",), "handler": merchant_extra.daily_report},
    "store_order_detail": {"schema": RecordId, "description": "Read one selected-store POS order and items by verified order UUID, without customer attribution or provider identifiers. Requires pos.manage.", "permissions": ("pos.manage",), "handler": merchant_extra.order_detail},
    "store_customer_name_candidates": {"schema": CustomerNameArguments, "description": "Server-side exact or bounded partial whitespace-normalized CRM name candidates. Return opaque references only. Partial or homonym matches never prove identity; user must select one. Requires crm.customers.read.", "permissions": ("crm.customers.read",), "handler": merchant_extra.customer_name_candidates},
    "store_customer_visit_analysis": {"schema": CustomerVisitArguments, "description": "Selected registered CRM customer. All history by default, or 1-91 local days ending today, or explicit inclusive dates. Record count includes cancelled visits. Only attended_count and attendance patterns support coupon suggestions. Reverify customer and crm.customers.read.", "permissions": ("crm.customers.read",), "handler": merchant_customer_analysis.visit_analysis},
    "store_customer_booking_analysis": {"schema": RecordId, "description": "Analyze one explicitly selected same-store CRM customer's reservations and waitlist records only when store_customer_id is explicitly linked. Separate cancelled, grace-expired, confirmed no-show and admitted status. Requires crm.customers.read and reservations.manage.", "permissions": ("crm.customers.read", "reservations.manage"), "handler": merchant_customer_analysis.booking_analysis},
    "store_customer_payment_menu_analysis": {"schema": RecordId, "description": "Analyze one explicitly selected same-store CRM customer's attributed paid payments, per-payment refunds, remaining amounts and personally attributed items. If absent, separately report items on orders paid by this customer, including companions. No personal inference or refund menu allocation. Requires crm.customers.read and pos.manage.", "permissions": ("crm.customers.read", "pos.manage"), "handler": merchant_customer_analysis.payment_menu_analysis},
    "store_selected_customer_membership": {"schema": RecordId, "description": "Read membership status, join date, authoritative points balance, recent points ledger, issued coupons and payment benefits only for an explicitly selected CRM customer in this store. No phone or account inference. Requires crm.customers.read. The customer must first be selected from authorized CRM candidates.", "permissions": ("crm.customers.read",), "handler": merchant_membership.selected_customer_membership},
    "store_reviews": {"schema": OwnStoreOperations, "description": "Read bounded selected-store review ratings and statuses via shared review service; no author or review body sent to model. Requires reviews.read.", "permissions": ("reviews.read",), "handler": merchant_extra.store_reviews},
    "store_complaints": {"schema": OwnStoreOperations, "description": "Read bounded selected-store complaint references, subject and status via shared complaint service. Requires complaints.read.", "permissions": ("complaints.read",), "handler": merchant_extra.store_complaints},
    "store_complaint": {"schema": RecordId, "description": "Read selected-store complaint subject and status by verified UUID, without account, contact or private message body. Requires complaints.read.", "permissions": ("complaints.read",), "handler": merchant_extra.store_complaint},
    "store_unread_reviews": {"schema": NoArguments, "description": "Read the current employee's unread review count in the selected store.", "permissions": ("reviews.read",), "handler": benefit_reads.unread_reviews},
    "store_unread_complaints": {"schema": NoArguments, "description": "Read the current employee's unread complaint count in the selected store.", "permissions": ("complaints.read",), "handler": benefit_reads.unread_complaints},
    "store_coupon_history": {"schema": PageArguments, "description":"Store coupon issue, discount, minimum payment, expiry and redemption details without recipient identifiers. Offset pages of 20 within latest 100 nonrevoked entries.", "permissions":("crm.customers.read",),"handler":benefit_reads.coupon_history},
    "store_coupon_totals": {"schema": NoArguments, "description": "Read aggregate store coupon counts: issued excluding revoked, currently available, ever redeemed and redeemed today in store timezone. No member records.", "permissions": ("crm.customers.read",), "handler": benefit_reads.coupon_totals},
    "store_membership_earn_rate": {"schema": NoArguments, "description": "Read the store membership earning rate in basis points. This uses the settings management permission.", "permissions": ("stores.settings.manage",), "handler": benefit_reads.earn_rate},
    "store_campaigns": {"schema": PageArguments, "description": "Read selected store campaigns, public visibility, scheduled dates and issued coupon counts excluding revoked coupons. This is not redemption data.", "permissions": ("crm.customers.read",), "handler": benefit_reads.merchant_campaigns},
    "store_menu_settings": {"schema": MenuQueryArguments, "description": "Read the selected store's complete registered menu counts and a page of active and inactive menu names, descriptions, actual prices and currencies. Requires stores.settings.read. Use this for inactive items, total registered count, menu configuration and menu composition or pricing advice. Optional query filters by menu name; offset pages 50 results. No costs, profits, market prices or sales are available.", "permissions": ("stores.settings.read",), "handler": merchant_catalog.store_menu_settings},
    "store_pos_menu": {"schema": MenuQueryArguments, "description": "Read only currently active sale menu items and actual prices in the selected store. Requires pos.manage; never infer the existence or count of inactive items. Optional query filters by menu name; offset pages 50 results. Use for a selling-price question when settings access is unavailable.", "permissions": ("pos.manage",), "handler": merchant_catalog.store_pos_menu},
    "store_current_policy": {"schema": OwnStoreOperations, "description": "Read only the currently effective selected-store reservation and waitlist policy, its version and actual configured durations. Requires stores.settings.read. A missing current policy is not_configured; do not present defaults or pending future policies as current.", "permissions": ("stores.settings.read",), "handler": merchant_catalog.store_current_policy},
    "store_layout_overview": {"schema": PageArguments, "description": "Read actual registered active and inactive tables, capacities and the currently effective published floor plan and placements for the selected store. Requires stores.settings.read. Historical drafts and pending versions are never presented as current. Offset pages 50 items; counts cover all registered tables.", "permissions": ("stores.settings.read",), "handler": merchant_catalog.store_layout_overview},
    "store_current_seats": {"schema": PageArguments, "description": "Read the selected store's currently effective placed active tables and classify actual occupancy, reservation holds, called waitlist holds, restrictions, free and unknown states using current allocations and blocks. Requires seating.manage. Free is not proof of future reservation availability. Offset pages 50; counts cover all active placed tables.", "permissions": ("seating.manage",), "handler": merchant_seats.store_current_seats},
    "store_today_operations": {"schema": OwnStoreOperations, "description": "Get full-store counts for today's store-local date: scheduled reservations, confirmed not-yet-admitted reservations, currently waiting and called teams, actual visits and guests. Counts only: use store_today_reservation_people if the question needs individual reservation times or party sizes. Requires reservations.manage and visits.read; canceled/no-show reservations are not visits.", "permissions": ("reservations.manage", "visits.read"), "handler": merchant_comparison.store_today_operations},
    "store_visit_comparison": {"schema": ComparisonArguments, "description": "Compare actual arrived visit counts and guest counts for the last 7, 15 or 30 complete store-local calendar days against the immediately preceding equal period. Requires reports.read. Zero counts are real; percentage is unavailable if the previous guest count is zero. No sales inference.", "permissions": ("reports.read",), "handler": merchant_comparison.store_visit_comparison},
    "store_sales_summary": {"schema": PeriodArguments, "description": "Read shared store visit and paid totals by currency for the selected period; team payments are not personal spend. Requires reports.read.", "permissions": ("reports.read",), "handler": store_sales_summary},
    "store_customer_overview": {"schema": OwnStoreOperations, "description": "Count CRM customers in the authorized selected store.", "permissions": ("crm.customers.read",), "handler": store_customer_overview},
    "store_complaint_summary": {"schema": OwnStoreOperations, "description": "Read only complaint status counts in the authorized selected store.", "permissions": ("complaints.read",), "handler": store_complaint_summary},
    "get_own_store_operations": {
        "schema": HoursArguments,
        "description": "Read the authenticated staff member's selected store settings and scheduled hours. Exceptions may cover 1-90 future days, paged with exception_offset. Requires active membership and stores.settings.read permission. Never accept a model-supplied store ID. Does not verify current open status.",
        "permissions": ("stores.settings.read",),
        "handler": merchant_store_reads.get_own_store_operations,
    },
    "store_reservations": {"schema": OwnStoreOperations, "description": "Read up to twenty reservations in the selected authenticated store. Requires reservations.manage; source contains at most 200 bookings from seven days ago onward and is not a full historical total.", "permissions": ("reservations.manage",), "handler": merchant_reservations.store_reservations},
    "store_waitlist": {"schema": OwnStoreOperations, "description": "Read up to twenty waitlist entries in the selected authenticated store. Requires reservations.manage; source contains at most 200 entries from server yesterday onward and is not a full historical total.", "permissions": ("reservations.manage",), "handler": merchant_waitlist.store_waitlist},
    "store_reservation": {"schema": RecordId, "description": "Read one actual reservation in the authenticated selected store by record_id. Requires reservations.manage. Unknown or another store's ID returns not_found. No customer identity is returned.", "permissions": ("reservations.manage",), "handler": merchant_reservations.store_reservation},
    "store_waitlist_entry": {"schema": RecordId, "description": "Read one actual waitlist entry and its call/admission timestamps in the authenticated selected store by record_id. Requires reservations.manage. Unknown or another store's ID returns not_found. No customer identity is returned.", "permissions": ("reservations.manage",), "handler": merchant_waitlist.store_waitlist_entry},
    "store_visits": {"schema": OwnStoreOperations, "description": "Read at most twenty of the selected store's actual visits from a source limited to 100; requires visits.read. This is not a full-period count.", "permissions": ("visits.read",), "handler": merchant_crm.store_visits},
    "store_visit": {"schema": RecordId, "description": "Read one selected-store visit and confirmed customer count without identities or team payments. Requires visits.read and crm.customers.read, as in shared CRM detail.", "permissions": ("visits.read", "crm.customers.read"), "handler": merchant_crm.store_visit},
    "store_customers": {"schema": OwnStoreOperations, "description": "For who is registered or a request to see customer names, use this CRM roster and select store_customers in display_tools. Authorized list and visit detail cards show current CRM names separately. Direct users to the card without claiming names unavailable or guessing them. Up to 20 opaque references and visit counts from 100 selected-store records. Requires crm.customers.read.", "permissions": ("crm.customers.read",), "handler": merchant_crm.store_customers},
    "store_customer": {"schema": RecordId, "description": "Read one store-scoped customer reference and bounded confirmed visit history, without names, account IDs, notes or personal payment amounts. Requires crm.customers.read.", "permissions": ("crm.customers.read",), "handler": merchant_crm.store_customer},
    "store_customer_attributed_payments": {"schema": RecordId, "description": "Read only a selected store customer's explicitly attributed paid virtual POS payment totals by currency. Requires crm.customers.read AND pos.manage at execution. No attribution is unknown spend, not zero; no contact, account or raw payment fields.", "permissions": ("crm.customers.read", "pos.manage"), "handler": merchant_crm.store_customer_attributed_payments},
}


CUSTOMER_DETAIL_SPECS = {name: SPECS[name] for name in (
    "search_public_stores", "search_public_menus_by_price", "discover_public_stores", "get_public_store_detail", "my_reservation",
    "my_waitlist_entry", "reservation_floor_plan", "my_visit",
    "reservation_available_times", "public_booking_policy", "public_waitlist_policy", "my_notifications", "my_reviews", "public_store_reviews",
    "my_complaint_list", "my_complaint_detail", "search_external_places",
)}
MERCHANT_DETAIL_SPECS = {name: MERCHANT_SPECS[name] for name in (
    "get_own_store_operations", "store_reservations", "store_waitlist",
    "store_reservation", "store_waitlist_entry", "store_visits", "store_visit",
    "store_customers", "store_customer", "store_customer_attributed_payments",
    "store_customer_visit_analysis", "store_customer_booking_analysis", "store_customer_payment_menu_analysis", "store_selected_customer_membership",
)}


def execute(name, arguments, account_id, mode="customer", store_id=None):
    if mode == "merchant":
        if account_id is None or store_id is None or name not in MERCHANT_SPECS:
            raise ValueError("Unknown or disallowed tool")
        args = MERCHANT_SPECS[name]["schema"].model_validate(arguments)
        if name == "store_staff_summary" and args.show_roster:
            return {**operations_reads.staff_summary(account_id, store_id), "show_roster": True}
        if name == "store_coupon_history":
            return benefit_reads.coupon_history(account_id,store_id,args.offset)
        if name == "store_conversation_index":
            return operations_reads.conversation_index(account_id,store_id,args.offset)
        if name == "store_pos_arrivals":
            return operations_reads.arrivals(account_id, store_id, **args.model_dump())
        if name == "store_pos_segments":
            return operations_reads.pos_segments(account_id, store_id, **args.model_dump())
        if name == "store_campaigns":
            return benefit_reads.merchant_campaigns(account_id, store_id, args.offset)
        if name == "store_unsettled_orders":
            return merchant_reports.unsettled_orders(account_id, store_id, args.start_date, args.end_date)
        if name == "get_own_store_operations":
            return merchant_store_reads.get_own_store_operations(account_id, store_id, args.exception_days, args.exception_offset)
        if name == "store_refunds":
            return merchant_reports.refund_records(account_id, store_id, args.period_days, args.start_date, args.end_date, args.offset)
        if name in ("store_operations_report", "store_pos_report", "store_recorded_payments", "store_no_show_report", "store_review_report", "store_repeat_visits", "store_booking_comparison"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.period_days, args.start_date, args.end_date)
        if name == "store_booking_status_list":
            return merchant_reports.booking_status_list(account_id, store_id, args.kind, args.status, args.period_days, args.start_date, args.end_date, args.offset)
        if name == "store_booking_name_candidates":
            return merchant_extra.booking_name_candidates(account_id, store_id, args.kind, args.name)
        if name == "store_field_customer_candidates":
            return merchant_extra.field_customer_candidates(account_id, store_id, args.name, args.offset)
        if name == "store_today_reservation_people":
            return merchant_reservations.today_reservation_people(account_id, store_id, args.scope, args.offset)
        if name == "store_active_waitlist":
            return merchant_waitlist.active_waitlist(account_id, store_id, args.offset, args.status)
        if name == "store_current_visitor_people":
            return merchant_reports.current_visitor_people(account_id, store_id, args.offset)
        if name == "store_current_visits":
            return merchant_reports.current_visits(account_id, store_id, args.offset)
        if name == "store_daily_report":
            return merchant_extra.daily_report(account_id, store_id, args.period_days)
        if name == "store_customer_name_candidates":
            return merchant_extra.customer_name_candidates(account_id, store_id, args.name, args.offset)
        if name in ("store_order_detail", "store_complaint", "store_note_candidates"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.record_id)
        if name in ("store_menu_settings", "store_pos_menu"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.query, args.offset)
        if name in ("store_layout_overview", "store_current_seats"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.offset)
        if name in ("store_reservation_journey","store_visit_orders"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.record_id)
        if name == "store_sales_summary":
            return store_sales_summary(account_id, store_id, args.period)
        if name in ("store_today_operations","store_visit_comparison"):
            from zoneinfo import ZoneInfo
            with auth.connection() as conn:
                for permission in MERCHANT_SPECS[name]["permissions"]:
                    authorize(conn,account_id,store_id,permission)
                zone=ZoneInfo(conn.execute("SELECT timezone FROM stores WHERE id=%s",(store_id,)).fetchone()["timezone"])
            if name=="store_today_operations":
                return merchant_comparison.store_today_operations(account_id, store_id, zone)
            return merchant_comparison.store_visit_comparison(account_id, store_id, args.period_days, zone)
        if name in ("store_customer_visit_analysis", "store_customer_booking_analysis",
                    "store_customer_payment_menu_analysis"):
            from ..store_visit_writes import authorize as check_crm
            with auth.connection() as conn, conn.transaction():
                check_crm(conn,account_id,store_id,"crm.customers.read")
                if not conn.execute("""SELECT 1 FROM store_memberships sm JOIN store_customers sc
                    ON (sm.store_id,sm.store_customer_id)=(sc.store_id,sc.id)
                    WHERE sc.store_id=%s AND sc.id=%s AND sc.status='active' AND sm.status='active'""",
                    (store_id,args.record_id)).fetchone():
                    raise HTTPException(404,detail={"code":"CUSTOMER_NOT_FOUND"})
        if name == "store_customer_visit_analysis":
            return merchant_customer_analysis.visit_analysis(account_id, store_id, args.record_id,
                                                              args.period_days, args.start_date, args.end_date)
        if name in ("store_reservation", "store_waitlist_entry", "store_visit", "store_customer", "store_customer_attributed_payments",
                    "store_customer_booking_analysis", "store_customer_payment_menu_analysis", "store_selected_customer_membership"):
            return MERCHANT_SPECS[name]["handler"](account_id, store_id, args.record_id)
        return MERCHANT_SPECS[name]["handler"](account_id, store_id)
    if mode != "customer" or store_id is not None or name not in SPECS or account_id is None:
        raise ValueError("Unknown or disallowed tool")
    args = SPECS[name]["schema"].model_validate(arguments)
    if name in ("my_memberships", "my_coupons", "my_store_campaigns"):
        return SPECS[name]["handler"](account_id, args.offset)
    if name in ("my_reviewable_visits","my_review_receipts"):
        return SPECS[name]["handler"](account_id)
    if name == "search_stores":
        return store_reads.search_public_stores(args.keyword.strip())
    if name == "store_detail":
        return store_reads.get_public_store_detail(args.store_id)
    if name == "search_public_stores":
        return SPECS[name]["handler"](args.query.strip())
    if name == "search_public_menus_by_price":
        return SPECS[name]["handler"](args.max_price, args.inclusive, args.query,
                                     **args.model_dump(include={'store_id', 'region', 'category'}, exclude_none=True))
    if name == "discover_public_stores":
        return SPECS[name]["handler"](args)
    if name == "get_public_store_detail":
        return SPECS[name]["handler"](args.store_id)
    if name == "my_reservations":
        return customer_reservations.my_reservations(account_id, **args.model_dump(exclude_defaults=True))
    if name == "my_waitlist":
        return customer_waitlist.my_waitlist(account_id, **args.model_dump(exclude_defaults=True))
    if name == "my_complaints":
        return SPECS[name]["handler"](account_id)
    if name in ("my_reservation", "my_waitlist_entry", "my_visit"):
        return SPECS[name]["handler"](account_id, args.record_id)
    if name == "reservation_floor_plan":
        return SPECS[name]["handler"](args.store_id, args.scheduled_start, args.party_size)
    if name == "reservation_available_times":
        return SPECS[name]["handler"](args.store_id, args.service_date, args.party_size)
    if name in ("my_visits", "my_notifications", "my_reviews", "my_complaint_list"):
        return SPECS[name]["handler"](account_id, **args.model_dump(exclude_defaults=True))
    if name == "my_complaint_detail":
        return SPECS[name]["handler"](account_id, args.record_id)
    if name == "public_waitlist_policy":
        return SPECS[name]["handler"](account_id, args.store_id, args.party_size, args.after_call)
    if name in ("public_store_reviews", "public_booking_policy"):
        return SPECS[name]["handler"](args.store_id)
    if name == "search_external_places":
        return SPECS[name]["handler"](args.query.strip())
    raise ValueError("Unknown or disallowed tool")
