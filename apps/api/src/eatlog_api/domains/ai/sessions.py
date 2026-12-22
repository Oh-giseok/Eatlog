"""Server-owned, 30-day AI conversations. Legacy /ai/chat stays stateless."""

import hashlib
import json
import re
from queue import Queue
from threading import Thread
from typing import Annotated, Literal
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from eatlog_api import auth
from .agent import AnswerMode, respond
from . import workflow
from . import audit, report_commands
from . import staff_customer_forms as forms
from . import presentation, progress, write_preview, read_views, tools
from .harness import CUSTOMER_PAGES, MERCHANT_PAGES, ScreenContext


router = APIRouter(prefix="/ai/sessions", tags=["ai"])


class NewSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: UUID
    mode: Literal["customer", "merchant"]
    store_id: UUID | None = None

    @model_validator(mode="after")
    def check_scope(self):
        if (self.mode == "merchant") != (self.store_id is not None):
            raise ValueError("merchant session needs store_id; customer session cannot have it")
        return self


class NewMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: UUID
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    answer_mode: AnswerMode = "auto"
    screen_context: ScreenContext | None = None
    form: forms.ReviewForm | forms.PhoneForm | workflow.CampaignInput | None = None
    report_choice_message_id: UUID | None = None
    queue_list: Literal["waiting", "called"] | None = None


class ReadPageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["store_active_waitlist", "store_today_reservation_people", "store_field_customer_candidates", "store_customer_name_candidates",
                  "store_current_visitor_people", "store_current_visits", "store_booking_status_list", "store_refunds",
                  "store_menu_settings", "store_pos_menu", "store_layout_overview", "store_current_seats"]
    offset: int = Field(ge=0, le=10000)
    scope: Literal["all", "not_admitted", "cancelled", "no_show"] = "all"
    name: str | None = None
    query: str | None = None
    booking_kind: Literal["reservation", "waitlist"] | None = None
    status: str | None = None
    start_date: date | None = None
    end_date: date | None = None


def not_found():
    return HTTPException(404, detail={"code": "AI_SESSION_NOT_FOUND"})


def purge_expired(conn):
    conn.execute("DELETE FROM ai_sessions WHERE expires_at<=now()")


def check_store(conn, account_id: UUID, store_id: UUID):
    if not conn.execute(
        """SELECT 1 FROM store_staff ss JOIN stores s ON s.id=ss.store_id
             JOIN accounts a ON a.id=ss.account_id
           WHERE ss.account_id=%s AND ss.store_id=%s AND ss.status='active'
             AND ss.ended_at IS NULL AND s.status='active' AND a.status='active'""",
        (account_id, store_id),
    ).fetchone():
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})


def check_merchant_history_permissions(conn, account_id: UUID, store_id: UUID, session_id: UUID):
    from ..store_visit_writes import authorize
    from .tools import MERCHANT_SPECS
    rows = conn.execute(
        """SELECT response_json->'tools_used' AS tools_used FROM ai_turns
           WHERE session_id=%s AND status='completed'
             AND response_json->'tools_used' ?| %s::text[]""",
        (session_id, [*MERCHANT_SPECS,"external_public_search"]),
    ).fetchall()
    needed = {permission for row in rows for name in (row["tools_used"] or [])
              if name in MERCHANT_SPECS
              for permission in MERCHANT_SPECS[name]["permissions"]}
    if any("external_public_search" in (row["tools_used"] or []) for row in rows):
        needed.add("reports.read")
    for permission in sorted(needed):
        if permission == "staff.owner":
            from ..store_staff import owner
            owner(conn, store_id, account_id)
        else:
            authorize(conn, account_id, store_id, permission)


def load_session(conn, session_id: UUID, account_id: UUID, *, lock=False, require_store=True):
    row = conn.execute(
        """SELECT id,account_id,mode,store_id,created_at,expires_at FROM ai_sessions
           WHERE id=%s AND account_id=%s AND expires_at>now()""" +
        (" FOR UPDATE" if lock else ""),
        (session_id, account_id),
    ).fetchone()
    if not row:
        raise not_found()
    if require_store and row["mode"] == "merchant":
        check_store(conn, account_id, row["store_id"])
        check_merchant_history_permissions(conn, account_id, row["store_id"], session_id)
    return row


def session_view(row):
    return {key: row[key] for key in ("id", "mode", "store_id", "created_at", "expires_at")}


