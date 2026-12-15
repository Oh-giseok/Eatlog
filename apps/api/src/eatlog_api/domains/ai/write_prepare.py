from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

from ... import auth
from ..booking import booking_schedule as schedule
from ..booking import booking_storage as storage
from .sessions import load_session
from .write_schemas import validate_write_request


def reject(code: str, status: int = 409):
    raise HTTPException(status, detail={"code": code})


def prepare_customer_write(account_id: UUID, session_id: UUID, arguments: dict) -> dict:
    with auth.service_connection() as conn:
        session = load_session(conn, session_id, account_id)
        if session["mode"] != "customer" or session["store_id"] is not None:
            reject("AI_WRITE_MODE_DENIED", 403)
        proposal = validate_write_request("customer", arguments)
        account = conn.execute(
            "SELECT display_name FROM accounts WHERE id=%s AND status='active'",
            (account_id,),
        ).fetchone()
        if not account:
            reject("AI_ACCOUNT_INACTIVE", 403)
        if not account["display_name"] or not account["display_name"].strip():
            reject("AI_CUSTOMER_NAME_REQUIRED")
        if proposal.action in {"change_reservation", "cancel_reservation"}:
            return prepare_existing_reservation(conn, account_id, account["display_name"], proposal)
        if proposal.action == "cancel_waitlist":
            return prepare_waitlist_cancellation(conn, account_id, account["display_name"], proposal)
        request = proposal.request
        store = conn.execute(
            "SELECT name FROM stores WHERE id=%s AND status='active' AND is_published",
            (request.store_id,),
        ).fetchone()
        if not store:
            reject("AI_PUBLIC_STORE_NOT_FOUND", 404)
        policy_id = schedule.active_policy_id(conn, request.store_id)
        policy = storage.load_application_policy(conn, request.store_id, policy_id)
        details = {
            "customer_name": account["display_name"],
            "store_name": store["name"],
            "party_size": request.party_size,
        }
        if proposal.action == "create_reservation":
            if not policy["reservation_enabled"] or policy["occupancy_minutes"] is None:
                reject("AI_RESERVATION_UNAVAILABLE")
            if request.scheduled_start <= policy["requested_at"]:
                reject("AI_RESERVATION_TIME_PASSED")
            end = request.scheduled_start + timedelta(minutes=policy["occupancy_minutes"])
            allocation_end = request.scheduled_start + timedelta(minutes=max(
                policy["occupancy_minutes"], policy["no_show_grace_minutes"] or 0,
            ))
            plan_id = schedule.published_plan_id(conn, request.store_id, request.scheduled_start)
            schedule.validate_reservation_slot(conn, request.store_id, policy_id, plan_id, request.scheduled_start, end)
            plan = storage.load_registered_floor_plan(
                conn, store_id=request.store_id, floor_plan_id=plan_id,
                starts_at=request.scheduled_start - timedelta(minutes=policy.get("reservation_setup_minutes", 0)),
                ends_at=allocation_end, party_size=request.party_size,
            )
            table = next((item for item in plan.tables if item.table_id == request.table_id and item.is_available), None) if plan else None
            if table is None:
                reject("AI_TABLE_UNAVAILABLE")
            details.update(scheduled_start=request.scheduled_start, scheduled_end=end, table_label=table.label)
            title = "예약 내용을 확인해 주세요."
        else:
            if not policy["waitlist_enabled"]:
                reject("AI_WAITLIST_UNAVAILABLE")
            if conn.execute(
                "SELECT 1 FROM waitlist_entries WHERE store_id=%s AND requested_by_account_id=%s AND is_active LIMIT 1",
                (request.store_id, account_id),
            ).fetchone():
                reject("AI_WAITLIST_ALREADY_ACTIVE")
            if request.origin_reservation_id is not None:
                origin = conn.execute(
                    "SELECT status FROM reservations WHERE id=%s AND store_id=%s AND booked_by_account_id=%s",
                    (request.origin_reservation_id, request.store_id, account_id),
                ).fetchone()
                if not origin or origin["status"] != "grace_expired":
                    reject("REWAIT_ORIGIN_NOT_ELIGIBLE")
            service_date = schedule.eligible_waitlist_day(conn, request, policy["requested_at"])
            if service_date is None:
                reject("AI_WAITLIST_NOT_ELIGIBLE")
            details["service_date"] = service_date
            title = "웨이팅 신청 내용을 확인해 주세요."
        return jsonable_encoder({
            "action": proposal.action,
            "title": title,
            "after": details,
            "availability_is_snapshot": True,
            "confirmation_id": None,
            "execution_available": False,
        })


