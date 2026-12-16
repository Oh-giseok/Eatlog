from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg import Connection, errors
from psycopg.types.json import Jsonb

from ... import auth
from .customer_reservations import ReservationFloorPlan, ReservationRequest, TableSelection
from .customer_waitlist import WaitlistRequest


def pos_business_date(conn, store_id, at):
    from .booking_schedule import operating_windows

    timezone = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"]
    local_day = at.astimezone(ZoneInfo(timezone)).date()
    closes = {}
    for day, _, end, _ in operating_windows(conn, store_id, at):
        closes[day] = max(closes.get(day, end), end)
    for day, end in sorted(closes.items()):
        if at < end:
            return day
    return local_day + timedelta(days=1) if local_day in closes else local_day


def register_pos_arrival(conn, store_id, kind, party_size, at, *, reservation_id=None,
                         waitlist_entry_id=None, visit_id=None, display_name=None, source_key=None):
    day = pos_business_date(conn, store_id, at)
    return conn.execute(
        """INSERT INTO pos_arrivals
           (id,store_id,kind,business_date,receipt_number,kind_number,party_size,registered_at,
            reservation_id,waitlist_entry_id,visit_id,display_name,source_key)
           SELECT %s,%s,%s,%s,coalesce(max(receipt_number),0)+1,
                  coalesce(max(kind_number) FILTER (WHERE kind=%s),0)+1,%s,%s,%s,%s,%s,%s,%s
           FROM pos_arrivals WHERE store_id=%s AND business_date=%s RETURNING *""",
        (uuid4(), store_id, kind, day, kind, party_size, at, reservation_id,
         waitlist_entry_id, visit_id, display_name, source_key, store_id, day),
    ).fetchone()


def load_registered_floor_plan(
    conn: Connection, *, store_id: UUID, floor_plan_id: UUID,
    starts_at: datetime, ends_at: datetime, party_size: int, ignore_allocation_id: UUID | None = None,
    include_elements: bool = False,
) -> ReservationFloorPlan | None:
    """Read a caller-selected public version and check persisted availability for a validated slot."""
    plan = conn.execute(
        """SELECT p.id, p.store_id, p.canvas_width, p.canvas_height,
                  CASE WHEN %s THEN coalesce(p.elements, '[]'::jsonb) ELSE '[]'::jsonb END AS elements
           FROM floor_plan_versions p JOIN stores s ON s.id = p.store_id
           WHERE p.id = %s AND p.store_id = %s AND s.status = 'active'""",
        (include_elements, floor_plan_id, store_id),
    ).fetchone()
    if plan is None:
        return None
    tables = conn.execute(
        """
        SELECT r.id AS table_id, r.label, r.min_capacity, r.max_capacity, p.x, p.y, p.width, p.height,
               p.rotation, p.shape_code,
               (%s BETWEEN r.min_capacity AND r.max_capacity)
               AND NOT EXISTS (
                   SELECT 1 FROM seat_allocations a JOIN seating_resources t ON t.id = a.resource_id
                   WHERE a.store_id = r.store_id AND a.is_blocking
                     AND a.id IS DISTINCT FROM %s::uuid
                     AND a.starts_at < %s
                     AND (a.ends_at > %s OR a.status IN ('called_hold','occupied'))
                     AND (t.id = r.id OR t.parent_resource_id = r.id OR r.parent_resource_id = t.id)
               ) AND NOT EXISTS (
                   SELECT 1 FROM seating_blocks b LEFT JOIN seating_resources t ON t.id = b.resource_id
                   WHERE b.store_id = r.store_id AND b.starts_at < %s AND b.ends_at > %s
                     AND (b.resource_id IS NULL OR t.id = r.id OR t.parent_resource_id = r.id
                          OR r.parent_resource_id = t.id)
               ) AS is_available
        FROM floor_plan_placements p
        JOIN seating_resources r ON (r.id, r.store_id) = (p.resource_id, p.store_id)
        WHERE p.store_id = %s AND p.floor_plan_id = %s AND r.is_active AND r.resource_kind = 'table'
        ORDER BY r.label, r.id
        """,
        (party_size, ignore_allocation_id, ends_at, starts_at, ends_at, starts_at, store_id, floor_plan_id),
    ).fetchall()
    return ReservationFloorPlan.model_validate({**plan, "tables": tables})