@router.post("", status_code=201)
def create_session(data: NewSession, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        purge_expired(conn)
        if data.mode == "merchant":
            check_store(conn, account["id"], data.store_id)
        row = conn.execute(
            """INSERT INTO ai_sessions(id,account_id,request_key,mode,store_id)
               VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (account_id,request_key) DO NOTHING
               RETURNING id,account_id,mode,store_id,created_at,expires_at""",
            (uuid4(), account["id"], data.request_key, data.mode, data.store_id),
        ).fetchone()
        if row is None:
            row = conn.execute(
                """SELECT id,account_id,mode,store_id,created_at,expires_at
                   FROM ai_sessions WHERE account_id=%s AND request_key=%s""",
                (account["id"], data.request_key),
            ).fetchone()
            if row["mode"] != data.mode or row["store_id"] != data.store_id:
                raise HTTPException(409, detail={"code": "AI_SESSION_REQUEST_KEY_CONFLICT"})
        return session_view(row)


@router.get("")
def list_sessions(account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        purge_expired(conn)
        rows = conn.execute(
            """SELECT x.id,x.mode,x.store_id,x.created_at,x.expires_at
               FROM ai_sessions x WHERE x.account_id=%s AND x.expires_at>now()
                 AND (x.mode='merchant' OR EXISTS (
                   SELECT 1 FROM ai_messages m WHERE m.session_id=x.id AND m.role='user'))
                 AND (x.mode='customer' OR EXISTS (
                   SELECT 1 FROM store_staff ss JOIN stores s ON s.id=ss.store_id
                   WHERE ss.account_id=%s AND ss.store_id=x.store_id
                     AND ss.status='active' AND ss.ended_at IS NULL AND s.status='active'))
               ORDER BY x.created_at DESC,x.id LIMIT 100""",
            (account["id"], account["id"]),
        ).fetchall()
        visible = []
        for row in rows:
            if row["mode"] == "merchant":
                try:
                    check_merchant_history_permissions(conn, account["id"], row["store_id"], row["id"])
                except HTTPException as exc:
                    if exc.status_code != 403:
                        raise
                    continue
            visible.append(session_view(row))
        return visible


@router.get("/{session_id}/messages")
def list_messages(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)], response: Response):
    response.headers["Cache-Control"] = "no-store"
    with auth.connection() as conn, conn.transaction():
        return visible_history(conn, session_id, account)


def _crm_display(conn, account_id, session, messages):
    """Resolve current CRM labels only for the authorized display, never model or report input."""
    if session["mode"] != "merchant":
        return
    from .merchant.extra_reads import crm_display_names, display_phones
    display_phones(conn, account_id, session["store_id"], messages)

    cards = []
    staff = None
    ids = set()
    for message in messages:
        for index, view in enumerate(message.get("read_views") or []):
            if view.get("kind") == "store_staff_summary":
                if staff is None:
                    from .. import store_staff
                    staff = [
                        {"display_name": row["display_name"] or "이름 미등록",
                         "role_code": row["role_code"],
                         "permissions": [key for key, enabled in (row["permissions"] or {}).items() if enabled]}
                        for row in store_staff.staff_rows(conn, session["store_id"], account_id)
                        if row["status"] == "active" and row["ended_at"] is None
                    ]
                message["read_views"][index] = {"kind": "store_staff_summary", "data": staff}
                continue
            if view.get("kind") not in ("store_customers", "store_customer", "store_customer_name_candidates"):
                continue
            data = view.get("candidates") if view["kind"] == "store_customer_name_candidates" else view.get("data")
            refs = set()
            for row in data if isinstance(data, list) else [data]:
                if isinstance(row, dict) and row.get("customer_ref"):
                    try:
                        ref = UUID(str(row["customer_ref"]))
                    except ValueError:
                        continue
                    ids.add(ref)
                    refs.add(str(ref))
            cards.append((message, index, refs))
    if not cards:
        return
    names = crm_display_names(conn, account_id, session["store_id"], list(ids)) if ids else {}
    for message, index, refs in cards:
        views = message["read_views"]
        labels = {key: names[key] or "이름 미등록" for key in refs if key in names}
        views[index] = {**views[index], "display_labels": labels}
        view = views[index]
        field = "answer" if "answer" in message else "content"
        if len(refs) != 1 or not isinstance(message.get(field), str):
            continue
        name = names.get(next(iter(refs)))
        if not name:
            continue
        selected = view["kind"] == "store_customer" and view.get("selected")
        exact = (view["kind"] == "store_customer_name_candidates" and view.get("total") == 1
                 and "".join(name.split()).casefold() == "".join((view.get("page_query") or "").split()).casefold())
        if (selected or exact) and message[field].count("해당 고객") == 1 and sum(
            v.get("kind") in ("store_customer", "store_customer_name_candidates", "store_customers")
            for v in views
        ) == 1:
            message[field] = message[field].replace("해당 고객", name + " 고객", 1)
        elif selected and sum(v.get("kind") == "store_customer" for v in views) == 1:
            message[field] = f"{name} 고객\n\n{message[field]}"


def _report_turn(raw, used):
    """Match a pending analysis to the same presentation and digest on replay."""
    from .conversation_reports import GROUPS
    from .report_fields import SOURCES
    display = presentation.visible(raw)
    if used:
        display["_report_tools"]=used
    kept=display.get("read_views") or []
    hidden=[v for v in raw.get("read_views") or [] if v not in kept
            and (v["kind"] in GROUPS or v["kind"] in SOURCES or v["kind"]=="external_references")]
    if hidden:
        display["_report_views"]=hidden
    return display