def existing_preview(action, title, before, after):
    return jsonable_encoder({
        "action": action,
        "title": title,
        "before": before,
        "after": after,
        "availability_is_snapshot": True,
        "confirmation_id": None,
        "execution_available": False,
    })


def prepare_existing_reservation(conn, account_id, customer_name, proposal):
    row = conn.execute(
        """SELECT r.id, r.store_id, s.name AS store_name, r.policy_id, r.status,
                  r.party_size, r.scheduled_start, r.scheduled_end,
                  r.cancelled_at, r.no_show_assessed_at,
                  EXISTS (SELECT 1 FROM visits v WHERE v.reservation_id=r.id AND v.store_id=r.store_id) AS admitted
           FROM reservations r JOIN stores s ON s.id=r.store_id
           WHERE r.id=%s AND r.booked_by_account_id=%s""",
        (proposal.reservation_id, account_id),
    ).fetchone()
    if not row:
        reject("AI_RESERVATION_NOT_FOUND", 404)
    changing = proposal.action == "change_reservation"
    allowed = {"confirmed"} if changing else {"confirmed", "called", "grace_expired"}
    if row["status"] not in allowed or row["admitted"] or row["cancelled_at"] is not None or row["no_show_assessed_at"] is not None:
        reject("AI_RESERVATION_STATE_CONFLICT")
    allocations = conn.execute(
        """SELECT a.id, a.resource_id, a.floor_plan_id, t.label
           FROM seat_allocations a JOIN seating_resources t ON t.id=a.resource_id AND t.store_id=a.store_id
           WHERE a.reservation_id=%s AND a.store_id=%s AND a.is_blocking AND a.visit_id IS NULL""",
        (row["id"], row["store_id"]),
    ).fetchall()
    if changing and len(allocations) != 1:
        reject("AI_RESERVATION_ALLOCATION_UNAVAILABLE")
    previous = allocations[0] if len(allocations) == 1 else None
    if previous is None:
        previous = conn.execute(
            """SELECT a.id, a.resource_id, a.floor_plan_id, t.label
               FROM seat_allocations a JOIN seating_resources t ON t.id=a.resource_id AND t.store_id=a.store_id
               WHERE a.reservation_id=%s AND a.store_id=%s AND a.visit_id IS NULL
                 AND a.starts_at=%s ORDER BY a.released_at DESC NULLS LAST, a.id LIMIT 1""",
            (row["id"], row["store_id"], row["scheduled_start"]),
        ).fetchone()
    before = {"customer_name": customer_name, "store_name": row["store_name"],
              "reservation_id": row["id"], "party_size": row["party_size"],
              "scheduled_start": row["scheduled_start"], "scheduled_end": row["scheduled_end"],
              "status": row["status"], "table_label": previous["label"] if previous else None}
    if not changing:
        return existing_preview(proposal.action, "예약 취소 내용을 확인해 주세요.", before, {**before, "status": "cancelled"})
    selection = proposal.selection
    plan_id = schedule.published_plan_id(conn, row["store_id"], selection.scheduled_start)
    if (previous["resource_id"] == selection.table_id and previous["floor_plan_id"] == plan_id
            and row["scheduled_start"] == selection.scheduled_start and row["party_size"] == selection.party_size):
        reject("AI_RESERVATION_UNCHANGED")
    policy = conn.execute(
        """SELECT no_show_grace_minutes, statement_timestamp() AS requested_at
           FROM operating_policies WHERE id=%s AND store_id=%s""",
        (row["policy_id"], row["store_id"]),
    ).fetchone()
    if policy is None:
        reject("AI_RESERVATION_POLICY_UNAVAILABLE")
    if selection.scheduled_start <= policy["requested_at"]:
        reject("AI_RESERVATION_TIME_PASSED")
    end = selection.scheduled_start + (row["scheduled_end"] - row["scheduled_start"])
    allocation_end = max(end, selection.scheduled_start + timedelta(minutes=policy["no_show_grace_minutes"] or 0))
    schedule.validate_reservation_slot(conn, row["store_id"], row["policy_id"], plan_id, selection.scheduled_start, end)
    table = available_change_table(conn, row["store_id"], plan_id, selection, allocation_end, previous["id"])
    if not table:
        reject("AI_TABLE_UNAVAILABLE")
    after = {**before, "party_size": selection.party_size, "scheduled_start": selection.scheduled_start,
             "scheduled_end": end, "table_label": table["label"]}
    return existing_preview(proposal.action, "예약 변경 내용을 확인해 주세요.", before, after)


