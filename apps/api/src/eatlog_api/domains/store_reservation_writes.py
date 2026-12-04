"""M04 reservation arrival operations shared by the customer and store records.

The store-wide lock matches customer booking writes. Authorization, state,
allocation, visit and event changes are checked and saved in one transaction.
"""

from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from psycopg import errors

from eatlog_api import auth
from eatlog_api.domains.booking import booking_schedule, booking_storage
from eatlog_api.domains.store_crm_rules import (
    ReservationStatus, TransitionOutcome, reservation_transition,
)


router = APIRouter(prefix="/stores/{store_id}/reservations", tags=["store-reservations"])


class AdmissionRequest(BaseModel):
    table_id: UUID | None = None


class NoShowRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class ReservationState(BaseModel):
    reservation_id: UUID
    store_id: UUID
    status: str
    visit_id: UUID | None = None


def conflict(code: str) -> HTTPException:
    return HTTPException(409, detail={"code": code, "message": code})


def authorize_manager(conn, account_id: UUID, store_id: UUID) -> None:
    staff = conn.execute(
        """SELECT ss.role_code, ss.permissions FROM store_staff ss
           JOIN stores s ON s.id=ss.store_id JOIN accounts a ON a.id=ss.account_id
           WHERE ss.account_id=%s AND ss.store_id=%s AND ss.status='active'
             AND ss.ended_at IS NULL AND s.status='active' AND a.status='active'
           FOR SHARE OF ss, s, a""",
        (account_id, store_id),
    ).fetchone()
    if not staff:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})
    permissions = staff["permissions"] if isinstance(staff["permissions"], dict) else {}
    if staff["role_code"] != "owner" and permissions.get("reservations.manage") is not True:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})


def lock_reservation(conn, store_id: UUID, reservation_id: UUID):
    row = conn.execute(
        """SELECT r.*, p.no_show_grace_minutes, p.occupancy_minutes,
                  r.scheduled_start + p.no_show_grace_minutes * interval '1 minute' AS grace_deadline
           FROM reservations r JOIN operating_policies p
             ON (p.id, p.store_id) = (r.policy_id, r.store_id)
           WHERE r.id=%s AND r.store_id=%s FOR UPDATE OF r""",
        (reservation_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "RESERVATION_NOT_FOUND"})
    return row


def existing_visit(conn, store_id: UUID, reservation_id: UUID) -> UUID | None:
    row = conn.execute(
        "SELECT id FROM visits WHERE store_id=%s AND reservation_id=%s",
        (store_id, reservation_id),
    ).fetchone()
    return row["id"] if row else None


def confirmed_reservation_customer(conn, row):
    """Resolve only the booked app account or an explicitly stored store customer."""
    account_id = row["booked_by_account_id"]
    customer_id = row["store_customer_id"]
    if account_id is None and customer_id is None:
        return None, None
    if customer_id is not None:
        customer = conn.execute(
            """SELECT id,current_account_id FROM store_customers
               WHERE id=%s AND store_id=%s AND status='active' FOR UPDATE""",
            (customer_id, row["store_id"]),
        ).fetchone()
        if customer is None or (account_id is not None and customer["current_account_id"] != account_id):
            raise conflict("RESERVATION_CUSTOMER_IDENTITY_CONFLICT")
        return customer_id, customer["current_account_id"]
    account = conn.execute(
        "SELECT id,display_name FROM accounts WHERE id=%s AND status='active' FOR SHARE",
        (account_id,),
    ).fetchone()
    if account is None:
        raise conflict("RESERVATION_CUSTOMER_IDENTITY_CONFLICT")
    customer = conn.execute(
        """SELECT id,status FROM store_customers
           WHERE store_id=%s AND current_account_id=%s FOR UPDATE""",
        (row["store_id"], account_id),
    ).fetchone()
    if customer is not None:
        if customer["status"] != "active":
            raise conflict("RESERVATION_CUSTOMER_IDENTITY_CONFLICT")
        return customer["id"], account_id
    customer_id = uuid4()
    conn.execute(
        """INSERT INTO store_customers(id,store_id,current_account_id,display_name,status)
           VALUES (%s,%s,%s,%s,'active')""",
        (customer_id, row["store_id"], account_id, account["display_name"]),
    )
    return customer_id, account_id