def visible_history(conn, session_id, account, *, permissions=None, analysis_only=False):
    scope = permissions if permissions is not None else conn
    session = load_session(scope, session_id, account["id"])
    messages = conn.execute(
        """SELECT m.id,m.sequence,m.role,
                  CASE WHEN %s AND m.role='assistant' AND t.response_json->>'report_with_reads'='true'
                       THEN COALESCE(t.response_json->>'analysis_text','조회 결과를 확인했습니다.') ELSE m.content END AS content,m.created_at,
                  CASE WHEN m.role='assistant' THEN t.response_json->'tools_used' END AS _report_tools,
                  CASE WHEN m.role='assistant' THEN t.response_json->'report_card' END AS report_card,
                  CASE WHEN m.role='user' THEN t.created_at ELSE t.completed_at END AS display_at,
                  CASE WHEN m.role='assistant' THEN t.response_json->>'applied_answer_mode' END AS applied_answer_mode,
                  CASE WHEN m.role='assistant' THEN t.response_json->'_display_tools' END AS _display_tools,
                  CASE WHEN m.role='assistant' THEN t.response_json->'store_cards' END AS store_cards,
                  CASE WHEN m.role='assistant' THEN t.response_json->'read_views' END AS read_views,
                  CASE WHEN m.role='assistant' THEN t.response_json->'confirmations' END AS confirmations,
                  CASE WHEN m.role='assistant' THEN t.response_json->'ui_actions' END AS ui_actions
           FROM ai_messages m LEFT JOIN ai_turns t ON t.id=m.turn_id
           WHERE m.session_id=%s AND (NOT %s OR (t.response_json->'report_card') IS NULL OR t.response_json->>'report_with_reads'='true') ORDER BY m.sequence""", (analysis_only,session_id,analysis_only),
    ).fetchall()
    if session["mode"] == "merchant" and any(
        view.get("kind") == "get_own_store_operations"
        for row in messages for view in row.get("read_views") or []
    ):
        from ..store_visit_writes import authorize
        try:
            authorize(scope, account["id"], session["store_id"], "stores.settings.read")
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            for row in messages:
                if row.get("read_views"):
                    row["read_views"] = [view for view in row["read_views"]
                                         if view.get("kind") != "get_own_store_operations"]
    if session['mode']=='merchant' and any(v.get("kind")=="campaign_input" for row in messages for v in row.get("read_views") or []):
        from .customer_decisions import authorize_action
        authorize_action(scope, account["id"], session["store_id"], "create_campaign")
    if session['mode'] == 'merchant' and any(row.get('confirmations') for row in messages):
        from .customer_decisions import authorize_action
        try:
            for row in messages:
                for card in row.get('confirmations') or []:
                    authorize_action(scope, account['id'], session['store_id'], card['action'])
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            messages = [{**row, 'confirmations': []} for row in messages]
    result = session_view(session)
    if session["mode"] == "merchant":
        from ..store_visit_writes import authorize
        try:
            authorize(scope, account["id"], session["store_id"], "reports.read")
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
        else:
            record = conn.execute(
                """SELECT title FROM crm_ai_conversation_records
                   WHERE source_session_id=%s AND account_id=%s AND store_id=%s""",
                (session_id, account["id"], session["store_id"]),
            ).fetchone()
            result["custom_title"] = record["title"] if record else None
    if session["mode"] == "merchant" and not analysis_only:
        from . import merchant_choices
        merchant_choices.filter_history(messages)
    report_tools = [row.pop("_report_tools",None) for row in messages]
    visible = [_report_turn(row,used) if analysis_only and session["mode"]=="merchant"
               else presentation.visible(row) for row,used in zip(messages,report_tools)]
    if not analysis_only:
        _crm_display(scope, account["id"], session, visible)
    return {"session": result, "messages": visible}


@router.post("/{session_id}/read-page")
def read_page(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
              response: Response, data: ReadPageRequest):
    """Fetch another authorized READ page without a model call or a write action."""
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn, session_id, account["id"])
        if session["mode"] != "merchant":
            raise HTTPException(403, detail={"code": "MERCHANT_SESSION_REQUIRED"})
    arguments = {"offset": data.offset}
    if data.kind == "store_active_waitlist" and data.status is not None:
        arguments["status"] = data.status
    if data.kind == "store_today_reservation_people":
        arguments["scope"] = data.scope
    if data.kind in ("store_field_customer_candidates", "store_customer_name_candidates"):
        if data.name is None:
            raise HTTPException(422, detail={"code": "NAME_REQUIRED"})
        arguments["name"] = data.name
    if data.kind in ("store_menu_settings", "store_pos_menu"):
        arguments["query"] = data.query
    if data.kind == "store_booking_status_list":
        if data.booking_kind is None:
            raise HTTPException(422, detail={"code": "BOOKING_KIND_REQUIRED"})
        arguments.update(kind=data.booking_kind, status=data.status,
                         start_date=data.start_date, end_date=data.end_date)
    if data.kind == "store_refunds":
        arguments.update(start_date=data.start_date, end_date=data.end_date)
    result = tools.execute(data.kind, arguments, account["id"], "merchant", session["store_id"])
    view = read_views.project(data.kind, result)
    if view is None:
        raise HTTPException(502, detail={"code": "AI_READ_PAGE_UNAVAILABLE"})
    if data.kind in ("store_field_customer_candidates", "store_customer_name_candidates"):
        view["page_query"] = data.name
    if data.kind in ("store_menu_settings", "store_pos_menu") and data.query:
        view["page_query"] = data.query
    response.headers["Cache-Control"] = "no-store"
    page = {"read_views": [read_views.attach_customer_labels(view, account["id"], session["store_id"])]}
    with auth.connection() as conn, conn.transaction():
        _crm_display(conn, account["id"], session, [page])
    return page["read_views"][0]


@router.get("/{session_id}/phone-availability")
def phone_availability(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
                      store_id: UUID, service_date: date, party_size: Annotated[int, Field(gt=0)],
                      scheduled_start: forms.AwareDatetime | None = None):
    from ..booking.reservation_slots import available_slots
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn,session_id,account["id"])
        if session["mode"] != "merchant" or session["store_id"] != store_id:
            raise HTTPException(403,detail={"code":"AI_FORM_SCOPE"})
        forms.bookings.authorize_manager(conn,account["id"],store_id)
        if scheduled_start is None:
            return available_slots(conn,store_id,service_date,party_size,public_only=False)
        return forms.available_floor_plan(conn,store_id,scheduled_start,party_size,public_only=False)


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        # Former staff may still delete their own conversation after access is revoked.
        load_session(conn, session_id, account["id"], lock=True, require_store=False)
        conn.execute("DELETE FROM ai_sessions WHERE id=%s", (session_id,))