def available_change_table(conn, store_id, plan_id, selection, allocation_end, previous_id):
    return conn.execute(
        """SELECT r.label FROM floor_plan_placements p
           JOIN seating_resources r ON r.id=p.resource_id AND r.store_id=p.store_id
           JOIN floor_plan_versions f ON f.id=p.floor_plan_id AND f.store_id=p.store_id
           JOIN stores s ON s.id=p.store_id
           WHERE p.store_id=%s AND p.floor_plan_id=%s AND r.id=%s
             AND s.status='active' AND r.is_active AND r.resource_kind='table'
             AND %s BETWEEN r.min_capacity AND r.max_capacity
             AND NOT EXISTS (
                 SELECT 1 FROM seat_allocations a JOIN seating_resources t ON t.id=a.resource_id
                 WHERE a.store_id=r.store_id AND a.is_blocking AND a.id<>%s
                   AND a.starts_at<%s AND a.ends_at>%s
                   AND (t.id=r.id OR t.parent_resource_id=r.id OR r.parent_resource_id=t.id)
             ) AND NOT EXISTS (
                 SELECT 1 FROM seating_blocks b LEFT JOIN seating_resources t ON t.id=b.resource_id
                 WHERE b.store_id=r.store_id AND b.starts_at<%s AND b.ends_at>%s
                   AND (b.resource_id IS NULL OR t.id=r.id OR t.parent_resource_id=r.id OR r.parent_resource_id=t.id)
             )""",
        (store_id, plan_id, selection.table_id, selection.party_size, previous_id,
         allocation_end, selection.scheduled_start, allocation_end, selection.scheduled_start),
    ).fetchone()


def prepare_waitlist_cancellation(conn, account_id, customer_name, proposal):
    row = conn.execute(
        """SELECT w.id, w.store_id, s.name AS store_name, w.status, w.party_size,
                  w.queue_number, w.registered_at, w.called_at, w.admitted_at, w.cancelled_at,
                  EXISTS (SELECT 1 FROM visits v WHERE v.waitlist_entry_id=w.id AND v.store_id=w.store_id) AS admitted
           FROM waitlist_entries w JOIN stores s ON s.id=w.store_id
           WHERE w.id=%s AND w.requested_by_account_id=%s""",
        (proposal.entry_id, account_id),
    ).fetchone()
    if not row:
        reject("AI_WAITLIST_NOT_FOUND", 404)
    if row["status"] not in {"waiting", "called", "call_expired"} or row["admitted"] or row["admitted_at"] is not None or row["cancelled_at"] is not None:
        reject("AI_WAITLIST_STATE_CONFLICT")
    before = {"customer_name": customer_name, "store_name": row["store_name"],
              "entry_id": row["id"], "party_size": row["party_size"], "queue_number": row["queue_number"],
              "registered_at": row["registered_at"], "called_at": row["called_at"], "status": row["status"]}
    return existing_preview(proposal.action, "웨이팅 취소 내용을 확인해 주세요.", before, {**before, "status": "cancelled"})


def prepare_merchant_write(account_id: UUID, session_id: UUID, arguments: dict) -> dict:
    from ..store_reservation_writes import authorize_manager

    with auth.service_connection() as conn:
        session = load_session(conn, session_id, account_id)
        if session['mode'] != 'merchant' or session['store_id'] is None:
            reject('AI_WRITE_MODE_DENIED', 403)
        from . import merchant_settings, merchant_records
        if arguments.get("action") in merchant_records.ACTIONS:
            return merchant_records.prepare(conn,session["store_id"],account_id,arguments)
        if arguments.get("action") in merchant_settings.MESSAGES:
            return merchant_settings.prepare(conn, session["store_id"], account_id, arguments, session_id)[0]
        proposal = validate_write_request('merchant', arguments)
        store_id = session['store_id']
        authorize_manager(conn, account_id, store_id)
        context = conn.execute(
            'SELECT name, statement_timestamp() AS now FROM stores WHERE id=%s',
            (store_id,),
        ).fetchone()
        if not context:
            reject('AI_STORE_NOT_FOUND', 404)
        if proposal.action in ('admit_reservation', 'staff_cancel_reservation'):
            return prepare_merchant_reservation(conn, store_id, context, proposal)
        return prepare_merchant_waitlist(conn, store_id, context, proposal)


