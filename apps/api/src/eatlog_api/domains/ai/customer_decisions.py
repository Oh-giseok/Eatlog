"""Customer decisions are durable parts of completed turns, locked with the business write."""
from hashlib import sha256
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from ... import auth
from ..booking import booking_schedule
from . import customer_record_actions as records
from .sessions import load_session
from .write_executor import _invoke_shared_service
from .write_prepare import prepare_customer_write, prepare_merchant_write
from ..store_reservation_writes import authorize_manager
from ..store_visit_writes import authorize
from . import merchant_settings, merchant_records, staff_customer_forms
from .write_schemas import validate_write_request

router = APIRouter(prefix="/ai/sessions", tags=["ai"])


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirm", "cancel"]
    store_id: UUID | None = None


def target(conn, account_id, proposal):
    if hasattr(proposal, "request"):
        return proposal.request.store_id
    if hasattr(proposal, "reservation_id"):
        row = conn.execute("SELECT store_id FROM reservations WHERE id=%s AND booked_by_account_id=%s",
                           (proposal.reservation_id, account_id)).fetchone()
    else:
        row = conn.execute("SELECT store_id FROM waitlist_entries WHERE id=%s AND requested_by_account_id=%s",
                           (proposal.entry_id, account_id)).fetchone()
    if not row:
        raise HTTPException(404, detail={"code": "AI_TARGET_NOT_FOUND"})
    return row["store_id"]


def snapshot(conn, request, account_id, session_id):
    if request.get("action") == "create_review":
        return staff_customer_forms.snapshot(conn,request,account_id,session_id,None)
    if request.get("action") in records.ACTIONS:
        return records.snapshot(conn, request, account_id)
    proposal = validate_write_request("customer", request)
    store_id = target(conn, account_id, proposal)
    # All booking writers use this same store lock.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    preview = prepare_customer_write(account_id, session_id, request)
    policy = None
    if proposal.action in ("create_reservation", "submit_waitlist"):
        policy = str(booking_schedule.active_policy_id(conn, store_id))
    zone = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"]
    return preview, {"store_id": str(store_id), "policy_id": policy, "timezone": zone}


def authorize_action(conn, account_id, store_id, action):
    if action == "update_note":
        authorize(conn,account_id,store_id,"crm.notes.read")
    if action in merchant_records.ACTIONS:
        return merchant_records.check_access(conn,account_id,store_id,merchant_records.ACTIONS[action][0])
    if action in merchant_settings.BENEFIT_PERMISSIONS:
        return authorize(conn, account_id, store_id, merchant_settings.BENEFIT_PERMISSIONS[action])
    if action in merchant_settings.MESSAGES:
        authorize(conn,account_id,store_id,"stores.settings.read")
        return authorize(conn, account_id, store_id, "stores.settings.manage")
    return authorize_manager(conn, account_id, store_id)


def merchant_snapshot(conn, request, account_id, session_id, store_id):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    authorize_action(conn, account_id, store_id, request["action"])
    if request.get("action") == "create_phone_reservation":
        return staff_customer_forms.snapshot(conn,request,account_id,session_id,store_id)
    preview = prepare_merchant_write(account_id, session_id, request)
    for key in ("before", "after"):
        if isinstance(preview.get(key), dict):
            preview[key].pop("customer_name", None)
    zone = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()["timezone"]
    return preview, {"store_id": str(store_id), "timezone": zone}


def issue(conn, response, request, account_id, session_id, turn_id, store_id=None):
    with auth.share_service_transaction(conn):
        if store_id is None:
            preview, scope = snapshot(conn, request, account_id, session_id)
        else:
            preview, scope = merchant_snapshot(conn, request, account_id, session_id, store_id)
    if response["confirmations"] != [preview]:
        raise HTTPException(409, detail={"code": "AI_PREVIEW_CHANGED"})
    now = conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"]
    response["_customer_decision"] = {"request": request, "scope": scope, "snapshot": preview}
    response["confirmations"] = [{**preview, "confirmation_id": str(turn_id), "execution_available": True,
                                  "state": "pending", "timezone": scope.get("timezone", "Asia/Seoul"), "expires_at": (now + timedelta(minutes=5)).isoformat()}]