def response(conn, row) -> ReservationState:
    return ReservationState(
        reservation_id=row["id"], store_id=row["store_id"], status=row["status"],
        visit_id=existing_visit(conn, row["store_id"], row["id"]),
    )


def expire_confirmed(conn, row, actor_id: UUID, now: datetime):
    if row["status"] == ReservationStatus.GRACE_EXPIRED.value:
        return row
    if row["status"] != ReservationStatus.CONFIRMED.value:
        raise conflict("RESERVATION_STATE_CONFLICT")
    if row["grace_deadline"] is None:
        raise conflict("RESERVATION_GRACE_NOT_CONFIGURED")
    if now < row["grace_deadline"]:
        raise conflict("RESERVATION_GRACE_NOT_ELAPSED")
    if existing_visit(conn, row["store_id"], row["id"]):
        raise conflict("RESERVATION_ALREADY_ADMITTED")
    decision = reservation_transition(
        ReservationStatus.CONFIRMED, ReservationStatus.GRACE_EXPIRED, grace_elapsed=True,
    )
    if decision.outcome is not TransitionOutcome.ALLOWED or not decision.release_seat:
        raise conflict("RESERVATION_STATE_CONFLICT")
    released = conn.execute(
        """UPDATE seat_allocations SET status='released', is_blocking=false, released_at=%s
           WHERE store_id=%s AND reservation_id=%s AND visit_id IS NULL AND is_blocking
           RETURNING id""",
        (now, row["store_id"], row["id"]),
    ).fetchall()
    if not released:
        raise conflict("RESERVATION_ALLOCATION_MISSING")
    conn.execute(
        "UPDATE reservations SET status='grace_expired' WHERE id=%s AND store_id=%s",
        (row["id"], row["store_id"]),
    )
    conn.execute(
        """INSERT INTO reservation_events
           (id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at)
           VALUES (%s,%s,%s,'reservation_grace_expired','confirmed','grace_expired',%s)""",
        (uuid4(), row["id"], actor_id, now),
    )
    return {**row, "status": ReservationStatus.GRACE_EXPIRED.value}


def admission_window_open(conn, store_id: UUID, now: datetime, end: datetime) -> bool:
    return any(
        opened <= now < end <= closed
        and not any(now < b_end and end > b_start for b_start, b_end in breaks)
        for _, opened, closed, breaks in booking_schedule.operating_windows(conn, store_id, now)
    )


def transaction(store_id: UUID, account_id: UUID):
    """Return a context manager that takes the common booking lock and rechecks staff."""
    from contextlib import contextmanager

    @contextmanager
    def managed():
        try:
            with auth.connection() as conn, conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (store_id,))
                authorize_manager(conn, account_id, store_id)
                now = conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]
                yield conn, now
        except errors.ExclusionViolation as exc:
            raise conflict("TABLE_UNAVAILABLE") from exc

    return managed()