def reservation_setup_reached(
    conn: Connection, *, store_id: UUID, table_id: UUID, now: datetime, expected_end: datetime,
) -> bool:
    """Block new guests when their expected stay reaches a confirmed booking's setup window."""
    return conn.execute(
        """SELECT 1 FROM seat_allocations a
           JOIN reservations booking ON (booking.id,booking.store_id)=(a.reservation_id,a.store_id)
           JOIN seating_resources assigned ON (assigned.id,assigned.store_id)=(a.resource_id,a.store_id)
           JOIN seating_resources target ON target.id=%s AND target.store_id=%s
           WHERE a.store_id=%s AND a.is_blocking AND booking.status IN ('confirmed','called')
             AND a.ends_at>%s
             AND (assigned.id=target.id OR assigned.parent_resource_id=target.id
                  OR target.parent_resource_id=assigned.id)
             AND booking.scheduled_start - booking.reservation_setup_minutes * interval '1 minute' <= %s
           LIMIT 1""",
        (table_id, store_id, store_id, now, expected_end),
    ).fetchone() is not None


@contextmanager
def customer_booking_transaction(store_id: UUID) -> Iterator[Connection]:
    """Use the migration's store lock before reading or updating booking rows."""
    try:
        with auth.service_connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (store_id,))
            yield conn
    except errors.ExclusionViolation as exc:
        raise HTTPException(409, detail="Table unavailable") from exc
    except errors.UniqueViolation as exc:
        if exc.diag.constraint_name != "waitlist_one_active_account_per_store_uq":
            raise
        raise HTTPException(409, detail="Active waitlist entry already exists") from exc


def load_application_policy(conn: Connection, store_id: UUID, policy_id: UUID):
    policy = conn.execute(
        """SELECT p.reservation_enabled, p.waitlist_enabled, p.occupancy_minutes,
                  p.reservation_setup_minutes,
                  p.no_show_grace_minutes,
                  t.requested_at
           FROM operating_policies p JOIN stores s ON s.id = p.store_id
           CROSS JOIN (SELECT statement_timestamp() AS requested_at) t
           WHERE p.id = %s AND p.store_id = %s AND s.status = 'active' AND s.is_published
             AND p.effective_from <= t.requested_at
             AND (p.effective_to IS NULL OR t.requested_at < p.effective_to)
           FOR SHARE OF p, s""",
        (policy_id, store_id),
    ).fetchone()
    if policy is None:
        raise HTTPException(409, detail="Booking policy unavailable")
    return policy


def reservation_mode(conn, store_id, demo_only, existing=None):
    row = conn.execute(
        "SELECT is_demo_store(%s) AS demo, statement_timestamp() AS at", (store_id,),
    ).fetchone()
    if demo_only is not None and row["demo"] != demo_only:
        raise HTTPException(409, detail={"code": "RESERVATION_STORE_TYPE_MISMATCH"})
    if row["demo"] and existing and existing["scheduled_start"] <= row["at"]:
        raise HTTPException(409, detail={"code": "DEMO_RESERVATION_STARTED"})
    return row["demo"]


