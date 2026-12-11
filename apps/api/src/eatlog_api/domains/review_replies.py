"""Merchant replies to confirmed visit reviews, with a public read boundary."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/reviews", tags=["review-replies"])


class ReplyWrite(BaseModel):
    request_key: UUID
    body: str = Field(min_length=1, max_length=4000)


class ReplyDelete(BaseModel):
    request_key: UUID


def reply_body(value: str) -> str:
    body = value.strip()
    if not body:
        raise HTTPException(422, detail={"code": "REVIEW_REPLY_BODY_REQUIRED"})
    return body


def reply_row(conn, review_id: UUID):
    return conn.execute(
        "SELECT * FROM review_replies WHERE review_id=%s FOR UPDATE", (review_id,),
    ).fetchone()


def reply_response(row) -> dict:
    return {key: row[key] for key in ("id", "review_id", "store_id", "body", "status", "created_at", "updated_at", "deleted_at")}


def require_review(conn, store_id: UUID, review_id: UUID):
    review = conn.execute(
        "SELECT id,status FROM reviews WHERE id=%s AND store_id=%s FOR UPDATE",
        (review_id, store_id),
    ).fetchone()
    if review is None:
        raise HTTPException(404, detail={"code": "REVIEW_NOT_FOUND"})
    if review["status"] != "published":
        raise HTTPException(409, detail={"code": "REVIEW_DELETED"})


def previous_action(conn, reply_id: UUID, request_key: UUID):
    return conn.execute(
        """SELECT event_type,body_snapshot FROM review_reply_revisions
           WHERE reply_id=%s AND request_key=%s""",
        (reply_id, request_key),
    ).fetchone()


def add_revision(conn, reply_id: UUID, account_id: UUID, request_key: UUID,
                 event: str, body: str):
    conn.execute(
        """INSERT INTO review_reply_revisions
           (id,reply_id,actor_account_id,request_key,event_type,body_snapshot)
           VALUES (%s,%s,%s,%s,%s,%s)""",
        (uuid4(), reply_id, account_id, request_key, event, body),
    )


@router.post("/{review_id}/reply", status_code=201)
def create_reply(store_id: UUID, review_id: UUID, request: ReplyWrite,
                 account: Annotated[dict, Depends(auth.current_account)]):
    body = reply_body(request.body)
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reviews.manage")
        require_review(conn, store_id, review_id)
        existing = reply_row(conn, review_id)
        if existing:
            old = previous_action(conn, existing["id"], request.request_key)
            if old and old["event_type"] in {"created", "restored"} and old["body_snapshot"] == body:
                return reply_response(existing)
            if old:
                raise HTTPException(409, detail={"code": "REVIEW_REPLY_REQUEST_KEY_CONFLICT"})
            if existing["status"] == "published":
                raise HTTPException(409, detail={"code": "REVIEW_ALREADY_REPLIED"})
            row = conn.execute(
                """UPDATE review_replies SET body=%s,status='published',deleted_at=NULL,
                          updated_at=now(),author_account_id=%s WHERE id=%s RETURNING *""",
                (body, account["id"], existing["id"]),
            ).fetchone()
            add_revision(conn, existing["id"], account["id"], request.request_key,
                         "restored", body)
            return reply_response(row)
        reply_id = uuid4()
        row = conn.execute(
            """INSERT INTO review_replies(id,review_id,store_id,author_account_id,body)
               VALUES (%s,%s,%s,%s,%s) RETURNING *""",
            (reply_id, review_id, store_id, account["id"], body),
        ).fetchone()
        add_revision(conn, reply_id, account["id"], request.request_key, "created", body)
        return reply_response(row)


@router.put("/{review_id}/reply")
def edit_reply(store_id: UUID, review_id: UUID, request: ReplyWrite,
               account: Annotated[dict, Depends(auth.current_account)]):
    body = reply_body(request.body)
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reviews.manage")
        require_review(conn, store_id, review_id)
        current = reply_row(conn, review_id)
        if current is None:
            raise HTTPException(404, detail={"code": "REVIEW_REPLY_NOT_FOUND"})
        old = previous_action(conn, current["id"], request.request_key)
        if old:
            if old["event_type"] == "edited" and old["body_snapshot"] == body:
                return reply_response(current)
            raise HTTPException(409, detail={"code": "REVIEW_REPLY_REQUEST_KEY_CONFLICT"})
        if current["status"] != "published":
            raise HTTPException(409, detail={"code": "REVIEW_REPLY_DELETED"})
        row = conn.execute(
            "UPDATE review_replies SET body=%s,updated_at=now() WHERE id=%s RETURNING *",
            (body, current["id"]),
        ).fetchone()
        add_revision(conn, current["id"], account["id"], request.request_key, "edited", body)
        return reply_response(row)


@router.delete("/{review_id}/reply")
def delete_reply(store_id: UUID, review_id: UUID, request: ReplyDelete,
                 account: Annotated[dict, Depends(auth.current_account)]):
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reviews.manage")
        require_review(conn, store_id, review_id)
        current = reply_row(conn, review_id)
        if current is None:
            raise HTTPException(404, detail={"code": "REVIEW_REPLY_NOT_FOUND"})
        old = previous_action(conn, current["id"], request.request_key)
        if old:
            if old["event_type"] == "deleted":
                return reply_response(current)
            raise HTTPException(409, detail={"code": "REVIEW_REPLY_REQUEST_KEY_CONFLICT"})
        if current["status"] != "published":
            raise HTTPException(409, detail={"code": "REVIEW_REPLY_DELETED"})
        row = conn.execute(
            """UPDATE review_replies SET status='deleted',deleted_at=now(),updated_at=now()
               WHERE id=%s RETURNING *""",
            (current["id"],),
        ).fetchone()
        add_revision(conn, current["id"], account["id"], request.request_key,
                     "deleted", current["body"])
        return reply_response(row)
