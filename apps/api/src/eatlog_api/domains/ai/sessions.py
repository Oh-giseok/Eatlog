"""Server-owned, 30-day AI conversations. Legacy /ai/chat stays stateless."""

import hashlib
import json
from queue import Queue
from threading import Thread
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from eatlog_api import auth
from .agent import respond
from . import audit
from . import progress, write_preview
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
    answer_mode: Literal["auto", "realistic", "balanced", "creative"] = "auto"
    screen_context: ScreenContext | None = None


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
                 AND (x.mode='customer' OR EXISTS (
                   SELECT 1 FROM store_staff ss JOIN stores s ON s.id=ss.store_id
                   WHERE ss.account_id=%s AND ss.store_id=x.store_id
                     AND ss.status='active' AND ss.ended_at IS NULL AND s.status='active'))
               ORDER BY x.created_at DESC,x.id LIMIT 100""",
            (account["id"], account["id"]),
        ).fetchall()
        return [session_view(row) for row in rows]


@router.get("/{session_id}/messages")
def list_messages(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn, session_id, account["id"])
        messages = conn.execute(
            """SELECT m.id,m.sequence,m.role,m.content,m.created_at,
                      CASE WHEN m.role='assistant' THEN t.response_json->'store_cards' END AS store_cards,
                      CASE WHEN m.role='assistant' THEN t.response_json->'read_views' END AS read_views,
                      CASE WHEN m.role='assistant' THEN t.response_json->'confirmations' END AS confirmations
               FROM ai_messages m LEFT JOIN ai_turns t ON t.id=m.turn_id
               WHERE m.session_id=%s ORDER BY m.sequence""", (session_id,),
        ).fetchall()
        if session['mode'] == 'merchant' and any(row.get('confirmations') for row in messages):
            from ..store_reservation_writes import authorize_manager
            try:
                authorize_manager(conn, account['id'], session['store_id'])
            except HTTPException as exc:
                if exc.status_code != 403:
                    raise
                messages = [{**row, 'confirmations': []} for row in messages]
        return {"session": session_view(session), "messages": messages}


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        # Former staff may still delete their own conversation after access is revoked.
        load_session(conn, session_id, account["id"], lock=True, require_store=False)
        conn.execute("DELETE FROM ai_sessions WHERE id=%s", (session_id,))


def request_digest(data: NewMessage) -> str:
    serialized = json.dumps(data.model_dump(mode="json", exclude={"request_key"}),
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
                    from ..store_reservation_writes import authorize_manager
                    authorize_manager(conn, account['id'], session['store_id'])
                return response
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
        history = list(reversed(conn.execute(
            """SELECT role,content FROM ai_messages WHERE session_id=%s
               ORDER BY sequence DESC LIMIT 10""", (session_id,),
        ).fetchall()))
        turn_id = uuid4()
        conn.execute(
            """INSERT INTO ai_turns(id,session_id,request_key,request_digest,status)
               VALUES (%s,%s,%s,%s,'pending')""",
            (turn_id, session_id, data.request_key, digest),
        )
    try:
        with write_preview.preview_scope(session_id, account["id"], session["mode"], session["store_id"]):
            result = audit.run(respond, data.message, [], session["mode"], account["id"],
                               session["store_id"], data.screen_context, data.answer_mode,
                               trusted_history=history)
        if not result.get("answer") or len(result["answer"]) > 10000:
            raise HTTPException(502, detail={"code": "AI_UNAVAILABLE"})
        with auth.connection() as conn, conn.transaction():
            load_session(conn, session_id, account["id"], lock=True)
            if session['mode'] == 'merchant' and result.get('confirmations'):
                from ..store_reservation_writes import authorize_manager
                authorize_manager(conn, account['id'], session['store_id'])
            turn = conn.execute("SELECT status FROM ai_turns WHERE id=%s FOR UPDATE",
                                (turn_id,)).fetchone()
            if not turn or turn["status"] != "pending":
                raise HTTPException(409, detail={"code": "AI_TURN_INTERRUPTED"})
            next_sequence = conn.execute(
                "SELECT coalesce(max(sequence),0)+1 AS seq FROM ai_messages WHERE session_id=%s",
                (session_id,),
            ).fetchone()["seq"]
            conn.execute(
                """INSERT INTO ai_messages(id,session_id,turn_id,sequence,role,content)
                   VALUES (%s,%s,%s,%s,'user',%s),(%s,%s,%s,%s,'assistant',%s)""",
                (uuid4(), session_id, turn_id, next_sequence, data.message,
                 uuid4(), session_id, turn_id, next_sequence + 1, result["answer"]),
            )
            response = {"session_id": session_id, "turn_id": turn_id, **result}
            conn.execute(
                """UPDATE ai_turns SET status='completed',response_json=%s::jsonb,
                      completed_at=now() WHERE id=%s AND status='pending'""",
                (json.dumps(response, ensure_ascii=False, default=str), turn_id),
            )
            return response
    except HTTPException as exc:
        code = exc.detail.get("code", "AI_UNAVAILABLE") if isinstance(exc.detail, dict) else "AI_UNAVAILABLE"
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                """UPDATE ai_turns SET status='failed',error_code=%s,error_status=%s,
                      completed_at=now() WHERE id=%s AND status='pending'""",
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