SUCCESS_MESSAGES = {
    "create_review":"리뷰가 등록되었습니다!", "create_phone_reservation":"전화 예약이 등록되었습니다!",
    **merchant_settings.MESSAGES,
    **{k:v[1] for k,v in merchant_records.ACTIONS.items()},
    "create_reservation": "예약이 확정되었습니다!", "change_reservation": "예약이 변경되었습니다.",
    "cancel_reservation": "예약이 취소되었습니다.", "submit_waitlist": "웨이팅 신청이 완료되었습니다.",
    "cancel_waitlist": "웨이팅이 취소되었습니다.", "submit_inquiry": "문의가 접수되었습니다.",
    "edit_review": "리뷰가 수정되었습니다.", "delete_review": "리뷰가 삭제되었습니다.",
    "staff_cancel_reservation": "예약이 취소되었습니다.", "staff_cancel_waitlist": "웨이팅이 취소되었습니다.",
    "call_waitlist": "웨이팅 고객을 호출했습니다.", "recall_waitlist": "웨이팅 고객을 재호출했습니다.",
    "admit_waitlist": "웨이팅 고객 입장이 완료되었습니다.", "admit_reservation": "예약 고객 입장이 완료되었습니다.",
    "read_notification": "알림을 읽음 처리했습니다.",
}


def append_completion(conn, session_id, card):
    """The caller holds the session and approval locks until the business write commits."""
    message = card["message"]
    views = []
    if card["action"] == "create_reservation":
        views.append({"kind": "reservation_completed", **card["receipt"], "timezone": card["timezone"]})
    updated_view = (card.get("receipt") or {}).pop("updated_view", None)
    if updated_view:
        views.append(updated_view)
    turn_id = uuid4()
    conn.execute("""INSERT INTO ai_turns(id, session_id, request_key, request_digest, status, response_json, completed_at)
                    VALUES (%s,%s,%s,%s,'completed',%s,clock_timestamp())""",
                 (turn_id, session_id, uuid4(), sha256(card["confirmation_id"].encode()).hexdigest(),
                  Jsonb({"answer": message, "read_views": views})))
    conn.execute("""INSERT INTO ai_messages(id,session_id,turn_id,sequence,role,content)
                    SELECT %s,%s,%s,coalesce(max(sequence),0)+1,'assistant',%s
                    FROM ai_messages WHERE session_id=%s""", (uuid4(),session_id,turn_id,message,session_id))


def finish(conn, turn_id, data, state):
    card = data["confirmations"][0]
    card.update(state=state, execution_available=False)
    data.pop("_slots", None)
    if card["action"] == "create_phone_reservation":
        data["_customer_decision"]["request"].pop("sealed_contact", None)
    outcomes = {"failed": "업무 요청이 처리되지 않았어요. 대상과 입력 내용을 확인해 주세요.",
                "completed": "확인하신 업무를 완료했어요.", "cancelled": "승인 요청을 철회했어요.",
                "expired": "승인 시간이 지났어요.", "changed": "조건이 달라져 다시 확인해야 해요."}
    if state == "completed":
        card["message"] = (card.get("receipt") or {}).get("summary") or SUCCESS_MESSAGES[card["action"]]
        append_completion(conn, data["session_id"], card)
    else:
        data["answer"] = card["message"] = outcomes[state]
        conn.execute("UPDATE ai_messages SET content=%s WHERE turn_id=%s AND role='assistant'",
                     (data["answer"], turn_id))
    conn.execute("UPDATE ai_turns SET response_json=%s WHERE id=%s", (Jsonb(data), turn_id))
    return card



