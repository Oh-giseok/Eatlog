"""Server-owned, 30-day AI conversations. Legacy /ai/chat stays stateless."""

import hashlib
import json
from queue import Queue
from threading import Thread
from typing import Annotated, Literal
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from eatlog_api import auth
from .agent import respond
from . import audit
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
    answer_mode: Literal["auto", "realistic", "balanced", "data", "analysis", "strategy", "creative"] = "auto"
    screen_context: ScreenContext | None = None
    form: forms.ReviewForm | forms.PhoneForm | None = None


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
        (session_id, list(MERCHANT_SPECS)),
    ).fetchall()
    needed = {permission for row in rows for name in (row["tools_used"] or [])
              if name in MERCHANT_SPECS
              for permission in MERCHANT_SPECS[name]["permissions"]}
    for permission in sorted(needed):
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
def list_messages(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        return visible_history(conn, session_id, account)


def visible_history(conn, session_id, account, *, permissions=None):
    scope = permissions if permissions is not None else conn
    session = load_session(scope, session_id, account["id"])
    messages = conn.execute(
        """SELECT m.id,m.sequence,m.role,m.content,m.created_at,
                  CASE WHEN m.role='user' THEN t.created_at ELSE t.completed_at END AS display_at,
                  CASE WHEN m.role='assistant' THEN t.response_json->>'applied_answer_mode' END AS applied_answer_mode,
                  CASE WHEN m.role='assistant' THEN t.response_json->'_display_tools' END AS _display_tools,
                  CASE WHEN m.role='assistant' THEN t.response_json->'store_cards' END AS store_cards,
                  CASE WHEN m.role='assistant' THEN t.response_json->'read_views' END AS read_views,
                  CASE WHEN m.role='assistant' THEN t.response_json->'confirmations' END AS confirmations,
                  CASE WHEN m.role='assistant' THEN t.response_json->'ui_actions' END AS ui_actions
           FROM ai_messages m LEFT JOIN ai_turns t ON t.id=m.turn_id
           WHERE m.session_id=%s ORDER BY m.sequence""", (session_id,),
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
    return {"session": result, "messages": [presentation.visible(row) for row in messages]}


@router.post("/{session_id}/read-page")
def read_page(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
              response: Response, data: ReadPageRequest):
    """Fetch another authorized READ page without a model call or a write action."""
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn, session_id, account["id"])
        if session["mode"] != "merchant":
            raise HTTPException(403, detail={"code": "MERCHANT_SESSION_REQUIRED"})
    arguments = {"offset": data.offset}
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
    return read_views.attach_customer_labels(view, account["id"], session["store_id"])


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
    serialized = json.dumps(data.model_dump(mode="json", exclude={"request_key"} if data.form else {"request_key","form"}),
                            sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@router.post("/{session_id}/messages", status_code=201)
def send_message(session_id: UUID, data: NewMessage,
                 account: Annotated[dict, Depends(auth.current_account)]):
    digest = request_digest(data)
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn, session_id, account["id"], lock=True)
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
                return presentation.visible(response)
            if old["status"] == "failed":
                raise HTTPException(old["error_status"], detail={"code": old["error_code"]})
            raise HTTPException(409, detail={"code": "AI_TURN_IN_PROGRESS"})
        conn.execute(
            """UPDATE ai_turns SET status='failed',error_code='AI_TURN_INTERRUPTED',
                      error_status=503,completed_at=now()
               WHERE session_id=%s AND status='pending'
                 AND created_at<now()-interval '2 minutes'""", (session_id,),
        )
        if conn.execute("SELECT 1 FROM ai_turns WHERE session_id=%s AND status='pending'",
                        (session_id,)).fetchone():
            raise HTTPException(409, detail={"code": "AI_TURN_IN_PROGRESS"})
        from .customer_decisions import supersede_pending
        supersede_pending(conn, session_id)
        history_rows = list(reversed(conn.execute(
            """SELECT m.role,m.content,
                      CASE WHEN m.role='assistant' THEN t.response_json->'read_views' END AS read_views,
                      CASE WHEN m.role='assistant' THEN t.response_json->'store_cards' END AS store_cards
               FROM ai_messages m LEFT JOIN ai_turns t ON t.id=m.turn_id
               WHERE m.session_id=%s ORDER BY m.sequence DESC LIMIT 10""", (session_id,),
        ).fetchall()))
        history = [{"role": row["role"], "content": row["content"],
                    **({"read_views": row["read_views"]} if row["read_views"] else {}),
                    **({"store_cards": row["store_cards"]} if row["store_cards"] else {})}
                   for row in history_rows]
        turn_id = uuid4()
        conn.execute(
            """INSERT INTO ai_turns(id,session_id,request_key,request_digest,status)
               VALUES (%s,%s,%s,%s,'pending')""",
            (turn_id, session_id, data.request_key, digest),
        )
    try:
        with write_preview.preview_scope(session_id, account["id"], session["mode"], session["store_id"]) as captured:
            runner = respond
            if data.form:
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
                    return {"answer":"입력 내용을 확인해 주세요.", "tools_used":[], "read_views":[],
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
            return presentation.visible(response)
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
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                """UPDATE ai_turns SET status='failed',error_code='AI_UNAVAILABLE',
                      error_status=502,completed_at=now()
                   WHERE id=%s AND status='pending'""", (turn_id,),
            )
        raise HTTPException(502, detail={"code": "AI_UNAVAILABLE"}) from exc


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
                    account: Annotated[dict, Depends(auth.current_account)], use_saved_evidence: bool = False):
    from urllib.parse import quote
    import re
    from . import conversation_reports as reports, report_files

    def verify(conn):
        session = load_session(conn, session_id, account["id"])
        if session["mode"] != "merchant" or session["store_id"] != store_id:
            raise not_found()
        # History can hide a card after a role change. Export also includes prose
        # from its turn, so reject the whole export if that permission was lost.
        from ..store_visit_writes import authorize
        from .customer_decisions import authorize_action
        turns = conn.execute("""SELECT response_json->'confirmations' AS confirmations,
                    response_json->'read_views' AS views FROM ai_turns WHERE session_id=%s""",
                    (session_id,)).fetchall()
        for turn in turns:
            for card in turn["confirmations"] or []:
                authorize_action(conn, account["id"], store_id, card["action"])
            if any(v.get("kind") == "get_own_store_operations" for v in turn["views"] or []):
                authorize(conn, account["id"], store_id, "stores.settings.read")

    # The shared authorization service uses PostgreSQL row locks. Keep that
    # transaction separate from the strictly read-only report data snapshot.
    with auth.connection() as permissions, auth.connection() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        # Establish the snapshot before checking permissions for its turns.
        conn.execute("SELECT pg_current_snapshot()")
        verify(permissions)
        history = visible_history(conn, session_id, account, permissions=permissions)
        name = conn.execute("SELECT name FROM stores WHERE id=%s",(store_id,)).fetchone()["name"]
    try:
        report = reports.get_report(account["id"], session_id, store_id, name,
                                    reports.evidence(history["messages"]), use_saved_evidence=use_saved_evidence)
        payload = report_files.render(report, fmt)
    except Exception as exc:
        # Log only the failure category. Upstream bodies can contain private material.
        import logging
        detail = str(exc) if type(exc) is ValueError and str(exc) in {
            "invalid report prose", "missing evidence", "missing strategy evidence",
            "report model unavailable", "incomplete report", "empty conversation",
        } else type(exc).__name__
        logging.getLogger("uvicorn.error").warning("Merchant report generation failed (%s)", detail)
        raise HTTPException(503, detail={"code":"AI_REPORT_UNAVAILABLE"}) from None
    with auth.connection() as conn:
        verify(conn)
    title = re.sub(r"[^가-힣a-zA-Z0-9 _.-]", "", report["report_title"]).strip(" .")[:70]
    store = re.sub(r"[^가-힣a-zA-Z0-9 _.-]", "", name).strip(" .")[:50]
    day = report["created_at"][:10].replace("-", "")
    filename = f"EatLog_{store}_{title}_{day}.{fmt}"
    return Response(payload, media_type=report_files.MIME[fmt], headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe=""),
        "Cache-Control":"private, no-store", "X-Content-Type-Options":"nosniff"})