def request_digest(data: NewMessage) -> str:
    excluded = {"request_key"}
    if data.form is None:
        excluded.add("form")
    if data.queue_list is None:
        excluded.add("queue_list")
    if data.report_choice_message_id is None:
        excluded.add("report_choice_message_id")
    serialized = json.dumps(data.model_dump(mode="json", exclude=excluded),
                            sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _crm_reference(conn, account_id, store_id, message, screen, scan):
    """Resolve only an explicit, unambiguous CRM name locally before redaction."""
    from .privacy import canonical_text
    from ..store_visit_writes import authorize
    text = canonical_text(message)
    hits = scan.spans(text)
    if len(hits) != 1 or getattr(screen, "selected_booking_ref", None):
        return None
    start, end = hits[0]
    role = re.match(r"\s*(?:고객|회원)님?", text[end:])
    if not role or (start and text[start-1].isalnum()):
        return None
    authorize(conn, account_id, store_id, "crm.customers.read")
    matches = conn.execute("""
        SELECT sc.id FROM store_customers sc
        WHERE sc.store_id=%s AND regexp_replace(sc.display_name,'\\s+','','g')=%s
          AND (sc.current_account_id IS NOT NULL OR EXISTS (
            SELECT 1 FROM store_memberships sm WHERE sm.store_id=sc.store_id
              AND sm.store_customer_id=sc.id AND sm.status='active'))
        LIMIT 2""", (store_id, "".join(text[start:end].split()))).fetchall()
    if len(matches) != 1:
        return None
    ref = matches[0]["id"]
    context = screen or ScreenContext(page="crm_customers")
    return (text[:start] + "선택한 고객" + text[end + role.end():],
            context.model_copy(update={"selected_customer_ref": ref}))


def _waitlist_call_reference(conn, account_id, store_id, message, views, context):
    """Resolve a displayed name locally. Never send a name or guess between queue entries."""
    from ..store_reservation_writes import authorize_manager
    from .privacy import canonical_text

    cards = [v for v in views if v.get("kind") in ("store_active_waitlist", "store_waitlist")]
    if len(cards) != 1 or "호출" not in message:
        return None
    card = cards[0]
    text = canonical_text(message)
    rows = card.get("entries", [])
    matches = []
    for row in rows:
        label = canonical_text(row.get("customer_label") or "").strip()
        if not label or label == "익명 고객":
            continue
        for hit in re.finditer(r"(?<!\w)" + re.escape(label) + r"\s*(?:고객님?|님)(?=\s|호출|을|에게|$)", text):
            matches.append((row, label, hit))
    if not matches:
        return None
    def clarify():
        raise HTTPException(422, detail={"code": "AI_CONTACT_CLARIFICATION_REQUIRED"})
    if (len(matches) != 1 or card.get("offset") or card.get("more_results") or card.get("source_may_be_truncated")
            or card.get("total_active", len(rows)) != len(rows)):
        clarify()
    row, label, hit = matches[0]
    if row.get("status") != "waiting" or not row.get("entry_id"):
        clarify()
    authorize_manager(conn, account_id, store_id)
    current = conn.execute("""SELECT a.display_name,w.contact_snapshot,w.queue_number
        FROM waitlist_entries w LEFT JOIN accounts a ON a.id=w.requested_by_account_id
        WHERE w.id=%s AND w.store_id=%s AND w.status='waiting' AND w.is_active""",
        (row["entry_id"], store_id)).fetchone()
    if (not current or current["queue_number"] != row.get("queue_number")
            or canonical_text(current["display_name"] or current["contact_snapshot"] or "").strip() != label):
        clarify()
    screen = context or ScreenContext(page="crm_waitlist")
    entry = UUID(str(row["entry_id"]))
    if screen.selected_booking_ref and (screen.selected_booking_kind != "waitlist" or screen.selected_booking_ref != entry):
        clarify()
    safe = text[:hit.start()] + f"선택한 웨이팅 {current['queue_number']}번 팀" + text[hit.end():]
    return safe, screen.model_copy(update={"selected_booking_kind":"waitlist", "selected_booking_ref":entry})


def _reservation_reference(conn, account_id, store_id, message, views):
    """Resolve a unique label in the previous server card, never a CRM or write target."""
    from ..store_reservation_writes import authorize_manager
    from .privacy import canonical_text
    from .agent import model_read_facts

    cards = [v for v in views if v.get("kind") == "store_today_reservation_people"]
    if len(cards) != 1 or "예약" not in message:
        return message, None
    card = cards[0]
    rows = card.get("reservations", [])
    if card.get("offset") or card.get("total") != len(rows):
        return message, None
    text = canonical_text(message)
    matches = []
    for index, row in enumerate(rows, 1):
        label = canonical_text(row.get("customer_label") or "").strip()
        if not label or label == "익명 고객":
            continue
        for hit in re.finditer(r"(?<!\w)" + re.escape(label) + r"\s*(?:고객|예약자)(?:님)?(?=\s|의|예약|$)", text):
            matches.append((index, row, hit))
    if len(matches) != 1:
        return message, None
    authorize_manager(conn, account_id, store_id)
    index, row, hit = matches[0]
    safe = text[:hit.start()] + f"직전 예약 목록 {index}번 예약자" + text[hit.end():]
    facts = model_read_facts(card["kind"], {**card, "status":"ok", "reservations":[row]})
    return safe, {"date":card.get("date"), "position":index, **facts["visible_reservation_times"][0]}


@router.post("/{session_id}/messages", status_code=201)
def send_message(session_id: UUID, data: NewMessage,
                 account: Annotated[dict, Depends(auth.current_account)], response: Response = None):
    if response is not None:
        response.headers["Cache-Control"] = "no-store"
    digest = request_digest(data)
    # Commit expiry before replay can raise an HTTP error. A late worker may
    # publish results only after rechecking its pending turn under lock.
    with auth.connection() as cleanup, cleanup.transaction():
        cleanup.execute("""UPDATE ai_turns t SET status='failed',error_code='AI_TURN_INTERRUPTED',
                   error_status=503,completed_at=now() FROM ai_sessions s
                   WHERE t.session_id=s.id AND s.id=%s AND s.account_id=%s
                     AND t.status='pending' AND t.created_at<now()-interval '2 minutes'""",
                        (session_id,account["id"]))
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn, session_id, account["id"], lock=True)
        if data.queue_list:
            expected = "대기 목록 보기" if data.queue_list == "waiting" else "호출 목록 보기"
            if session["mode"] != "merchant" or data.form or data.report_choice_message_id or data.message != expected:
                raise HTTPException(422, detail={"code": "AI_QUEUE_ACTION_INVALID"})
        if session["mode"] == "customer" and data.answer_mode != "auto":
            raise HTTPException(422, detail={"code": "AI_ANSWER_MODE_INVALID"})
        if data.screen_context:
            allowed = CUSTOMER_PAGES if session["mode"] == "customer" else MERCHANT_PAGES
            if data.screen_context.page not in allowed or (
                session["mode"] == "merchant" and
                data.screen_context.selected_store_id not in (None, session["store_id"])
            ):
                raise HTTPException(422, detail={"code": "AI_SCREEN_SCOPE_INVALID"})
        old = conn.execute(
            """SELECT status,request_digest,response_json,error_code,error_status
               FROM ai_turns WHERE session_id=%s AND request_key=%s""",
            (session_id, data.request_key),
        ).fetchone()
        if old:
            if old["request_digest"] != digest:
                raise HTTPException(409, detail={"code": "AI_REQUEST_KEY_CONFLICT"})
            if old["status"] == "completed":
                response = old["response_json"]
                if session['mode'] == 'merchant' and response.get('confirmations'):
                    from .customer_decisions import authorize_action
                    authorize_action(conn, account['id'], session['store_id'], response['confirmations'][0]['action'])
                visible = presentation.visible(response)
                _crm_display(conn, account["id"], session, [visible])
                card = visible.get("report_card")
                if session["mode"] == "merchant" and card and card.get("kind") == "saved":
                    from .report_artifacts import replay_file_metadata
                    visible["report_card"] = {**card, **replay_file_metadata(conn, card, account["id"], session["store_id"])}
                return visible
            if old["status"] == "failed":
                raise HTTPException(old["error_status"], detail={"code": old["error_code"]})
            raise HTTPException(409, detail={"code": "AI_TURN_IN_PROGRESS"})
        if conn.execute("SELECT 1 FROM ai_turns WHERE session_id=%s AND status='pending'",
                        (session_id,)).fetchone():
            raise HTTPException(409, detail={"code": "AI_TURN_IN_PROGRESS"})
        from .customer_decisions import supersede_pending
        file_command = report_commands.intent(data.message) if session["mode"] == "merchant" and not data.form else None
        previous_card = {}
        continuation = None
        if session["mode"] == "merchant" and not data.form:
            previous = conn.execute("""SELECT t.response_json->'report_card' AS card,
                m.created_at > now()-interval '5 minutes' AS fresh FROM ai_messages m
                JOIN ai_turns t ON t.id=m.turn_id WHERE m.session_id=%s AND m.role='assistant'
                ORDER BY m.sequence DESC LIMIT 1""",(session_id,)).fetchone()
            previous_card = (previous or {}).get("card") or {}
            continuation = None if file_command else report_commands.follow_up(data.message, previous_card)
            if continuation in ("pdf","docx","json") and not previous["fresh"]:
                raise HTTPException(409,detail={"code":"AI_REPORT_CHOICE_EXPIRED"})
            file_command = file_command or continuation
        if data.report_choice_message_id:
            choice = conn.execute("""SELECT m.id, m.created_at > now()-interval '5 minutes' AS fresh,
                t.response_json->'report_card'->>'kind' AS kind
                FROM ai_messages m JOIN ai_turns t ON t.id=m.turn_id
                WHERE m.session_id=%s ORDER BY m.sequence DESC LIMIT 1""",(session_id,)).fetchone()
            if file_command not in ("pdf","docx","json") or not choice or choice["id"] != data.report_choice_message_id or choice["kind"] != "choose" or not choice["fresh"]:
                raise HTTPException(409,detail={"code":"AI_REPORT_CHOICE_EXPIRED"})
        history_rows = list(reversed(conn.execute(
            """SELECT m.role,m.content,m.created_at, t.response_json->'report_card' AS report_card,
                      CASE WHEN m.role='assistant' THEN t.response_json->'tools_used' END AS tools_used,
                      CASE WHEN m.role='assistant' THEN t.response_json#>>'{confirmations,0,action}' END AS approval_action,
                      CASE WHEN m.role='assistant' AND t.response_json#>>'{confirmations,0,action}'='create_reservation'
                           THEN t.response_json#>>'{confirmations,0,state}' END AS booking_state,
                      CASE WHEN m.role='assistant' AND coalesce(t.response_json#>>'{confirmations,0,state}','pending')='pending'
                           THEN t.response_json->'_slots' END AS slot_state,
                      CASE WHEN m.role='assistant' THEN t.response_json->'read_views' END AS read_views,
                      CASE WHEN m.role='assistant' THEN t.response_json->'store_cards' END AS store_cards
               FROM ai_messages m LEFT JOIN ai_turns t ON t.id=m.turn_id
               WHERE m.session_id=%s ORDER BY m.sequence DESC LIMIT 10""", (session_id,),
        ).fetchall()))
        from . import contacts
        scan = None
        reservation_reference = None
        if session["mode"] == "merchant" and not data.form:
            from .privacy import check_merchant_input
            previous_views = (history_rows[-1]["read_views"] or []) if history_rows else ()
            if not file_command and not getattr(data.screen_context, "selected_customer_ref", None):
                safe, reservation_reference = _reservation_reference(
                    conn, account["id"], session["store_id"], data.message, previous_views)
                if reservation_reference:
                    data = data.model_copy(update={"message":safe})
                elif resolved := _waitlist_call_reference(conn, account["id"], session["store_id"],
                                                         data.message, previous_views, data.screen_context):
                    data = data.model_copy(update={"message":resolved[0], "screen_context":resolved[1]})
            scan = contacts.prepare(conn, account["id"], session["store_id"],
                                     [data.message, *(row["content"] for row in history_rows)])
            if not file_command and not reservation_reference:
                resolved = _crm_reference(conn, account["id"], session["store_id"],
                                          data.message, data.screen_context, scan)
                if resolved:
                    data = data.model_copy(update={"message": resolved[0], "screen_context": resolved[1]})
            with contacts.scope(scan):
                check_merchant_input(data.message, previous_views=previous_views)
        # Capture the editable proposal before superseding it under the same session lock.
        if not file_command:
            supersede_pending(conn, session_id)
        history = [{"role": row["role"], "content": row["content"], **({"created_at":row["created_at"].isoformat()} if session["mode"]=="merchant" else {}),
                    **({"booking_state":row["booking_state"]} if row.get("booking_state") else {}),
                    **({"_slots":row["slot_state"]} if row.get("slot_state") else {}),
                    **({"report_context": {"kind": row["report_card"]["kind"],
                        "formats": row["report_card"].get("formats") or ([row["report_card"]["format"]] if row["report_card"].get("format") else [])}}
                       if row["role"] == "assistant" and row.get("report_card") else {}),
                    **({"read_views": row["read_views"]} if row["read_views"] else {}),
                    **({"store_cards": row["store_cards"]} if row["store_cards"] else {})}
                   for row in history_rows]
        if session["mode"] == "merchant":
            for turn, row in zip(history, history_rows, strict=True):
                if row["tools_used"]:
                    turn["tools_used"] = row["tools_used"]
                if row["approval_action"]:
                    turn["has_approval"] = True
        if reservation_reference:
            history[-1]["reservation_reference"] = reservation_reference
        turn_id = uuid4()
        conn.execute(
            """INSERT INTO ai_turns(id,session_id,request_key,request_digest,status)
               VALUES (%s,%s,%s,%s,'pending')""",
            (turn_id, session_id, data.request_key, digest),
        )
    try:
        with contacts.scope(scan), write_preview.preview_scope(session_id, account["id"], session["mode"], session["store_id"]) as captured:
            runner = respond
            if data.queue_list:
                def runner(*args, **kwargs):
                    from . import harness
                    name = "store_active_waitlist"
                    result = harness.dispatch(name, {"status": data.queue_list, "offset": 0},
                                              account["id"], "merchant", session["store_id"])
                    return {"answer": "조회 시점의 웨이팅 목록입니다.", "tools_used": [name],
                            "read_views": [read_views.project(name, result)], "reservation_execution_available": False}
            elif isinstance(file_command, report_commands.SaveRequest):
                def runner(*args, **kwargs):
                    from . import harness
                    return harness.dispatch(report_commands.TOOL, file_command.model_dump(), account["id"],
                                            session["mode"], session["store_id"], report_format="context")
            elif file_command in report_commands.SUPPORTED:
                def runner(*args, **kwargs):
                    from . import harness
                    return harness.dispatch(report_commands.TOOL, {"format":file_command}, account["id"],
                                            session["mode"], session["store_id"], report_format=file_command)
            elif file_command in ("list","choose"):
                def runner(*args, **kwargs):
                    return {"answer":"저장된 파일을 확인해 주세요." if file_command == "list" else "저장할 파일 형식을 선택해 주세요.",
                            "tools_used":[], "reservation_execution_available":False}
            if isinstance(data.form,workflow.CampaignInput):
                if session["mode"]!="merchant" or not any(v["kind"]=="campaign_input" and bool(v["coupon"])==(data.form.coupon is not None)
                        for v in (history[-1].get("read_views",[]) if history else [])):
                    raise HTTPException(409,detail={"code":"AI_FORM_SELECTION_EXPIRED"})
                def runner(*args,**kwargs):
                    return workflow.preview(data.form,account["id"],session["store_id"])
            elif data.form:
                offered = [view for turn in history if turn["role"]=="assistant" for view in turn.get("read_views", [])]
                if isinstance(data.form, forms.ReviewForm):
                    allowed = any(str(data.form.visit_id)==visit.get("visit_id") for view in offered
                                  if view.get("kind")=="my_reviewable_visits" for visit in view.get("visits",[]))
                else:
                    allowed = any(view.get("kind")=="store_phone_booking_form" and
                                  view.get("store_id")==str(data.form.store_id) for view in offered)
                if not allowed:
                    raise HTTPException(409,detail={"code":"AI_FORM_SELECTION_EXPIRED"})
                def runner(*args, **kwargs):
                    with auth.connection() as conn, conn.transaction():
                        request = forms.private_request(conn,data.form,account["id"],session["store_id"])
                        preview, _ = forms.snapshot(conn,request,account["id"],session_id,session["store_id"])
                    write_preview.remember_request(request)
                    from .slots import Turn
                    form_slots = Turn([])
                    form_slots.bind(data.form.action, data.form.model_dump(mode="json"), data.form.model_json_schema())
                    form_slots.current.update(action=data.form.action, valid=True, approval="pending", values={})
                    return {"_slots":form_slots.current,"answer":"입력 내용을 확인해 주세요.", "tools_used":[], "read_views":[],
                            "confirmations":[preview], "reservation_execution_available":False}
            result = audit.run(runner, data.message, [], session["mode"], account["id"],
                               session["store_id"], data.screen_context, data.answer_mode,
                               trusted_history=history)
        if not result.get("answer") or len(result["answer"]) > 10000:
            raise HTTPException(502, detail={"code": "AI_UNAVAILABLE"})
        with auth.connection() as conn, conn.transaction():
            load_session(conn, session_id, account["id"], lock=True)
            if session['mode'] == 'merchant' and result.get('confirmations'):
                from .customer_decisions import authorize_action
                authorize_action(conn, account['id'], session['store_id'], result['confirmations'][0]['action'])
            turn = conn.execute("SELECT status FROM ai_turns WHERE id=%s FOR UPDATE",
                                (turn_id,)).fetchone()
            if not turn or turn["status"] != "pending":
                raise HTTPException(409, detail={"code": "AI_TURN_INTERRUPTED"})
            next_sequence = conn.execute(
                "SELECT coalesce(max(sequence),0)+1 AS seq FROM ai_messages WHERE session_id=%s",
                (session_id,),
            ).fetchone()["seq"]
            response = {"session_id": session_id, "turn_id": turn_id, **result}
            plan = None
            if result.get("report_request") and result.get("read_views"):
                response["report_with_reads"] = True
            if session["mode"] == "merchant" and not data.form and result.get("report_request"):
                plan = report_commands.SaveRequest.model_validate(result["report_request"])
                if previous_card.get("kind") == "choose" and not previous["fresh"]:
                    raise HTTPException(409,detail={"code":"AI_REPORT_CHOICE_EXPIRED"})
                file_command = "choose" if plan.selection == "choose" else "save"
                response.pop("report_request")
            elif file_command in report_commands.SUPPORTED:
                if result.get("report_command") != file_command:
                    raise HTTPException(502, detail={"code":"AI_REPORT_COMMAND_INVALID"})
                plan = report_commands.SaveRequest(target=previous_card.get("target","current_analysis")
                    if data.report_choice_message_id or continuation else "current_analysis",
                    selection="explicit", formats=[file_command])
            if file_command:
                from . import report_artifacts
                from ..store_visit_writes import authorize
                authorize(conn, account["id"], session["store_id"], "reports.read")
                response["report_card"] = {"kind":file_command}
                if file_command == "list":
                    filters = report_commands.search_options(data.message)
                    if continuation == "list":
                        for key in ("format","query","day","current_only"):
                            filters[key] = filters[key] or previous_card.get(key)
                        if previous_card.get("kind") == "saved":
                            filters["match_report"] = previous_card["report_id"]
                    response["report_card"].update(filters)
                if file_command == "choose":
                    response["answer"] = "저장할 파일 형식을 선택해 주세요."
                    if plan:
                        response["report_card"]["target"] = plan.target
                if plan and plan.selection != "choose":
                    required, actions = report_artifacts.snapshot_scope(conn, session_id)
                    if response.get("report_with_reads"):
                        from .tools import MERCHANT_SPECS
                        required = sorted(set(required).union(*(MERCHANT_SPECS[t]["permissions"] for t in result["tools_used"] if t in MERCHANT_SPECS)))
                    report_artifacts.check_scope(conn,account["id"],session["store_id"],required,actions)
                    messages = visible_history(conn, session_id, account, analysis_only=True)["messages"]
                    if response.get("report_with_reads"):
                        observed_at = conn.execute("SELECT now() AS at").fetchone()["at"]
                        messages.extend([
                            {"sequence":next_sequence,"role":"user","content":data.message,"created_at":observed_at},
                            _report_turn({"sequence":next_sequence+1,"role":"assistant","content":response.get("analysis_text","조회 결과를 확인했습니다."),
                             "created_at":observed_at,"read_views":result["read_views"],
                             "_display_tools":result.get("_display_tools")},result["tools_used"])])
                    progress.emit(report_commands.TOOL, "started")
                    card, answer = report_artifacts.save_request(conn, session_id, account["id"],
                        session["store_id"], messages, required, actions, plan)
                    file_details = {k:card.pop(k) for k in ("filename","created_at") if k in card}
                    if response.get("report_with_reads") and response.get("analysis_text"):
                        answer = response["analysis_text"].rstrip() + "\n\n" + answer
                    response.update(report_card=card, answer=answer)
                response.pop("report_command",None)
            if len(captured) == 1 and len(result.get("confirmations", [])) == 1:
                from .customer_decisions import issue
                issue(conn, response, captured[0], account["id"], session_id, turn_id, session["store_id"])
                if response["confirmations"][0].get("execution_available"):
                    response["answer"] = {"create_review":"리뷰 내용을 확인해 주세요. 승인하면 등록됩니다.",
                                          "create_phone_reservation":"신청자와 방문 조건을 확인해 주세요. 승인하면 예약이 등록됩니다."}.get(
                        captured[0]["action"], "변경 내용을 확인해 주세요. 승인하시면 적용하겠습니다.")
            conn.execute(
                """INSERT INTO ai_messages(id,session_id,turn_id,sequence,role,content)
                   VALUES (%s,%s,%s,%s,'user',%s),(%s,%s,%s,%s,'assistant',%s)""",
                (uuid4(), session_id, turn_id, next_sequence, data.message,
                 uuid4(), session_id, turn_id, next_sequence + 1, response["answer"]),
            )
            conn.execute(
                """UPDATE ai_turns SET status='completed',response_json=%s::jsonb,
                      completed_at=clock_timestamp() WHERE id=%s AND status='pending'""",
                (json.dumps(response, ensure_ascii=False, default=str), turn_id),
            )
            result_view = presentation.visible(response)
            _crm_display(conn, account["id"], session, [result_view])
            if plan and plan.selection != "choose" and file_details:
                result_view["report_card"] = {**result_view["report_card"], **file_details}
            return result_view
    except HTTPException as exc:
        code = exc.detail.get("code", "AI_UNAVAILABLE") if isinstance(exc.detail, dict) else "AI_UNAVAILABLE"
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                """UPDATE ai_turns SET status='failed',error_code=%s,error_status=%s,
                      completed_at=clock_timestamp() WHERE id=%s AND status='pending'""",
                (code, exc.status_code, turn_id),
            )
        raise
    except Exception as exc:
        code = 'AI_REPORT_UNAVAILABLE' if file_command else 'AI_UNAVAILABLE'
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                """UPDATE ai_turns SET status='failed',error_code=%s,
                      error_status=502,completed_at=now()
                   WHERE id=%s AND status='pending'""", (code, turn_id),
            )
        raise HTTPException(502, detail={"code":code}) from exc