def store_reservation_application(
    *, account_id: UUID, request: ReservationRequest, policy_id: UUID, floor_plan_id: UUID,
    demo_only: bool | None = None, confirmed_status: str, allocation_status: str, event_type: str,
    validate_slot: Callable[[Connection, ReservationRequest, datetime], None],
) -> UUID:
    """Persist a confirmed reservation after the supplied slot validator accepts it under the store lock."""
    with customer_booking_transaction(request.store_id) as conn:
        demo = reservation_mode(conn, request.store_id, demo_only)
        policy = load_application_policy(conn, request.store_id, policy_id)
        if request.scheduled_start <= policy["requested_at"]:
            raise HTTPException(409, detail="Reservation time has passed")
        if not policy["reservation_enabled"] or policy["occupancy_minutes"] is None:
            raise HTTPException(409, detail="Reservations unavailable")
        ends_at = request.scheduled_start + timedelta(minutes=policy["occupancy_minutes"])
        allocation_end = request.scheduled_start + timedelta(
            minutes=max(policy["occupancy_minutes"], policy["no_show_grace_minutes"] or 0),
        )
        allocation_start = request.scheduled_start - timedelta(minutes=policy["reservation_setup_minutes"])
        validate_slot(conn, request, ends_at)
        plan = load_registered_floor_plan(
            conn, store_id=request.store_id, floor_plan_id=floor_plan_id,
            starts_at=allocation_start, ends_at=allocation_end, party_size=request.party_size,
        )
        if plan is None or not any(t.table_id == request.table_id and t.is_available for t in plan.tables):
            raise HTTPException(409, detail="Table unavailable")

        reservation_id = uuid4()
        conn.execute(
            """INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,
                   scheduled_start,scheduled_end,status,reservation_setup_minutes)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (reservation_id, request.store_id, account_id, policy_id, request.party_size,
             request.scheduled_start, ends_at, confirmed_status, policy["reservation_setup_minutes"]),
        )
        conn.execute(
            """INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,
                   starts_at,ends_at,status) VALUES (gen_random_uuid(),%s,%s,%s,%s,%s,%s,%s)""",
            (request.store_id, request.table_id, floor_plan_id, reservation_id,
             allocation_start, allocation_end, allocation_status),
        )
        conn.execute(
            """INSERT INTO reservation_events(id,reservation_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (gen_random_uuid(),%s,%s,%s,%s,%s)""",
            (reservation_id, account_id, event_type, confirmed_status, policy["requested_at"]),
        )
        if not demo:
            register_pos_arrival(conn, request.store_id, "reservation", request.party_size,
                                 policy["requested_at"], reservation_id=reservation_id)
    return reservation_id


def store_waitlist_application(
    *, account_id: UUID, request: WaitlistRequest, policy_id: UUID,
    waiting_status: str, event_type: str,
    eligible_service_date: Callable[[Connection, WaitlistRequest, datetime], date | None],
) -> UUID:
    """Persist an active entry only when the caller confirms eligibility and the operating day under the lock."""
    with customer_booking_transaction(request.store_id) as conn:
        policy = load_application_policy(conn, request.store_id, policy_id)
        if not policy["waitlist_enabled"]:
            raise HTTPException(409, detail="Waitlist unavailable")
        requested_at = policy["requested_at"]
        service_date = eligible_service_date(conn, request, requested_at)
        if service_date is None:
            raise HTTPException(409, detail="Waitlist entry is not eligible")

        if request.origin_reservation_id is not None:
            origin = conn.execute(
                """SELECT id,status FROM reservations
                   WHERE id=%s AND store_id=%s AND booked_by_account_id=%s FOR UPDATE""",
                (request.origin_reservation_id, request.store_id, account_id),
            ).fetchone()
            if origin is None or origin["status"] != "grace_expired":
                raise HTTPException(409, detail={"code": "REWAIT_ORIGIN_NOT_ELIGIBLE"})

        entry_id = uuid4()
        conn.execute(
            """INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,origin_reservation_id,
                   service_date,queue_number,party_size,status,registered_at)
               SELECT %s,%s,%s,%s,%s,%s,coalesce(max(queue_number),0)+1,%s,%s,%s
               FROM waitlist_entries WHERE store_id = %s AND service_date = %s""",
            (entry_id, request.store_id, account_id, policy_id, request.origin_reservation_id,
             service_date, request.party_size,
             waiting_status, requested_at, request.store_id, service_date),
        )
        conn.execute(
            """INSERT INTO waitlist_events(id,waitlist_entry_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (gen_random_uuid(),%s,%s,%s,%s,%s)""",
            (entry_id, account_id, event_type, waiting_status, requested_at),
        )
        register_pos_arrival(conn, request.store_id, "waitlist", request.party_size,
                             requested_at, waitlist_entry_id=entry_id)
    return entry_id


def lock_owned_reservation(conn: Connection, store_id: UUID, account_id: UUID, reservation_id: UUID):
    return conn.execute(
        """SELECT r.*, EXISTS (SELECT 1 FROM visits v WHERE (v.reservation_id, v.store_id) = (r.id, r.store_id)) AS admitted
           FROM reservations r WHERE r.id = %s AND r.store_id = %s AND r.booked_by_account_id = %s
           FOR UPDATE OF r""",
        (reservation_id, store_id, account_id),
    ).fetchone()


def lock_owned_waitlist_entry(conn: Connection, store_id: UUID, account_id: UUID, entry_id: UUID):
    return conn.execute(
        """SELECT w.*, EXISTS (SELECT 1 FROM visits v WHERE (v.waitlist_entry_id, v.store_id) = (w.id, w.store_id)) AS admitted
           FROM waitlist_entries w WHERE w.id = %s AND w.store_id = %s AND w.requested_by_account_id = %s
           FOR UPDATE OF w""",
        (entry_id, store_id, account_id),
    ).fetchone()


def store_reservation_change(
    *, store_id: UUID, account_id: UUID, reservation_id: UUID, floor_plan_id: UUID,
    demo_only: bool | None = None, selection: TableSelection, allowed_statuses: frozenset[str], released_status: str, event_type: str,
    validate_slot: Callable[[Connection, TableSelection, datetime], None] | None = None,
) -> None:
    """Replace a blocking reservation allocation using a caller-validated plan and slot."""
    with customer_booking_transaction(store_id) as conn:
        reservation = lock_owned_reservation(conn, store_id, account_id, reservation_id)
        if reservation is None:
            raise HTTPException(404, detail="Reservation not found")
        reservation_mode(conn, store_id, demo_only, reservation)
        if (reservation["admitted"] or reservation["no_show_assessed_at"] is not None
                or reservation["cancelled_at"] is not None or reservation["status"] not in allowed_statuses):
            raise HTTPException(409, detail="Reservation cannot be changed")
        allocations = conn.execute(
            """SELECT id, resource_id, floor_plan_id, status FROM seat_allocations
               WHERE reservation_id = %s AND store_id = %s AND is_blocking AND visit_id IS NULL FOR UPDATE""",
            (reservation_id, store_id),
        ).fetchall()
        if len(allocations) != 1:
            raise HTTPException(409, detail="Reservation allocation unavailable")
        previous = allocations[0]
        if previous["status"] == "called_hold":
            raise HTTPException(409, detail={"code": "RESERVATION_POS_CALL_ACTIVE"})
        if (previous["resource_id"] == selection.table_id and previous["floor_plan_id"] == floor_plan_id
                and reservation["scheduled_start"] == selection.scheduled_start
                and reservation["party_size"] == selection.party_size):
            return
        if selection.scheduled_start <= conn.execute("SELECT statement_timestamp() AS at").fetchone()["at"]:
            raise HTTPException(409, detail="Reservation time has passed")
        ends_at = selection.scheduled_start + (reservation["scheduled_end"] - reservation["scheduled_start"])
        policy = conn.execute(
            "SELECT no_show_grace_minutes FROM operating_policies WHERE id=%s AND store_id=%s",
            (reservation["policy_id"], store_id),
        ).fetchone()
        allocation_end = max(
            ends_at,
            selection.scheduled_start + timedelta(minutes=policy["no_show_grace_minutes"] or 0),
        )
        if validate_slot is not None:
            validate_slot(conn, selection, ends_at)
        conn.execute(
            "UPDATE seat_allocations SET status = %s, is_blocking = false, released_at = now() WHERE id = %s",
            (released_status, previous["id"]),
        )
        plan = load_registered_floor_plan(
            conn, store_id=store_id, floor_plan_id=floor_plan_id, starts_at=selection.scheduled_start,
            ends_at=allocation_end, party_size=selection.party_size,
        )
        if plan is None or not any(t.table_id == selection.table_id and t.is_available for t in plan.tables):
            raise HTTPException(409, detail="Table unavailable")
        conn.execute(
            """INSERT INTO seat_allocations
                   (id, store_id, resource_id, floor_plan_id, reservation_id, starts_at, ends_at, status)
               VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s, %s)""",
            (store_id, selection.table_id, floor_plan_id, reservation_id,
             selection.scheduled_start, allocation_end, previous["status"]),
        )
        conn.execute(
            """UPDATE reservations SET scheduled_start = %s, scheduled_end = %s, party_size = %s
               WHERE id = %s AND store_id = %s""",
            (selection.scheduled_start, ends_at, selection.party_size, reservation_id, store_id),
        )
        changed_fields = {
            "from": {"table_id": str(previous["resource_id"]),
                     "scheduled_start": reservation["scheduled_start"].isoformat(),
                     "party_size": reservation["party_size"]},
            "to": selection.model_dump(mode="json"),
        }
        conn.execute(
            """INSERT INTO reservation_events
                   (id, reservation_id, actor_account_id, event_type, from_status, to_status, changed_fields, occurred_at)
               VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s, now())""",
            (reservation_id, account_id, event_type, reservation["status"], reservation["status"], Jsonb(changed_fields)),
        )


def store_reservation_cancellation(
    *, store_id: UUID, account_id: UUID, reservation_id: UUID,
    allowed_statuses: frozenset[str], cancelled_status: str,
    released_status: str, event_type: str, demo_only: bool | None = None,
) -> None:
    """Save a cancellation and release its blocking allocations atomically."""
    with customer_booking_transaction(store_id) as conn:
        reservation = lock_owned_reservation(conn, store_id, account_id, reservation_id)
        if reservation is None:
            raise HTTPException(404, detail="Reservation not found")
        if reservation["cancelled_at"] is not None and reservation["status"] == cancelled_status:
            return
        reservation_mode(conn, store_id, demo_only, reservation)
        if (reservation["admitted"] or reservation["no_show_assessed_at"] is not None
                or reservation["cancelled_at"] is not None or reservation["status"] not in allowed_statuses):
            raise HTTPException(409, detail="Reservation cannot be cancelled")
        conn.execute(
            """UPDATE seat_allocations SET status = %s, is_blocking = false, released_at = now()
               WHERE store_id = %s AND reservation_id = %s AND is_blocking AND visit_id IS NULL""",
            (released_status, store_id, reservation_id),
        )
        conn.execute(
            """WITH cancelled AS (
                   UPDATE reservations SET status = %s, cancelled_at = now()
                   WHERE id = %s AND store_id = %s RETURNING cancelled_at
               )
               INSERT INTO reservation_events
                   (id, reservation_id, actor_account_id, event_type, from_status, to_status, occurred_at)
               SELECT gen_random_uuid(), %s, %s, %s, %s, %s, cancelled_at FROM cancelled""",
            (cancelled_status, reservation_id, store_id, reservation_id,
             account_id, event_type, reservation["status"], cancelled_status),
        )


def store_waitlist_cancellation(
    *, store_id: UUID, account_id: UUID, entry_id: UUID,
    allowed_statuses: frozenset[str], cancelled_status: str, event_type: str,
) -> None:
    """Apply a cancellation using caller-supplied shared status and event codes."""
    with customer_booking_transaction(store_id) as conn:
        entry = lock_owned_waitlist_entry(conn, store_id, account_id, entry_id)
        if entry is None:
            raise HTTPException(404, detail="Waitlist entry not found")
        if entry["cancelled_at"] is not None and entry["status"] == cancelled_status:
            return
        if (entry["admitted"] or entry["admitted_at"] is not None
                or entry["cancelled_at"] is not None or entry["status"] not in allowed_statuses):
            raise HTTPException(409, detail="Waitlist entry cannot be cancelled")
        conn.execute(
            """UPDATE seat_allocations SET status='released',is_blocking=false,released_at=now()
               WHERE store_id=%s AND waitlist_entry_id=%s AND visit_id IS NULL AND is_blocking""",
            (store_id, entry_id),
        )
        conn.execute(
            """WITH cancelled AS (
                   UPDATE waitlist_entries SET status = %s, cancelled_at = now(), is_active = false
                   WHERE id = %s AND store_id = %s RETURNING cancelled_at
               )
               INSERT INTO waitlist_events
                   (id, waitlist_entry_id, actor_account_id, event_type, from_status, to_status, occurred_at)
               SELECT gen_random_uuid(), %s, %s, %s, %s, %s, cancelled_at FROM cancelled""",
            (cancelled_status, entry_id, store_id, entry_id, account_id, event_type, entry["status"], cancelled_status),
        )
