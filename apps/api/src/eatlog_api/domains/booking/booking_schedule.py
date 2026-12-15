from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg import Connection

from .booking_storage import load_registered_floor_plan
from .customer_waitlist import WaitlistRequest


def active_policy_id(conn: Connection, store_id: UUID) -> UUID:
    rows = conn.execute(
        """SELECT p.id FROM operating_policies p JOIN stores s ON s.id=p.store_id
           WHERE p.store_id=%s AND s.status='active' AND p.effective_from<=now()
             AND (p.effective_to IS NULL OR now()<p.effective_to) LIMIT 2""", (store_id,),
    ).fetchall()
    if len(rows) != 1:
        raise HTTPException(409, detail="Booking policy unavailable or ambiguous")
    return rows[0]["id"]


class NoPublishedFloorPlan(HTTPException):
    """No published version covers the requested instant."""


def published_plan_id(conn: Connection, store_id: UUID, at: datetime) -> UUID:
    rows = conn.execute(
        """SELECT id FROM floor_plan_versions WHERE store_id=%s AND status='published'
             AND effective_from<=%s AND (effective_to IS NULL OR %s<effective_to) LIMIT 2""",
        (store_id, at, at),
    ).fetchall()
    if len(rows) != 1:
        error = NoPublishedFloorPlan if not rows else HTTPException
        raise error(409, detail="Published floor plan unavailable or ambiguous")
    return rows[0]["id"]


def operating_windows(conn: Connection, store_id: UUID, at: datetime):
    store = conn.execute("SELECT timezone FROM stores WHERE id=%s AND status='active'", (store_id,)).fetchone()
    if store is None:
        return []
    zone = ZoneInfo(store["timezone"])
    today = at.astimezone(zone).date()
    days = [today - timedelta(days=1), today]
    regular = conn.execute(
        """SELECT weekday,period_kind,starts_at,ends_at,crosses_midnight FROM operating_hours
           WHERE store_id=%s AND weekday=ANY(%s) AND period_kind IN ('open','break')""",
        (store_id, [day.weekday() for day in days]),
    ).fetchall()
    exceptions = conn.execute(
        """SELECT service_date,is_closed,starts_at,ends_at FROM operating_exceptions
           WHERE store_id=%s AND service_date=ANY(%s)""", (store_id, days),
    ).fetchall()

    def bounds(day, row, overnight):
        return (datetime.combine(day, row["starts_at"], zone).astimezone(UTC),
                datetime.combine(day + timedelta(days=overnight), row["ends_at"], zone).astimezone(UTC))

    windows = []
    for day in days:
        special = [row for row in exceptions if row["service_date"] == day]
        if any(row["is_closed"] for row in special):
            continue
        periods = [row for row in regular if row["weekday"] == day.weekday()]
        overrides = [row for row in special if row["starts_at"] is not None]
        opens = ([bounds(day, row, row["ends_at"] < row["starts_at"]) for row in overrides]
                 if overrides else [bounds(day, row, row["crosses_midnight"])
                                    for row in periods if row["period_kind"] == "open"])
        # A dated special opening replaces that service day's regular timetable,
        # including its regular breaks. Closure replaces the day altogether.
        breaks = ([] if overrides else
                  [bounds(day, row, row["crosses_midnight"]) for row in periods
                   if row["period_kind"] == "break"])
        windows.extend((day, start, end, breaks) for start, end in opens)
    return windows


def validate_reservation_slot(
    conn: Connection, store_id: UUID, policy_id: UUID, plan_id: UUID,
    start: datetime, end: datetime,
) -> None:
    if published_plan_id(conn, store_id, start) != plan_id:
        raise HTTPException(409, detail="Published floor plan changed")
    policy = conn.execute("SELECT slot_minutes FROM operating_policies WHERE id=%s AND store_id=%s",
                          (policy_id, store_id)).fetchone()
    if policy is None or policy["slot_minutes"] is None:
        raise HTTPException(409, detail="Reservation interval unavailable")
    interval = timedelta(minutes=policy["slot_minutes"])
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    if not any(opened <= start < end <= closed and (start - opened) % interval == timedelta(0)
               and not any(start < b_end and end > b_start for b_start, b_end in breaks)
               for _, opened, closed, breaks in operating_windows(conn, store_id, start)):
        raise HTTPException(409, detail="Reservation time unavailable")


def eligible_waitlist_day(conn: Connection, request: WaitlistRequest, at: datetime) -> date | None:
    day, _ = waitlist_schedule_decision(conn, request, at)
    return day


def current_service_days(conn: Connection, store_id: UUID, at: datetime):
    """Evaluate hours without assuming a party size or table availability."""
    current = [(day, breaks) for day, opened, closed, breaks in operating_windows(conn, store_id, at)
               if opened <= at < closed]
    days = [day for day, breaks in current if not any(start <= at < end for start, end in breaks)]
    return days, None if days else ("BREAK" if current else "OUTSIDE_HOURS")


def waitlist_schedule_decision(conn: Connection, request: WaitlistRequest, at: datetime):
    """Share the intake decision between the customer preview and the final write."""
    days, unavailable = current_service_days(conn, request.store_id, at)
    if not days:
        return None, unavailable
    plan_id = published_plan_id(conn, request.store_id, at)
    plan = load_registered_floor_plan(conn, store_id=request.store_id, floor_plan_id=plan_id,
                                    starts_at=at, ends_at=at + timedelta(microseconds=1),
                                    party_size=request.party_size)
    if not plan or not plan.tables:
        return None, "SETUP_UNAVAILABLE"
    if not any(table.min_capacity <= request.party_size <= table.max_capacity
                           for table in plan.tables):
        return None, "PARTY_UNSUPPORTED"
    # A fully unavailable persisted snapshot is conclusive even before call holds are integrated.
    if any(table.is_available for table in plan.tables):
        return None, "CHECK_WALK_IN"
    return min(days), "AVAILABLE"
