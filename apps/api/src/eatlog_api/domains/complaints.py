"""C12/M11 complaints, with customer-visible replies separated from internal notes."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from eatlog_api import auth
from .demo_feedback import reply_to_complaint
from eatlog_api.domains.store_crm import can_read_customer_profiles, customer_profiles
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(tags=["complaints"])


class ComplaintRequest(BaseModel):
    store_id: UUID
    visit_id: UUID | None = None
    reservation_id: UUID | None = None
    request_key: UUID
    subject: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=4000)


class MessageRequest(BaseModel):
    request_key: UUID
    visibility: Literal["public", "internal"]
    body: str = Field(min_length=1, max_length=4000)


def clean(value: str, field: str) -> str:
    result = value.strip()
    if not result:
        raise HTTPException(422, detail={"code": f"{field}_REQUIRED"})
    return result


def customer_detail(conn, complaint_id: UUID, account_id: UUID) -> dict:
    row = conn.execute(
        """SELECT id,store_id,visit_id,reservation_id,subject,body,status,resolved_at,created_at
           FROM complaints WHERE id=%s AND submitted_by_account_id=%s""",
        (complaint_id, account_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "COMPLAINT_NOT_FOUND"})
    messages = conn.execute(
        """SELECT id,author_account_id,body,published_at
           FROM complaint_messages WHERE complaint_id=%s AND visibility='public'
           ORDER BY published_at,id""", (complaint_id,),
    ).fetchall()
    return {**row, "public_replies": messages}


@router.post("/customer/me/complaints", status_code=201)
def create_complaint(
    request: ComplaintRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    subject, body = clean(request.subject, "SUBJECT"), clean(request.body, "BODY")
    if request.visit_id and request.reservation_id:
        raise HTTPException(422, detail={"code": "COMPLAINT_CONTEXT_CONFLICT"})
    with auth.service_connection() as conn, conn.transaction():
        old = conn.execute(
            """SELECT id,store_id,visit_id,reservation_id,subject,body FROM complaints
               WHERE submitted_by_account_id=%s AND request_key=%s""",
            (account["id"], request.request_key),
        ).fetchone()
        if old:
            if (old["store_id"], old["visit_id"], old["reservation_id"], old["subject"], old["body"]) != (
                request.store_id, request.visit_id, request.reservation_id, subject, body,
            ):
                raise HTTPException(409, detail={"code": "COMPLAINT_REQUEST_KEY_CONFLICT"})
            return customer_detail(conn, old["id"], account["id"])
        store = conn.execute(
            "SELECT is_published FROM stores WHERE id=%s AND status='active'",
            (request.store_id,),
        ).fetchone()
        if store is None or (not store["is_published"] and request.visit_id is None and request.reservation_id is None):
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        if request.visit_id is not None:
            owned = conn.execute(
                """SELECT 1 FROM visit_customers vc JOIN visits v
                     ON (v.id,v.store_id)=(vc.visit_id,vc.store_id)
                   WHERE vc.visit_id=%s AND vc.store_id=%s
                     AND vc.account_id_at_confirmation=%s AND v.arrived_at IS NOT NULL""",
                (request.visit_id, request.store_id, account["id"]),
            ).fetchone()
            if not owned:
                raise HTTPException(404, detail={"code": "VISIT_NOT_FOUND"})
        if request.reservation_id is not None:
            owned = conn.execute(
                """SELECT 1 FROM reservations WHERE id=%s AND store_id=%s
                     AND booked_by_account_id=%s""",
                (request.reservation_id, request.store_id, account["id"]),
            ).fetchone()
            if not owned:
                raise HTTPException(404, detail={"code": "RESERVATION_NOT_FOUND"})
        complaint_id = uuid4()
        created = conn.execute(
            """INSERT INTO complaints
               (id,store_id,submitted_by_account_id,visit_id,reservation_id,request_key,subject,body)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (submitted_by_account_id,request_key) DO NOTHING RETURNING id""",
            (complaint_id, request.store_id, account["id"], request.visit_id, request.reservation_id,
             request.request_key, subject, body),
        ).fetchone()
        if created is None:
            old = conn.execute(
                """SELECT id,store_id,visit_id,reservation_id,subject,body FROM complaints
                   WHERE submitted_by_account_id=%s AND request_key=%s""",
                (account["id"], request.request_key),
            ).fetchone()
            if (old["store_id"], old["visit_id"], old["reservation_id"], old["subject"], old["body"]) != (
                request.store_id, request.visit_id, request.reservation_id, subject, body,
            ):
                raise HTTPException(409, detail={"code": "COMPLAINT_REQUEST_KEY_CONFLICT"})
            return customer_detail(conn, old["id"], account["id"])
        conn.execute(
            """INSERT INTO complaint_events(id,complaint_id,actor_account_id,event_type,to_status)
               VALUES (%s,%s,%s,'created','open')""",
            (uuid4(), complaint_id, account["id"]),
        )
        reply_to_complaint(conn, request.store_id, complaint_id, subject, body)
        return customer_detail(conn, complaint_id, account["id"])


@router.get("/customer/me/complaints")
def list_my_complaints(account: Annotated[dict, Depends(auth.current_account)]) -> list[dict]:
    with auth.connection() as conn:
        return conn.execute(
            """SELECT id,store_id,visit_id,reservation_id,subject,status,resolved_at,created_at
               FROM complaints WHERE submitted_by_account_id=%s
               ORDER BY created_at DESC,id LIMIT 100""", (account["id"],),
        ).fetchall()


@router.get("/customer/me/complaints/{complaint_id}")
def get_my_complaint(
    complaint_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.connection() as conn:
        return customer_detail(conn, complaint_id, account["id"])


@router.get("/stores/{store_id}/complaints")
def list_store_complaints(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "complaints.read")
        rows = conn.execute(
            """SELECT id,store_id,submitted_by_account_id,visit_id,reservation_id,subject,status,
                      resolved_at,created_at FROM complaints WHERE store_id=%s
               ORDER BY created_at DESC,id LIMIT 100""", (store_id,),
        ).fetchall()
        profiles = customer_profiles(conn, store_id, [row["submitted_by_account_id"] for row in rows]) if can_read_customer_profiles(staff) else {}
        read_ids = {row["complaint_id"] for row in conn.execute(
            "SELECT complaint_id FROM store_complaint_reads WHERE store_id=%s AND account_id=%s",
            (store_id, account["id"]),
        ).fetchall()}
        return [{**row, "customer_profile": profiles.get(row["submitted_by_account_id"]),
                 "is_unread": row["id"] not in read_ids} for row in rows]


@router.get("/stores/{store_id}/complaints/{complaint_id}")
def get_store_complaint(
    store_id: UUID, complaint_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "complaints.read")
        row = conn.execute(
            """SELECT id,store_id,submitted_by_account_id,visit_id,reservation_id,subject,body,status,
                      resolved_at,created_at FROM complaints WHERE id=%s AND store_id=%s""",
            (complaint_id, store_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "COMPLAINT_NOT_FOUND"})
        messages = conn.execute(
            """SELECT id,author_account_id,visibility,body,published_at,created_at
               FROM complaint_messages WHERE complaint_id=%s ORDER BY created_at,id""",
            (complaint_id,),
        ).fetchall()
        profile = customer_profiles(conn, store_id, [row["submitted_by_account_id"]]).get(row["submitted_by_account_id"]) if can_read_customer_profiles(staff) else None
        return {**row, "messages": messages, "customer_profile": profile}


@router.post("/stores/{store_id}/complaints/{complaint_id}/messages", status_code=201)
def add_store_message(
    store_id: UUID, complaint_id: UUID, request: MessageRequest,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    body = clean(request.body, "BODY")
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "complaints.manage")
        complaint = conn.execute(
            "SELECT id FROM complaints WHERE id=%s AND store_id=%s FOR UPDATE",
            (complaint_id, store_id),
        ).fetchone()
        if complaint is None:
            raise HTTPException(404, detail={"code": "COMPLAINT_NOT_FOUND"})
        row = conn.execute(
            """INSERT INTO complaint_messages
               (id,complaint_id,author_account_id,request_key,visibility,body,published_at)
               VALUES (%s,%s,%s,%s,%s,%s,
                       CASE WHEN %s='public' THEN statement_timestamp() ELSE NULL END)
               ON CONFLICT (complaint_id,author_account_id,request_key) DO NOTHING
               RETURNING id,author_account_id,visibility,body,published_at,created_at""",
            (uuid4(), complaint_id, account["id"], request.request_key,
             request.visibility, body, request.visibility),
        ).fetchone()
        if row is None:
            row = conn.execute(
                """SELECT id,author_account_id,visibility,body,published_at,created_at
                   FROM complaint_messages WHERE complaint_id=%s AND author_account_id=%s
                     AND request_key=%s""",
                (complaint_id, account["id"], request.request_key),
            ).fetchone()
            if row["visibility"] != request.visibility or row["body"] != body:
                raise HTTPException(409, detail={"code": "COMPLAINT_MESSAGE_KEY_CONFLICT"})
        return row


@router.post("/stores/{store_id}/complaints/{complaint_id}/resolve")
def resolve_complaint(
    store_id: UUID, complaint_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "complaints.manage")
        row = conn.execute(
            "SELECT id,status FROM complaints WHERE id=%s AND store_id=%s FOR UPDATE",
            (complaint_id, store_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "COMPLAINT_NOT_FOUND"})
        if row["status"] != "resolved":
            conn.execute(
                """UPDATE complaints SET status='resolved',resolved_at=statement_timestamp()
                   WHERE id=%s AND store_id=%s""", (complaint_id, store_id),
            )
            conn.execute(
                """INSERT INTO complaint_events
                   (id,complaint_id,actor_account_id,event_type,from_status,to_status)
                   VALUES (%s,%s,%s,'resolved','open','resolved')""",
                (uuid4(), complaint_id, account["id"]),
            )
        return conn.execute(
            "SELECT id,store_id,status,resolved_at FROM complaints WHERE id=%s AND store_id=%s",
            (complaint_id, store_id),
        ).fetchone()
