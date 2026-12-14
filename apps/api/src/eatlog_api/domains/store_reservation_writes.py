"""M04 reservation arrival operations shared by the customer and store records.

The store-wide lock matches customer booking writes. Authorization, state,
allocation, visit and event changes are checked and saved in one transaction.
"""

from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, PositiveInt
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


class CancelReservationRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class ReservationState(BaseModel):
    reservation_id: UUID
    store_id: UUID
    status: str
    visit_id: UUID | None = None


class PhoneReservationRequest(BaseModel):
    request_key: UUID
    contact_name: str = Field(min_length=1, max_length=120)
    contact_phone: str = Field(min_length=5, max_length=40)
    table_id: UUID
    scheduled_start: AwareDatetime
    party_size: PositiveInt


@router.get("/tables")
def list_store_booking_tables(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    with transaction(store_id, account["id"]) as (conn, _):
        return [dict(row) for row in conn.execute(
            """SELECT r.id AS table_id,r.label,r.min_capacity,r.max_capacity
               FROM seating_resources r
               JOIN floor_plan_placements p ON (p.resource_id,p.store_id)=(r.id,r.store_id)
               JOIN floor_plan_versions v ON (v.id,v.store_id)=(p.floor_plan_id,p.store_id)
               WHERE r.store_id=%s AND r.is_active AND r.resource_kind='table'
                 AND v.status='published' AND v.effective_from<=now()
                 AND (v.effective_to IS NULL OR now()<v.effective_to)
               ORDER BY r.label,r.id""", (store_id,),
        ).fetchall()]


@router.get("")
def list_store_reservations(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    """App and phone bookings share one staff-visible queue; visits appear only after admission."""
    with transaction(store_id, account["id"]) as (conn, _):
        rows = conn.execute(
            """SELECT r.id AS reservation_id,r.store_id,r.status,r.party_size,
                      r.scheduled_start,r.scheduled_end,r.reservation_setup_minutes,
                      r.scheduled_start - r.reservation_setup_minutes * interval '1 minute' AS setup_starts_at,
                      r.booked_by_account_id,
                      r.contact_name_snapshot,r.contact_phone_snapshot,
                      r.scheduled_start + p.no_show_grace_minutes * interval '1 minute' AS grace_deadline,
                      a.display_name AS account_name,arrival.early_occupied_at,
                      seat.resource_id AS table_id,
                      resource.label AS table_label,v.id AS visit_id
               FROM reservations r
               JOIN operating_policies p ON (p.id,p.store_id)=(r.policy_id,r.store_id)
               LEFT JOIN accounts a ON a.id=r.booked_by_account_id
               LEFT JOIN pos_arrivals arrival ON (arrival.reservation_id,arrival.store_id)=(r.id,r.store_id)
               LEFT JOIN LATERAL (
                   SELECT resource_id FROM seat_allocations
                   WHERE store_id=r.store_id AND reservation_id=r.id
                   ORDER BY is_blocking DESC,starts_at DESC LIMIT 1
               ) seat ON true
               LEFT JOIN seating_resources resource ON resource.id=seat.resource_id
               LEFT JOIN visits v ON v.store_id=r.store_id AND v.reservation_id=r.id
               WHERE r.store_id=%s AND r.scheduled_start >= now() - interval '7 days'
               ORDER BY r.scheduled_start,r.id LIMIT 200""",
            (store_id,),
        ).fetchall()
        return [dict(row) for row in rows]


@router.post("", status_code=201, response_model=ReservationState)
def create_phone_reservation(
    store_id: UUID, request: PhoneReservationRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> ReservationState:
    """Staff-entered phone booking; its stable request key makes retries safe."""
    if not request.contact_name.strip() or not request.contact_phone.strip():
        raise HTTPException(422, detail={"code": "RESERVATION_CONTACT_REQUIRED"})
    reservation_id = uuid5(NAMESPACE_URL, f"eatlog:phone-reservation:{store_id}:{request.request_key}")
    with transaction(store_id, account["id"]) as (conn, now):
        old = conn.execute(
            """SELECT r.*,sa.resource_id FROM reservations r
               LEFT JOIN seat_allocations sa ON sa.store_id=r.store_id AND sa.reservation_id=r.id
               WHERE r.id=%s AND r.store_id=%s ORDER BY sa.is_blocking DESC LIMIT 1""",
            (reservation_id, store_id),
        ).fetchone()
        if old:
            if (old["contact_name_snapshot"] != request.contact_name.strip()
                    or old["contact_phone_snapshot"] != request.contact_phone.strip()
                    or old["scheduled_start"] != request.scheduled_start
                    or old["party_size"] != request.party_size
                    or old["resource_id"] != request.table_id):
                raise conflict("RESERVATION_REQUEST_KEY_CONFLICT")
            return response(conn, old)
        policy_id = booking_schedule.active_policy_id(conn, store_id)
        policy = conn.execute(
            """SELECT reservation_enabled,occupancy_minutes,no_show_grace_minutes,
                      reservation_setup_minutes
               FROM operating_policies WHERE id=%s AND store_id=%s""", (policy_id, store_id),
        ).fetchone()
        if not policy["reservation_enabled"] or not policy["occupancy_minutes"]:
            raise conflict("RESERVATIONS_UNAVAILABLE")
        if request.scheduled_start <= now:
            raise conflict("RESERVATION_TIME_PASSED")
        end = request.scheduled_start + timedelta(minutes=policy["occupancy_minutes"])
        hold_end = request.scheduled_start + timedelta(
            minutes=max(policy["occupancy_minutes"], policy["no_show_grace_minutes"] or 0),
        )
        hold_start = request.scheduled_start - timedelta(minutes=policy["reservation_setup_minutes"])
        plan_id = booking_schedule.published_plan_id(conn, store_id, request.scheduled_start)
        booking_schedule.validate_reservation_slot(
            conn, store_id, policy_id, plan_id, request.scheduled_start, end,
        )
        plan = booking_storage.load_registered_floor_plan(
            conn, store_id=store_id, floor_plan_id=plan_id,
            starts_at=hold_start, ends_at=hold_end, party_size=request.party_size,
        )
        if plan is None or not any(t.table_id == request.table_id and t.is_available for t in plan.tables):
            raise conflict("TABLE_UNAVAILABLE")
        member_customer_id = matching_phone_membership_customer(
            conn, store_id, request.contact_name, request.contact_phone,
        )
        conn.execute(
            """INSERT INTO reservations
               (id,store_id,recorded_by_account_id,store_customer_id,policy_id,party_size,scheduled_start,
                   scheduled_end,contact_name_snapshot,contact_phone_snapshot,status,
                   reservation_setup_minutes)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'confirmed',%s)""",
            (reservation_id, store_id, account["id"], member_customer_id, policy_id, request.party_size,
             request.scheduled_start, end, request.contact_name.strip(), request.contact_phone.strip(),
             policy["reservation_setup_minutes"]),
        )
        conn.execute(
            """INSERT INTO seat_allocations
               (id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'allocated')""",
            (uuid4(), store_id, request.table_id, plan_id, reservation_id,
             hold_start, hold_end),
        )
        conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (%s,%s,%s,'phone_reservation_created','confirmed',%s)""",
            (uuid4(), reservation_id, account["id"], now),
        )
        booking_storage.register_pos_arrival(conn, store_id, "reservation", request.party_size,
                                             now, reservation_id=reservation_id)
        return ReservationState(reservation_id=reservation_id, store_id=store_id, status="confirmed")


def matching_phone_membership_customer(conn, store_id: UUID, name: str, phone: str) -> UUID | None:
    """Associate a staff phone booking with an existing member of this store only."""
    from eatlog_api.domains import store_memberships

    try:
        normalized = store_memberships.normalized_phone(phone)
    except HTTPException as exc:
        if exc.status_code == 422:
            return None  # Legacy phone bookings can contain non-mobile numbers.
        raise
    if not conn.execute(
        "SELECT 1 FROM store_memberships WHERE store_id=%s AND status='active' LIMIT 1",
        (store_id,),
    ).fetchone():
        return None
    lookup = store_memberships.phone_hash(normalized)
    row = conn.execute(
        """SELECT m.store_customer_id FROM store_memberships m
           JOIN store_customers c ON (c.id,c.store_id)=(m.store_customer_id,m.store_id)
           WHERE m.store_id=%s AND m.phone_lookup_hash=%s AND m.status='active'
             AND c.status='active' AND lower(btrim(c.display_name))=lower(btrim(%s))""",
        (store_id, lookup, name),
    ).fetchone()
    return row["store_customer_id"] if row else None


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


def reservation_pos_call(conn, store_id, reservation_id):
    return conn.execute(
        """SELECT id,call_expires_at FROM pos_arrivals WHERE store_id=%s AND reservation_id=%s
           AND called_at IS NOT NULL AND cancelled_at IS NULL AND visit_id IS NULL""",
        (store_id, reservation_id),
    ).fetchone()


def expire_confirmed(conn, row, actor_id: UUID | None, now: datetime):
    if reservation_pos_call(conn, row["store_id"], row["id"]):
        raise conflict("RESERVATION_POS_CALL_ACTIVE")
    if row["status"] == ReservationStatus.GRACE_EXPIRED.value:
        return row
    if row["status"] not in {ReservationStatus.CONFIRMED.value, ReservationStatus.CALLED.value}:
        raise conflict("RESERVATION_STATE_CONFLICT")
    if row["grace_deadline"] is None:
        raise conflict("RESERVATION_GRACE_NOT_CONFIGURED")
    if now < row["grace_deadline"]:
        raise conflict("RESERVATION_GRACE_NOT_ELAPSED")
    if existing_visit(conn, row["store_id"], row["id"]):
        raise conflict("RESERVATION_ALREADY_ADMITTED")
    decision = reservation_transition(
        ReservationStatus(row["status"]), ReservationStatus.GRACE_EXPIRED, grace_elapsed=True,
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
           VALUES (%s,%s,%s,'reservation_grace_expired',%s,'grace_expired',%s)""",
        (uuid4(), row["id"], actor_id, row["status"], now),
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
            with auth.service_connection() as conn, conn.transaction():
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
        if (row["status"] in {ReservationStatus.CONFIRMED.value, ReservationStatus.CALLED.value} and row["grace_deadline"] is not None
                and now >= row["grace_deadline"] and not reservation_pos_call(conn, store_id, reservation_id)):
            expire_confirmed(conn, row, account["id"], now)
        if (row["status"] in {ReservationStatus.CONFIRMED.value, ReservationStatus.CALLED.value}
                and row["reservation_setup_minutes"] > 0
                and now < row["scheduled_start"] - timedelta(minutes=row["reservation_setup_minutes"])):
            occupied = conn.execute(
                """SELECT 1 FROM seat_allocations own
                   JOIN seating_resources target ON (target.id,target.store_id)=(own.resource_id,own.store_id)
                   JOIN seat_allocations live ON live.store_id=own.store_id AND live.id<>own.id
                   JOIN seating_resources assigned ON (assigned.id,assigned.store_id)=(live.resource_id,live.store_id)
                   WHERE own.store_id=%s AND own.reservation_id=%s AND own.is_blocking
                     AND live.is_blocking AND live.status='occupied'
                     AND (assigned.id=target.id OR assigned.parent_resource_id=target.id
                          OR target.parent_resource_id=assigned.id) LIMIT 1""",
                (store_id, reservation_id),
            ).fetchone()
            if occupied:
                conn.execute(
                    """UPDATE pos_arrivals SET early_occupied_at=coalesce(early_occupied_at,%s)
                       WHERE store_id=%s AND reservation_id=%s""",
                    (now, store_id, reservation_id),
                )
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_reservation(conn, store_id, reservation_id)
        if row["status"] == ReservationStatus.ADMITTED.value:
            return response(conn, row)
        pos_call = reservation_pos_call(conn, store_id, reservation_id)
        if pos_call and now >= pos_call["call_expires_at"]:
            raise conflict("ARRIVAL_CALL_EXPIRED_PENDING")
        if row["status"] in {ReservationStatus.CONFIRMED.value, ReservationStatus.CALLED.value} and not pos_call:
            setup_start = row["scheduled_start"] - timedelta(minutes=row["reservation_setup_minutes"])
            if now < row["scheduled_start"] and row["reservation_setup_minutes"] == 0:
                raise conflict("RESERVATION_NOT_STARTED")
            if now < setup_start and conn.execute(
                """SELECT 1 FROM pos_arrivals WHERE store_id=%s AND reservation_id=%s
                   AND early_occupied_at IS NOT NULL""", (store_id, reservation_id),
            ).fetchone():
                raise conflict("RESERVATION_NOT_STARTED")
            if row["grace_deadline"] is None:
                raise conflict("RESERVATION_GRACE_NOT_CONFIGURED")
            if now >= row["grace_deadline"]:
                # The grace deadline may have passed between the two locks.
                raise conflict("RESERVATION_GRACE_ELAPSED_RETRY")
        if row["status"] not in {ReservationStatus.CONFIRMED.value, ReservationStatus.CALLED.value, ReservationStatus.GRACE_EXPIRED.value}:
            raise conflict("RESERVATION_STATE_CONFLICT")
        late = row["status"] == ReservationStatus.GRACE_EXPIRED.value and not pos_call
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
                """SELECT id,resource_id,floor_plan_id,starts_at,ends_at FROM seat_allocations
                   WHERE store_id=%s AND reservation_id=%s AND visit_id IS NULL AND is_blocking FOR UPDATE""",
                (store_id, reservation_id),
            ).fetchall()
            if len(allocations) != 1:
                raise conflict("RESERVATION_ALLOCATION_MISSING")
            allocated = allocations[0]
            if not now < allocated["ends_at"]:
                raise conflict("RESERVATION_SEAT_WINDOW_ENDED")
            if request.table_id is not None and request.table_id != allocated["resource_id"]:
                raise conflict("RESERVATION_TABLE_MISMATCH")
            # Planned reservation windows do not release a live visit or called party.
            if conn.execute(
                """SELECT 1 FROM seat_allocations a
                   JOIN seating_resources assigned ON assigned.id=a.resource_id
                   JOIN seating_resources target ON target.id=%s
                   WHERE a.store_id=%s AND a.id<>%s AND a.is_blocking
                     AND a.status IN ('called_hold','occupied')
                     AND (assigned.id=target.id OR assigned.parent_resource_id=target.id
                          OR target.parent_resource_id=assigned.id) LIMIT 1""",
                (allocated["resource_id"], store_id, allocated["id"]),
            ).fetchone():
                raise conflict("TABLE_UNAVAILABLE")
            if now < allocated["starts_at"]:
                if not admission_window_open(conn, store_id, now, row["scheduled_end"]):
                    raise conflict("STORE_NOT_OPEN_FOR_ADMISSION")
                plan = booking_storage.load_registered_floor_plan(
                    conn, store_id=store_id, floor_plan_id=allocated["floor_plan_id"],
                    starts_at=now, ends_at=allocated["ends_at"],
                    party_size=row["party_size"], ignore_allocation_id=allocated["id"],
                )
                if plan is None or not any(t.table_id == allocated["resource_id"] and t.is_available for t in plan.tables):
                    raise conflict("TABLE_UNAVAILABLE")
                conn.execute("UPDATE seat_allocations SET starts_at=%s WHERE id=%s", (now, allocated["id"]))
            decision = reservation_transition(
                ReservationStatus(row["status"]), ReservationStatus.ADMITTED,
                admission_confirmed=True, seat_available=True,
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
        conn.execute("UPDATE pos_arrivals SET visit_id=%s WHERE store_id=%s AND reservation_id=%s",
                     (visit_id, store_id, reservation_id))
        conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,actor_account_id,event_type,from_status,to_status,occurred_at)
               VALUES (%s,%s,%s,'reservation_admitted',%s,'admitted',%s)""",
            (uuid4(), reservation_id, account["id"], row["status"], now),
        )
        return ReservationState(reservation_id=reservation_id, store_id=store_id, status="admitted", visit_id=visit_id)


@router.post("/{reservation_id}/cancel", response_model=ReservationState)
def cancel_store_reservation(
    store_id: UUID, reservation_id: UUID, request: CancelReservationRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> ReservationState:
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(422, detail={"code": "CANCELLATION_REASON_REQUIRED"})
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_reservation(conn, store_id, reservation_id)
        if row["status"] == "cancelled":
            return response(conn, row)
        if row["status"] not in {"confirmed", "called", "grace_expired"} or existing_visit(conn, store_id, reservation_id):
            raise conflict("RESERVATION_STATE_CONFLICT")
        conn.execute(
            """UPDATE seat_allocations SET status='released', is_blocking=false, released_at=%s
               WHERE store_id=%s AND reservation_id=%s AND visit_id IS NULL AND is_blocking""",
            (now, store_id, reservation_id),
        )
        conn.execute(
            "UPDATE reservations SET status='cancelled', cancelled_at=%s WHERE id=%s AND store_id=%s",
            (now, reservation_id, store_id),
        )
        conn.execute(
            """INSERT INTO reservation_events
               (id,reservation_id,actor_account_id,event_type,from_status,to_status,reason,occurred_at)
               VALUES (%s,%s,%s,'reservation_cancelled_by_store',%s,'cancelled',%s,%s)""",
            (uuid4(), reservation_id, account["id"], row["status"], reason, now),
        )
        return response(conn, {**row, "status": "cancelled"})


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
        if reservation_pos_call(conn, store_id, reservation_id):
            raise conflict("RESERVATION_POS_CALL_ACTIVE")
        if row["status"] in {ReservationStatus.CONFIRMED.value, ReservationStatus.CALLED.value}:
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
