"""M05 store call, expiry and recovery for an existing waitlist entry."""

from datetime import date, datetime, timedelta
from typing import Annotated
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator
from psycopg import errors

from eatlog_api import auth
from eatlog_api.domains.booking import booking_schedule, booking_storage
from eatlog_api.domains.store_crm_rules import (
    SeatCandidate, TransitionOutcome, WaitingCandidate, WaitlistStatus,
    choose_waiting_candidate, waitlist_transition,
)
from eatlog_api.domains.store_reservation_writes import admission_window_open, conflict, transaction


router = APIRouter(prefix="/stores/{store_id}/waitlist", tags=["store-waitlist"])


class WalkInWaitlistRequest(BaseModel):
    request_key: UUID
    party_size: PositiveInt
    contact_name: str | None = Field(default=None, max_length=120)


class WaitlistEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    party_size: PositiveInt | None = None
    contact_name: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set or ("party_size" in self.model_fields_set and self.party_size is None):
            raise ValueError("At least one valid change is required")
        return self


class StaffCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)


class WaitlistChangeState(BaseModel):
    entry_id: UUID
    store_id: UUID
    status: str
    party_size: int
    contact_snapshot: str | None
    cancelled_at: datetime | None


@router.post("", status_code=201)
def create_walk_in_waitlist(
    store_id: UUID, request: WalkInWaitlistRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    """Register an anonymous on-site party without fabricating an account."""
    entry_id = uuid5(NAMESPACE_URL, f"eatlog:walk-in-waitlist:{store_id}:{request.request_key}")
    with transaction(store_id, account["id"]) as (conn, now):
        old = conn.execute(
            "SELECT id,party_size,contact_snapshot,queue_number,status FROM waitlist_entries WHERE id=%s AND store_id=%s",
            (entry_id, store_id),
        ).fetchone()
        name = request.contact_name.strip() if request.contact_name else None
        if old:
            if old["party_size"] != request.party_size or old["contact_snapshot"] != name:
                raise conflict("WAITLIST_REQUEST_KEY_CONFLICT")
            return dict(old)
        policy_id = booking_schedule.active_policy_id(conn, store_id)
        policy = conn.execute(
            "SELECT waitlist_enabled FROM operating_policies WHERE id=%s AND store_id=%s",
            (policy_id, store_id),
        ).fetchone()
        if not policy["waitlist_enabled"] or not admission_window_open(conn, store_id, now, now + timedelta(microseconds=1)):
            raise conflict("WAITLIST_UNAVAILABLE")
        zone = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"]
        service_date = now.astimezone(ZoneInfo(zone)).date()
        number = conn.execute(
            "SELECT coalesce(max(queue_number),0)+1 AS n FROM waitlist_entries WHERE store_id=%s AND service_date=%s",
            (store_id, service_date),
        ).fetchone()["n"]
        conn.execute(
            """INSERT INTO waitlist_entries
               (id,store_id,policy_id,service_date,queue_number,party_size,contact_snapshot,
                status,is_active,registered_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'waiting',true,%s)""",
            (entry_id, store_id, policy_id, service_date, number, request.party_size, name, now),
        )
        conn.execute(
            """INSERT INTO waitlist_events
               (id,waitlist_entry_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (%s,%s,%s,'walk_in_waitlist_joined','waiting',%s)""",
            (uuid4(), entry_id, account["id"], now),
        )
        booking_storage.register_pos_arrival(conn, store_id, "waitlist", request.party_size,
                                             now, waitlist_entry_id=entry_id)
        return {"id": entry_id, "party_size": request.party_size,
                "contact_snapshot": name, "queue_number": number, "status": "waiting"}


@router.get("")
def list_store_waitlist(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    """The queue includes app and anonymous entries; only admission creates a POS visit."""
    with transaction(store_id, account["id"]) as (conn, _):
        return [dict(row) for row in conn.execute(
            """SELECT w.id AS entry_id,w.status,w.party_size,w.queue_number,
                      w.service_date,w.registered_at,w.called_at,
                      w.called_at + p.waitlist_call_grace_minutes * interval '1 minute' AS call_expires_at,
                      statement_timestamp() AS server_now,
                      coalesce(w.status='called' AND w.called_at + p.waitlist_call_grace_minutes * interval '1 minute' > statement_timestamp(),false) AS can_admit,
                      coalesce(w.status='called' AND w.called_at + p.waitlist_call_grace_minutes * interval '1 minute' <= statement_timestamp(),false) AS can_expire,
                      w.requested_by_account_id,
                      w.contact_snapshot,a.display_name,seat.resource_id AS table_id,
                      resource.label AS table_label,v.id AS visit_id
               FROM waitlist_entries w
               JOIN operating_policies p ON (p.id,p.store_id)=(w.policy_id,w.store_id)
               LEFT JOIN accounts a ON a.id=w.requested_by_account_id
               LEFT JOIN LATERAL (
                   SELECT resource_id FROM seat_allocations
                   WHERE store_id=w.store_id AND waitlist_entry_id=w.id
                   ORDER BY is_blocking DESC,starts_at DESC LIMIT 1
               ) seat ON true
               LEFT JOIN seating_resources resource ON resource.id=seat.resource_id
               LEFT JOIN visits v ON v.store_id=w.store_id AND v.waitlist_entry_id=w.id
               WHERE w.store_id=%s AND w.service_date >= current_date - 1
               ORDER BY w.service_date DESC,w.queue_number,w.id LIMIT 200""",
            (store_id,),
        ).fetchall()]


class CallRequest(BaseModel):
    table_id: UUID


class CallState(BaseModel):
    entry_id: UUID
    store_id: UUID
    status: str
    called_at: datetime | None
    call_expires_at: datetime | None
    table_id: UUID | None


class RecoveryItem(BaseModel):
    entry_id: UUID
    requested_by_account_id: UUID
    display_name: str | None
    service_date: date
    queue_number: int
    party_size: int
    called_at: datetime


class WaitlistAdmission(BaseModel):
    entry_id: UUID
    store_id: UUID
    status: str
    visit_id: UUID
    table_id: UUID


def lock_entry(conn, store_id: UUID, entry_id: UUID):
    row = conn.execute(
        """SELECT w.*, p.waitlist_call_grace_minutes, p.occupancy_minutes
           FROM waitlist_entries w JOIN operating_policies p
             ON (p.id, p.store_id) = (w.policy_id, w.store_id)
           WHERE w.id=%s AND w.store_id=%s FOR UPDATE OF w""",
        (entry_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "WAITLIST_ENTRY_NOT_FOUND"})
    return row


@router.patch("/{entry_id}", response_model=WaitlistChangeState)
def edit_waitlist_entry(
    store_id: UUID, entry_id: UUID, request: WaitlistEditRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> WaitlistChangeState:
    """Correct an uncalled entry without changing its identity or queue order."""
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_entry(conn, store_id, entry_id)
        if row["status"] != "waiting" or not row["is_active"]:
            raise conflict("WAITLIST_EDIT_NOT_ALLOWED")
        if blocking_allocation(conn, store_id, entry_id) is not None:
            raise conflict("WAITLIST_ALLOCATION_ACTIVE")
        if "contact_name" in request.model_fields_set and row["requested_by_account_id"] is not None:
            raise conflict("WAITLIST_APP_IDENTITY_FIXED")
        party_size = request.party_size if "party_size" in request.model_fields_set else row["party_size"]
        contact = (request.contact_name.strip() or None) if request.contact_name else None
        if "contact_name" not in request.model_fields_set:
            contact = row["contact_snapshot"]
        if party_size != row["party_size"] or contact != row["contact_snapshot"]:
            conn.execute(
                "UPDATE waitlist_entries SET party_size=%s,contact_snapshot=%s WHERE id=%s AND store_id=%s",
                (party_size, contact, entry_id, store_id),
            )
            changed = []
            if party_size != row["party_size"]:
                changed.append(f"party_size:{row['party_size']}->{party_size}")
            if contact != row["contact_snapshot"]:
                changed.append("contact_name:changed")
            conn.execute(
                """INSERT INTO waitlist_events
                   (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at,note)
                   VALUES (%s,%s,%s,'waitlist_updated','waiting','waiting',%s,%s)""",
                (uuid4(), entry_id, account["id"], now, ";".join(changed)),
            )
        return WaitlistChangeState(
            entry_id=entry_id, store_id=store_id, status="waiting", party_size=party_size,
            contact_snapshot=contact, cancelled_at=None,
        )


@router.post("/{entry_id}/cancel", response_model=WaitlistChangeState)
def cancel_waitlist_entry(
    store_id: UUID, entry_id: UUID, request: StaffCancelRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> WaitlistChangeState:
    """Staff cancellation releases a called table and records the reason atomically."""
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(422, detail={"code": "WAITLIST_CANCEL_REASON_REQUIRED"})
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_entry(conn, store_id, entry_id)
        if row["status"] == "cancelled":
            return WaitlistChangeState(
                entry_id=entry_id, store_id=store_id, status="cancelled",
                party_size=row["party_size"], contact_snapshot=row["contact_snapshot"],
                cancelled_at=row["cancelled_at"],
            )
        if row["status"] not in {"waiting", "called", "call_expired"}:
            raise conflict("WAITLIST_CANCEL_NOT_ALLOWED")
        if conn.execute(
            "SELECT 1 FROM visits WHERE store_id=%s AND waitlist_entry_id=%s LIMIT 1",
            (store_id, entry_id),
        ).fetchone():
            raise conflict("WAITLIST_ALREADY_ADMITTED")
        allocation = blocking_allocation(conn, store_id, entry_id)
        if row["status"] == "called" and allocation is None:
            raise conflict("WAITLIST_ALLOCATION_MISSING")
        if allocation is not None:
            if allocation["visit_id"] is not None:
                raise conflict("WAITLIST_ALREADY_ADMITTED")
            conn.execute(
                """UPDATE seat_allocations SET status='released',is_blocking=false,released_at=%s
                   WHERE id=%s AND store_id=%s""",
                (now, allocation["id"], store_id),
            )
        conn.execute(
            """UPDATE waitlist_entries SET status='cancelled',is_active=false,cancelled_at=%s
               WHERE id=%s AND store_id=%s""",
            (now, entry_id, store_id),
        )
        conn.execute(
            """INSERT INTO waitlist_events
               (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at,note)
               VALUES (%s,%s,%s,'waitlist_staff_cancelled',%s,'cancelled',%s,%s)""",
            (uuid4(), entry_id, account["id"], row["status"], now, reason),
        )
        return WaitlistChangeState(
            entry_id=entry_id, store_id=store_id, status="cancelled",
            party_size=row["party_size"], contact_snapshot=row["contact_snapshot"],
            cancelled_at=now,
        )


def blocking_allocation(conn, store_id: UUID, entry_id: UUID):
    return conn.execute(
        """SELECT id,resource_id,starts_at,ends_at,visit_id FROM seat_allocations
           WHERE store_id=%s AND waitlist_entry_id=%s AND is_blocking FOR UPDATE""",
        (store_id, entry_id),
    ).fetchone()


def state(row, table_id: UUID | None = None) -> CallState:
    return CallState(
        entry_id=row["id"], store_id=row["store_id"], status=row["status"],
        called_at=row["called_at"],
        call_expires_at=(row["called_at"] + timedelta(minutes=row["waitlist_call_grace_minutes"])
                         if row["called_at"] else None),
        table_id=table_id,
    )


def require_call_policy(row) -> tuple[int, int]:
    grace = row["waitlist_call_grace_minutes"]
    occupancy = row["occupancy_minutes"]
    if grace is None or grace < 0 or occupancy is None or occupancy <= 0:
        raise conflict("WAITLIST_CALL_POLICY_INCOMPLETE")
    return grace, occupancy


def require_waiting_turn(conn, row, table_id: UUID, min_capacity: int, max_capacity: int) -> None:
    queue = conn.execute(
        """SELECT id,registered_at,party_size,queue_number FROM waitlist_entries
           WHERE store_id=%s AND service_date=%s AND status='waiting' AND is_active
           ORDER BY registered_at,queue_number,id""",
        (row["store_id"], row["service_date"]),
    ).fetchall()
    seat = SeatCandidate(str(table_id), min_capacity, max_capacity, True)
    chosen = choose_waiting_candidate(seat, (
        WaitingCandidate(str(item["id"]), item["registered_at"], item["party_size"], True, item["queue_number"])
        for item in queue
    ))
    if chosen is None or chosen.entry_id != str(row["id"]):
        raise conflict("WAITLIST_TURN_NOT_READY")


@router.get("/recovery", response_model=list[RecoveryItem])
def list_recovery(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[RecoveryItem]:
    with transaction(store_id, account["id"]) as (conn, _):
        rows = conn.execute(
            """SELECT w.id AS entry_id,w.requested_by_account_id,a.display_name,
                      w.service_date,w.queue_number,w.party_size,w.called_at
               FROM waitlist_entries w JOIN accounts a ON a.id=w.requested_by_account_id
               WHERE w.store_id=%s AND w.status='call_expired'
               ORDER BY w.called_at DESC,w.id LIMIT 100""",
            (store_id,),
        ).fetchall()
        return [RecoveryItem.model_validate(item) for item in rows]


@router.post("/{entry_id}/call", response_model=CallState)
def call_waitlist_entry(
    store_id: UUID, entry_id: UUID, request: CallRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> CallState:
    try:
        with transaction(store_id, account["id"]) as (conn, now):
            row = lock_entry(conn, store_id, entry_id)
            if row["status"] == WaitlistStatus.CALLED.value:
                grace, _ = require_call_policy(row)
                if row["called_at"] is None or now >= row["called_at"] + timedelta(minutes=grace):
                    raise conflict("WAITLIST_CALL_EXPIRED_PENDING")
                allocation = blocking_allocation(conn, store_id, entry_id)
                if allocation and allocation["resource_id"] == request.table_id:
                    return state(row, request.table_id)
                raise conflict("WAITLIST_ALREADY_CALLED")
            first_call = row["status"] == WaitlistStatus.WAITING.value and row["is_active"]
            if not first_call:
                raise conflict("WAITLIST_STATE_CONFLICT")
            grace, occupancy = require_call_policy(row)
            end = now + timedelta(minutes=max(grace, occupancy))
            if not admission_window_open(conn, store_id, now, end):
                raise conflict("STORE_NOT_OPEN_FOR_CALL")
            if booking_storage.reservation_setup_reached(
                conn, store_id=store_id, table_id=request.table_id, now=now, expected_end=end,
            ):
                raise conflict("TABLE_UNAVAILABLE")
            plan_id = booking_schedule.published_plan_id(conn, store_id, now)
            plan = booking_storage.load_registered_floor_plan(
                conn, store_id=store_id, floor_plan_id=plan_id,
                starts_at=now, ends_at=end, party_size=row["party_size"],
            )
            candidate = next((table for table in plan.tables if table.table_id == request.table_id), None) if plan else None
            if candidate is None or not candidate.is_available:
                raise conflict("TABLE_UNAVAILABLE")
            resource = conn.execute(
                "SELECT min_capacity FROM seating_resources WHERE id=%s AND store_id=%s",
                (request.table_id, store_id),
            ).fetchone()
            require_waiting_turn(conn, row, request.table_id, resource["min_capacity"], candidate.max_capacity)
            decision = waitlist_transition(
                WaitlistStatus.WAITING, WaitlistStatus.CALLED,
                seat_available=True, next_in_queue=True,
            )
            if decision.outcome is not TransitionOutcome.ALLOWED or not decision.reset_call_time:
                raise conflict("WAITLIST_STATE_CONFLICT")
            conn.execute(
                """INSERT INTO seat_allocations
                   (id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,'called_hold')""",
                (uuid4(), store_id, request.table_id, plan_id, entry_id, now, end),
            )
            conn.execute(
                """UPDATE waitlist_entries SET status='called',is_active=true,called_at=%s
                   WHERE id=%s AND store_id=%s""",
                (now, entry_id, store_id),
            )
            conn.execute(
                """UPDATE pos_arrivals SET called_at=%s,call_expires_at=%s
                   WHERE store_id=%s AND waitlist_entry_id=%s""",
                (now, now + timedelta(minutes=grace), store_id, entry_id),
            )
            conn.execute(
                """INSERT INTO waitlist_events
                   (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at)
                   VALUES (%s,%s,%s,%s,%s,'called',%s)""",
                (uuid4(), entry_id, account["id"],
                 "waitlist_called", row["status"], now),
            )
            return state({**row, "status": "called", "called_at": now}, request.table_id)
    except errors.UniqueViolation as exc:
        if exc.diag.constraint_name in {
            "waitlist_one_active_account_per_store_uq", "seat_allocations_one_blocking_waitlist_entry_uq",
        }:
            raise conflict("WAITLIST_ACTIVE_CONFLICT") from exc
        raise


@router.post("/{entry_id}/call-expire", response_model=CallState)
def expire_waitlist_call(
    store_id: UUID, entry_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> CallState:
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_entry(conn, store_id, entry_id)
        if row["status"] == WaitlistStatus.CALL_EXPIRED.value:
            return state(row)
        if row["status"] == WaitlistStatus.CANCELLED.value and conn.execute(
            """SELECT 1 FROM waitlist_events WHERE waitlist_entry_id=%s
               AND event_type='waitlist_call_expired' LIMIT 1""", (entry_id,),
        ).fetchone():
            return state(row)
        if row["status"] != WaitlistStatus.CALLED.value or row["called_at"] is None:
            raise conflict("WAITLIST_STATE_CONFLICT")
        grace, _ = require_call_policy(row)
        decision = waitlist_transition(
            WaitlistStatus.CALLED, WaitlistStatus.CANCELLED,
            grace_elapsed=now >= row["called_at"] + timedelta(minutes=grace),
        )
        if decision.outcome is not TransitionOutcome.ALLOWED or not decision.release_seat:
            raise conflict("WAITLIST_CALL_GRACE_NOT_ELAPSED")
        allocation = blocking_allocation(conn, store_id, entry_id)
        if allocation is None:
            raise conflict("WAITLIST_ALLOCATION_MISSING")
        conn.execute(
            """UPDATE seat_allocations SET status='released',is_blocking=false,released_at=%s
               WHERE id=%s""", (now, allocation["id"]),
        )
        conn.execute(
            """UPDATE waitlist_entries SET status='cancelled',is_active=false,cancelled_at=%s
               WHERE id=%s AND store_id=%s""", (now, entry_id, store_id),
        )
        conn.execute(
            """INSERT INTO waitlist_events
                   (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at,note)
               VALUES (%s,%s,%s,'waitlist_call_expired','called','cancelled',%s,'call_deadline_elapsed')""",
            (uuid4(), entry_id, account["id"], now),
        )
        return state({**row, "status": "cancelled"})


def admitted_account_customer(conn, store_id: UUID, account_id: UUID) -> dict:
    """Reuse or create the store customer for a signed-in waitlist requester."""
    requester = conn.execute(
        "SELECT id,display_name FROM accounts WHERE id=%s AND status='active' FOR SHARE",
        (account_id,),
    ).fetchone()
    if requester is None:
        raise conflict("WAITLIST_CUSTOMER_IDENTITY_CONFLICT")
    customer = conn.execute(
        """SELECT id,current_account_id,status FROM store_customers
           WHERE store_id=%s AND current_account_id=%s FOR UPDATE""",
        (store_id, account_id),
    ).fetchone()
    if customer is not None:
        if customer["status"] != "active":
            raise conflict("WAITLIST_CUSTOMER_IDENTITY_CONFLICT")
        return customer
    customer = {"id": uuid4(), "current_account_id": account_id}
    conn.execute(
        """INSERT INTO store_customers(id,store_id,current_account_id,display_name,status)
           VALUES (%s,%s,%s,%s,'active')""",
        (customer["id"], store_id, account_id, requester["display_name"]),
    )
    return customer


@router.post("/{entry_id}/admit", response_model=WaitlistAdmission)
def admit_waitlist_entry(
    store_id: UUID, entry_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> WaitlistAdmission:
    """Confirm a called party's actual arrival using its existing held table."""
    with transaction(store_id, account["id"]) as (conn, now):
        row = lock_entry(conn, store_id, entry_id)
        if row["status"] == WaitlistStatus.ADMITTED.value:
            visit = conn.execute(
                "SELECT id FROM visits WHERE store_id=%s AND waitlist_entry_id=%s",
                (store_id, entry_id),
            ).fetchone()
            allocation = conn.execute(
                """SELECT resource_id FROM seat_allocations
                   WHERE store_id=%s AND waitlist_entry_id=%s AND visit_id=%s""",
                (store_id, entry_id, visit["id"] if visit else None),
            ).fetchone()
            if visit is None or allocation is None:
                raise conflict("WAITLIST_ADMISSION_INCOMPLETE")
            return WaitlistAdmission(
                entry_id=entry_id, store_id=store_id, status="admitted",
                visit_id=visit["id"], table_id=allocation["resource_id"],
            )
        if row["status"] != WaitlistStatus.CALLED.value or not row["is_active"] or row["called_at"] is None:
            raise conflict("WAITLIST_NOT_CALLED")
        grace, _ = require_call_policy(row)
        if now >= row["called_at"] + timedelta(minutes=grace):
            raise conflict("WAITLIST_CALL_EXPIRED_PENDING")
        allocation = blocking_allocation(conn, store_id, entry_id)
        if allocation is None or allocation["visit_id"] is not None:
            raise conflict("WAITLIST_ALLOCATION_MISSING")
        if not allocation["starts_at"] <= now < allocation["ends_at"]:
            raise conflict("WAITLIST_ALLOCATION_WINDOW_CLOSED")
        decision = waitlist_transition(
            WaitlistStatus.CALLED, WaitlistStatus.ADMITTED, admission_confirmed=True,
        )
        if decision.outcome is not TransitionOutcome.ALLOWED or not decision.create_visit:
            raise conflict("WAITLIST_STATE_CONFLICT")

        # A service account is not itself a store customer. As with reservation
        # admission, staff confirmation of a signed-in requester's arrival creates
        # or reuses that account's customer row for this store. Anonymous entries
        # stay unlinked.
        customer_id = row["store_customer_id"]
        if customer_id is not None:
            customer = conn.execute(
                """SELECT id,current_account_id FROM store_customers
                   WHERE id=%s AND store_id=%s AND status='active' FOR SHARE""",
                (customer_id, store_id),
            ).fetchone()
            if customer is None or (row["requested_by_account_id"] is not None
                                    and customer["current_account_id"] not in (None, row["requested_by_account_id"])):
                raise conflict("WAITLIST_CUSTOMER_IDENTITY_CONFLICT")
        elif row["requested_by_account_id"] is not None:
            customer = admitted_account_customer(conn, store_id, row["requested_by_account_id"])
            customer_id = customer["id"]

        visit_id = uuid4()
        conn.execute(
            """INSERT INTO visits
               (id,store_id,waitlist_entry_id,party_size,entry_channel,arrived_at,status)
               VALUES (%s,%s,%s,%s,'waitlist',%s,'arrived')""",
            (visit_id, store_id, entry_id, row["party_size"], now),
        )
        conn.execute(
            """UPDATE seat_allocations SET visit_id=%s,occupied_at=%s,
                      ends_at='infinity',status='occupied'
               WHERE id=%s AND store_id=%s""",
            (visit_id, now, allocation["id"], store_id),
        )
        if customer_id is not None:
            conn.execute(
                """INSERT INTO visit_customers
                   (id,store_id,visit_id,store_customer_id,party_role,
                    confirmed_by_account_id,account_id_at_confirmation,confirmed_at)
                   VALUES (%s,%s,%s,%s,'primary',%s,%s,%s)""",
                (uuid4(), store_id, visit_id, customer_id, account["id"],
                 customer["current_account_id"] if customer else None, now),
            )
        conn.execute(
            """UPDATE waitlist_entries SET status='admitted',is_active=false,admitted_at=%s
               WHERE id=%s AND store_id=%s""",
            (now, entry_id, store_id),
        )
        conn.execute("UPDATE pos_arrivals SET visit_id=%s WHERE store_id=%s AND waitlist_entry_id=%s",
                     (visit_id, store_id, entry_id))
        conn.execute(
            """UPDATE pos_arrivals SET cancelled_at=%s,cancellation_reason='call_deadline_elapsed'
               WHERE store_id=%s AND waitlist_entry_id=%s""", (now, store_id, entry_id),
        )
        conn.execute(
            """INSERT INTO waitlist_events
               (id,waitlist_entry_id,actor_account_id,event_type,from_status,to_status,occurred_at)
               VALUES (%s,%s,%s,'waitlist_admitted','called','admitted',%s)""",
            (uuid4(), entry_id, account["id"], now),
        )
        conn.execute(
            """INSERT INTO visit_events
               (id,visit_id,actor_account_id,event_type,to_status,occurred_at)
               VALUES (%s,%s,%s,'waitlist_arrived','arrived',%s)""",
            (uuid4(), visit_id, account["id"], now),
        )
        return WaitlistAdmission(
            entry_id=entry_id, store_id=store_id, status="admitted",
            visit_id=visit_id, table_id=allocation["resource_id"],
        )