@router.post("/{session_id}/messages/stream")
def stream_message(session_id: UUID, data: NewMessage,
                         account: Annotated[dict, Depends(auth.current_account)]):
    events = Queue()

    def execute():
        token = progress.listen(lambda event: events.put(("progress", event)))
        try:
            result = send_message(session_id, data, account)
            events.put(("result", result))
        except HTTPException as exc:
            code = exc.detail.get("code", "AI_UNAVAILABLE") if isinstance(exc.detail, dict) else "AI_UNAVAILABLE"
            events.put(("error", {"status": exc.status_code, "code": code}))
        except Exception:
            events.put(("error", {"status": 502, "code": "AI_UNAVAILABLE"}))
        finally:
            progress.stop(token)

    def stream():
        Thread(target=execute, daemon=True).start()
        while True:
            kind, payload = events.get()
            yield f"event: {kind}\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"
            if kind in ("result", "error"):
                break

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

@router.post("/{session_id}/report/{fmt}")
def download_report(session_id: UUID, store_id: UUID, fmt: Literal["pdf", "docx", "json"],
                    account: Annotated[dict, Depends(auth.current_account)], use_saved_evidence: bool = False, metadata: bool = False):
    from . import report_artifacts, report_commands

    # The shared authorization service uses PostgreSQL row locks. Keep that
    # transaction separate from the strictly read-only report data snapshot.
    with auth.connection() as permissions, auth.connection() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        # Establish the snapshot before checking permissions for its turns.
        conn.execute("SELECT pg_current_snapshot()")
        session = load_session(conn, session_id, account["id"], require_store=False)
        if session["mode"] != "merchant" or session["store_id"] != store_id:
            raise not_found()
        required, actions = report_artifacts.snapshot_scope(conn, session_id)
        report_artifacts.check_scope(permissions, account["id"], store_id, required, actions)
        history = visible_history(conn, session_id, account, permissions=permissions, analysis_only=True)
        if not history["messages"]:
            raise HTTPException(409,detail={"code":"AI_REPORT_EMPTY"})
    try:
        with auth.connection() as conn, conn.transaction():
            plan = report_commands.SaveRequest(target="current_analysis", selection="explicit", formats=[fmt])
            card, _ = report_artifacts.save_request(conn, session_id, account["id"], store_id,
                history["messages"], required, actions, plan, fallback=use_saved_evidence)
            if metadata:
                return card
            file = conn.execute("""SELECT filename,content FROM crm_ai_saved_report_files
                WHERE report_id=%s AND format=%s""", (card["report_id"],fmt)).fetchone()
            return report_artifacts.file_response(file,fmt)
    except HTTPException:
        raise
    except Exception as exc:
        # Log only the failure category. Upstream bodies can contain private material.
        import logging
        detail = str(exc) if type(exc) is ValueError and str(exc) in {
            "invalid report prose", "missing evidence", "missing strategy evidence",
            "report model unavailable", "incomplete report", "empty conversation",
        } else type(exc).__name__
        logging.getLogger("uvicorn.error").warning("Merchant report generation failed (%s)", detail)
        raise HTTPException(503, detail={"code":"AI_REPORT_UNAVAILABLE"}) from None