def merchant_table(conn, store_id, table_id, party_size, now, end):
    from ..store_reservation_writes import admission_window_open

    if not admission_window_open(conn, store_id, now, end):
        reject('STORE_NOT_OPEN_FOR_CALL')
    if storage.reservation_setup_reached(
        conn, store_id=store_id, table_id=table_id, now=now, expected_end=end,
    ):
        reject('TABLE_UNAVAILABLE')
    plan_id = schedule.published_plan_id(conn, store_id, now)
    plan = storage.load_registered_floor_plan(
        conn, store_id=store_id, floor_plan_id=plan_id,
        starts_at=now, ends_at=end, party_size=party_size,
    )
    table = next((t for t in plan.tables if t.table_id == table_id and t.is_available), None) if plan else None
    if table is None:
        reject('TABLE_UNAVAILABLE')
    return table


def merchant_held_table(conn, store_id, target_id, *, reservation, now):
    column = 'reservation_id' if reservation else 'waitlist_entry_id'
    rows = conn.execute(
        f'''SELECT a.resource_id, a.starts_at, a.ends_at, a.visit_id, r.label
            FROM seat_allocations a JOIN seating_resources r
              ON r.id=a.resource_id AND r.store_id=a.store_id
            WHERE a.store_id=%s AND a.{column}=%s AND a.is_blocking''',
        (store_id, target_id),
    ).fetchall()
    if len(rows) != 1 or rows[0]['visit_id'] is not None:
        reject('AI_ALLOCATION_MISSING')
    if not rows[0]['starts_at'] <= now < rows[0]['ends_at']:
        reject('AI_ALLOCATION_WINDOW_CLOSED')
    return rows[0]


def prepare_merchant_waitlist(conn, store_id, context, proposal):
    from ..store_waitlist_calls import require_call_policy, require_waiting_turn

    row = conn.execute(
        '''SELECT w.*, p.waitlist_call_grace_minutes, p.occupancy_minutes, a.display_name
           FROM waitlist_entries w JOIN operating_policies p ON p.id=w.policy_id AND p.store_id=w.store_id
           LEFT JOIN accounts a ON a.id=w.requested_by_account_id
           WHERE w.id=%s AND w.store_id=%s''',
        (proposal.entry_id, store_id),
    ).fetchone()
    if not row:
        reject('WAITLIST_ENTRY_NOT_FOUND', 404)
    now = context['now']
    before = {'entry_id': row['id'], 'store_name': context['name'], 'customer_name': row['display_name'],
              'queue_number': row['queue_number'], 'party_size': row['party_size'],
              'status': row['status'], 'called_at': row['called_at']}
    if proposal.action == 'staff_cancel_waitlist':
        if row['status'] not in ('waiting', 'called', 'call_expired') or row['admitted_at'] is not None:
            reject('WAITLIST_CANCEL_NOT_ALLOWED')
        if row['status'] == 'called':
            held = merchant_held_table(conn, store_id, row['id'], reservation=False, now=now)
            before.update(table_label=held['label'], table_id=held['resource_id'])
        return existing_preview(proposal.action, '웨이팅 취소 확인', before,
                                {**before, 'status': 'cancelled', 'reason': proposal.reason.strip()})
    if proposal.action == 'admit_waitlist':
        if row['status'] != 'called' or not row['is_active'] or row['called_at'] is None:
            reject('WAITLIST_NOT_CALLED')
        grace, _ = require_call_policy(row)
        if now >= row['called_at'] + timedelta(minutes=grace):
            reject('WAITLIST_CALL_EXPIRED_PENDING')
        held = merchant_held_table(conn, store_id, row['id'], reservation=False, now=now)
        if row['store_customer_id'] is not None:
            customer = conn.execute(
                "SELECT current_account_id FROM store_customers WHERE id=%s AND store_id=%s AND status='active'",
                (row['store_customer_id'], store_id),
            ).fetchone()
            if customer is None or (row['requested_by_account_id'] is not None and customer['current_account_id'] not in (None, row['requested_by_account_id'])):
                reject('WAITLIST_CUSTOMER_IDENTITY_CONFLICT')
        before.update(table_id=held['resource_id'], table_label=held['label'], call_expires_at=row['called_at'] + timedelta(minutes=grace))
        return existing_preview(proposal.action, '웨이팅 입장 내용을 확인해 주세요.', before, {**before, 'status': 'admitted'})
    if proposal.action != 'call_waitlist':
        reject('WAITLIST_STATE_CONFLICT')
    if row['status'] != 'waiting' or not row['is_active']:
        reject('WAITLIST_STATE_CONFLICT')
    grace, occupancy = require_call_policy(row)
    table = merchant_table(conn, store_id, proposal.table_id, row['party_size'], now, now + timedelta(minutes=max(grace, occupancy)))
    resource = conn.execute('SELECT min_capacity FROM seating_resources WHERE id=%s AND store_id=%s', (proposal.table_id, store_id)).fetchone()
    if resource is None:
        reject('TABLE_UNAVAILABLE')
    require_waiting_turn(conn, row, proposal.table_id, resource['min_capacity'], table.max_capacity)
    after = {**before, 'status': 'called', 'table_id': proposal.table_id, 'table_label': table.label,
             'called_at': None, 'call_grace_minutes': grace}
    return existing_preview(proposal.action, '웨이팅 호출 내용을 확인해 주세요.', before, after)