def supersede_pending(conn, session_id):
    """Called under the session lock before a genuinely new turn is accepted."""
    rows = conn.execute("""SELECT id,response_json FROM ai_turns
                          WHERE session_id=%s AND status='completed'
                            AND response_json ? '_customer_decision'
                            AND response_json #>> '{confirmations,0,state}'='pending' FOR UPDATE""",
                        (session_id,)).fetchall()
    for row in rows:
        finish(conn, row["id"], row["response_json"], "changed")


@router.post("/{session_id}/confirmations/{turn_id}")
def decide(session_id: UUID, turn_id: UUID, decision: Decision,
           account: Annotated[dict, Depends(auth.current_account)]):
    account_id = account["id"]
    with auth.connection() as conn, conn.transaction():
        session = load_session(conn, session_id, account_id, lock=True)
        if decision.store_id != session["store_id"]:
            raise HTTPException(403, detail={"code": "AI_WRITE_DISABLED"})
        if not conn.execute("SELECT 1 FROM accounts WHERE id=%s AND status='active' FOR SHARE", (account_id,)).fetchone():
            raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
        row = conn.execute("""SELECT response_json FROM ai_turns
                            WHERE id=%s AND session_id=%s AND status='completed' FOR UPDATE""",
                           (turn_id, session_id)).fetchone()
        data = row["response_json"] if row else {}
        saved = data.get("_customer_decision")
        if not saved:
            raise HTTPException(404, detail={"code": "AI_CONFIRMATION_NOT_FOUND"})
        card = data["confirmations"][0]
        if session["mode"] == "merchant":
            authorize_action(conn, account_id, session["store_id"], card["action"])
        if card["state"] != "pending":
            return card
        now = conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"]
        if now >= datetime.fromisoformat(card["expires_at"]):
            state = "expired"
        elif decision.decision == "cancel":
            state = "cancelled"
        else:
            try:
                with conn.transaction(), auth.share_service_transaction(conn):
                    if session["mode"] == "merchant":
                        preview, scope = merchant_snapshot(conn, saved["request"], account_id, session_id, session["store_id"])
                    else:
                        preview, scope = snapshot(conn, saved["request"], account_id, session_id)
                    if preview != saved["snapshot"] or scope != saved["scope"]:
                        raise HTTPException(409, detail={"code": "AI_PREVIEW_CHANGED"})
                    if conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"] >= datetime.fromisoformat(card["expires_at"]):
                        raise HTTPException(410, detail={"code": "AI_CONFIRMATION_EXPIRED"})
                    if card["action"] in {"create_review","create_phone_reservation"}:
                        card["receipt"] = staff_customer_forms.execute(conn,saved["request"],account_id,session["store_id"],turn_id)
                    elif session["mode"] == "merchant" and card["action"] in merchant_records.ACTIONS:
                        card["receipt"] = merchant_records.execute(session["store_id"],account_id,saved["request"],turn_id,preview=preview)
                    elif session["mode"] == "merchant" and card["action"] in merchant_settings.MESSAGES:
                        card["receipt"] = merchant_settings.execute(conn, session["store_id"], account_id, saved["request"], turn_id)
                    elif saved["request"]["action"] in records.ACTIONS:
                        card["receipt"] = records.execute(saved["request"], account_id, turn_id, preview)
                    else:
                        result = _invoke_shared_service(account_id, session["mode"], session["store_id"], saved["request"], preview)
                        card["receipt"] = {k: v for k, v in result.model_dump(mode="json").items()
                                           if k in ("status", "party_size", "scheduled_start", "queue_number", "position")}
                        if card["action"] == "create_reservation":
                            card["receipt"].update(store_name=result.store_name, table_label=preview["after"]["table_label"])
                state = "completed"
            except HTTPException as exc:
                if exc.status_code >= 500:
                    raise
                if exc.status_code == 410:
                    state = "expired"
                elif exc.status_code in (404, 409):
                    state = "changed"
                else:
                    state = "failed"
        return finish(conn, turn_id, data, state)