@router.get("/{reservation_id}/journey")
def reservation_journey(
    store_id: UUID, reservation_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    """Show the original reservation and explicitly linked rewait entries to this store."""
    with transaction(store_id, account["id"]) as (conn, _):
        row = lock_reservation(conn, store_id, reservation_id)
        reservation_events = conn.execute(
            """SELECT event_type,from_status,to_status,reason,occurred_at
               FROM reservation_events WHERE reservation_id=%s ORDER BY occurred_at,id""",
            (reservation_id,),
        ).fetchall()
        waitlist_entries = conn.execute(
            """SELECT id,status,queue_number,service_date,registered_at,called_at
               FROM waitlist_entries WHERE origin_reservation_id=%s AND store_id=%s
               ORDER BY registered_at,id""",
            (reservation_id, store_id),
        ).fetchall()
        linked = []
        for entry in waitlist_entries:
            events = conn.execute(
                """SELECT event_type,from_status,to_status,occurred_at FROM waitlist_events
                   WHERE waitlist_entry_id=%s ORDER BY occurred_at,id""",
                (entry["id"],),
            ).fetchall()
            linked.append({**entry, "events": events})
        return {
            "reservation_id": reservation_id, "store_id": store_id,
            "booked_by_account_id": row["booked_by_account_id"],
            "reservation_status": row["status"],
            "reservation_events": reservation_events, "linked_waitlist_entries": linked,
        }


@router.post("/{reservation_id}/grace-expire", response_model=ReservationState)
def expire_reservation_grace(
    store_id: UUID, reservation_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> ReservationState:
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_reservation(conn, store_id, reservation_id)
        row = expire_confirmed(conn, row, account["id"], now)
        return response(conn, row)


@router.post("/{reservation_id}/admit", response_model=ReservationState)
def admit_reservation(
    store_id: UUID, reservation_id: UUID, request: AdmissionRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> ReservationState:
    # Commit the elapsed grace transition before attempting a new seat. A failed
    # late admission must not restore an expired reservation's blocking seat.
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_reservation(conn, store_id, reservation_id)
        if row["status"] == ReservationStatus.CONFIRMED.value and row["grace_deadline"] is not None and now >= row["grace_deadline"]:
            expire_confirmed(conn, row, account["id"], now)
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_reservation(conn, store_id, reservation_id)
        if row["status"] == ReservationStatus.ADMITTED.value:
            return response(conn, row)
        if row["status"] == ReservationStatus.CONFIRMED.value:
            if now < row["scheduled_start"]:
                raise conflict("RESERVATION_NOT_STARTED")
            if row["grace_deadline"] is None:
                raise conflict("RESERVATION_GRACE_NOT_CONFIGURED")
            if now >= row["grace_deadline"]:
                # The grace deadline may have passed between the two locks.
                raise conflict("RESERVATION_GRACE_ELAPSED_RETRY")
        if row["status"] not in {ReservationStatus.CONFIRMED.value, ReservationStatus.GRACE_EXPIRED.value}:
            raise conflict("RESERVATION_STATE_CONFLICT")
        late = row["status"] == ReservationStatus.GRACE_EXPIRED.value
        if late:
            if request.table_id is None:
                raise conflict("LATE_ADMISSION_TABLE_REQUIRED")
            if not row["occupancy_minutes"]:
                raise conflict("RESERVATION_DURATION_NOT_CONFIGURED")
            end = now + timedelta(minutes=row["occupancy_minutes"])
            if not admission_window_open(conn, store_id, now, end):
                raise conflict("STORE_NOT_OPEN_FOR_ADMISSION")
            plan_id = booking_schedule.published_plan_id(conn, store_id, now)
            plan = booking_storage.load_registered_floor_plan(
                conn, store_id=store_id, floor_plan_id=plan_id,
                starts_at=now, ends_at=end, party_size=row["party_size"],
            )
            if plan is None or not any(t.table_id == request.table_id and t.is_available for t in plan.tables):
                raise conflict("TABLE_UNAVAILABLE")
            decision = reservation_transition(
                ReservationStatus.GRACE_EXPIRED, ReservationStatus.ADMITTED,
                seat_available=True, admission_confirmed=True,
            )
        else:
            allocations = conn.execute(
                """SELECT id,resource_id,starts_at,ends_at FROM seat_allocations
                   WHERE store_id=%s AND reservation_id=%s AND visit_id IS NULL AND is_blocking FOR UPDATE""",
                (store_id, reservation_id),
            ).fetchall()
            if len(allocations) != 1:
                raise conflict("RESERVATION_ALLOCATION_MISSING")
            allocated = allocations[0]
            if not allocated["starts_at"] <= now < allocated["ends_at"]:
                raise conflict("RESERVATION_SEAT_WINDOW_ENDED")
            if request.table_id is not None and request.table_id != allocated["resource_id"]:
                raise conflict("RESERVATION_TABLE_MISMATCH")
            decision = reservation_transition(
                ReservationStatus.CONFIRMED, ReservationStatus.ADMITTED,
                admission_confirmed=True,
            )
        if decision.outcome is not TransitionOutcome.ALLOWED or not decision.create_visit:
            raise conflict("RESERVATION_STATE_CONFLICT")
        customer_id, confirmed_account_id = confirmed_reservation_customer(conn, row)
        visit_id = uuid4()
        conn.execute(
            """INSERT INTO visits(id,store_id,reservation_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,%s,%s,'reservation',%s,'arrived')""",
            (visit_id, store_id, reservation_id, row["party_size"], now),
        )
        if customer_id is not None:
            conn.execute(
                """INSERT INTO visit_customers
                   (id,store_id,visit_id,store_customer_id,party_role,
                    confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
                   VALUES (%s,%s,%s,%s,'primary',%s,%s,%s)""",
                (uuid4(), store_id, visit_id, customer_id, account["id"], confirmed_account_id, now),
            )
        if late:
            conn.execute(
                """INSERT INTO seat_allocations
                   (id,store_id,resource_id,floor_plan_id,reservation_id,visit_id,
                    starts_at,ends_at,occupied_at,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'occupied')""",
                (uuid4(), store_id, request.table_id, plan_id, reservation_id, visit_id, now, end, now),
            )
        else:
            conn.execute(
                "UPDATE seat_allocations SET visit_id=%s, occupied_at=%s, status='occupied' WHERE id=%s",
                (visit_id, now, allocated["id"]),
            )
        conn.execute("UPDATE reservations SET status='admitted' WHERE id=%s AND store_id=%s", (reservation_id, store_id))
        conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at)
               VALUES (%s,%s,%s,'reservation_admitted',%s,'admitted',%s)""",
            (uuid4(), reservation_id, account["id"], row["status"], now),
        )
        return ReservationState(reservation_id=reservation_id, store_id=store_id, status="admitted", visit_id=visit_id)


@router.post("/{reservation_id}/no-show", response_model=ReservationState)
def confirm_reservation_no_show(
    store_id: UUID, reservation_id: UUID, request: NoShowRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> ReservationState:
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(422, detail={"code": "NO_SHOW_REASON_REQUIRED"})
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_reservation(conn, store_id, reservation_id)
        if row["status"] == ReservationStatus.NO_SHOW.value:
            return response(conn, row)
        if row["status"] == ReservationStatus.CONFIRMED.value:
            row = expire_confirmed(conn, row, account["id"], now)
        if row["status"] != ReservationStatus.GRACE_EXPIRED.value or existing_visit(conn, store_id, reservation_id):
            raise conflict("RESERVATION_STATE_CONFLICT")
        decision = reservation_transition(
            ReservationStatus.GRACE_EXPIRED, ReservationStatus.NO_SHOW,
            staff_confirmed_no_show=True,
        )
        if decision.outcome is not TransitionOutcome.ALLOWED:
            raise conflict("RESERVATION_STATE_CONFLICT")
        conn.execute(
            """UPDATE seat_allocations SET status='released', is_blocking=false, released_at=%s
               WHERE store_id=%s AND reservation_id=%s AND visit_id IS NULL AND is_blocking""",
            (now, store_id, reservation_id),
        )
        conn.execute(
            """UPDATE reservations SET status='no_show', no_show_assessed_at=%s
               WHERE id=%s AND store_id=%s""",
            (now, reservation_id, store_id),
        )
        conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,actor_account_id,event_type,from_status,to_status,reason,occurred_at)
               VALUES (%s,%s,%s,'reservation_no_show','grace_expired','no_show',%s,%s)""",
            (uuid4(), reservation_id, account["id"], reason, now),
        )
        return ReservationState(reservation_id=reservation_id, store_id=store_id, status="no_show")