def prepare_merchant_reservation(conn, store_id, context, proposal):
    row = conn.execute(
        '''SELECT r.*, p.no_show_grace_minutes,
                  r.scheduled_start + p.no_show_grace_minutes * interval '1 minute' AS grace_deadline,
                  a.display_name
           FROM reservations r JOIN operating_policies p ON p.id=r.policy_id AND p.store_id=r.store_id
           LEFT JOIN accounts a ON a.id=r.booked_by_account_id
           WHERE r.id=%s AND r.store_id=%s''',
        (proposal.reservation_id, store_id),
    ).fetchone()
    if not row:
        reject('RESERVATION_NOT_FOUND', 404)
    now = context['now']
    if proposal.action == 'staff_cancel_reservation':
        from ..store_reservation_writes import existing_visit
        if row['status'] not in ('confirmed', 'called', 'grace_expired') or existing_visit(conn, store_id, row['id']):
            reject('RESERVATION_STATE_CONFLICT')
        before = {'reservation_id': row['id'], 'store_name': context['name'], 'status': row['status'],
                  'scheduled_start': row['scheduled_start'], 'party_size': row['party_size']}
        if row['status'] in ('confirmed', 'called'):
            seat = conn.execute("SELECT r.label,a.resource_id FROM seat_allocations a JOIN seating_resources r ON r.id=a.resource_id AND r.store_id=a.store_id WHERE a.store_id=%s AND a.reservation_id=%s AND a.is_blocking", (store_id,row['id'])).fetchone()
            if seat:
                before.update(table_label=seat['label'],table_id=seat['resource_id'])
        return existing_preview(proposal.action, '예약 취소 확인', before,
                                {**before, 'status': 'cancelled', 'reason': proposal.reason.strip()})
    if row['status'] == 'grace_expired':
        reject('LATE_ADMISSION_TABLE_REQUIRED')
    if row['status'] not in ('confirmed', 'called'):
        reject('RESERVATION_STATE_CONFLICT')
    if now < row['scheduled_start']:
        reject('RESERVATION_NOT_STARTED')
    if row['grace_deadline'] is None:
        reject('RESERVATION_GRACE_NOT_CONFIGURED')
    if now >= row['grace_deadline']:
        reject('RESERVATION_GRACE_ELAPSED_RETRY')
    held = merchant_held_table(conn, store_id, row['id'], reservation=True, now=now)
    before = {'reservation_id': row['id'], 'store_name': context['name'], 'customer_name': row['display_name'],
              'party_size': row['party_size'], 'scheduled_start': row['scheduled_start'],
              'status': row['status'], 'table_id': held['resource_id'], 'table_label': held['label']}
    return existing_preview(proposal.action, '예약 입장 내용을 확인해 주세요.', before, {**before, 'status': 'admitted'})
