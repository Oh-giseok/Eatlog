"""One evidence-backed review per confirmed visit, including soft deletion."""

import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from eatlog_api import auth
from .demo_feedback import reply_to_review
from eatlog_api.domains.review_media import owns_visit
from eatlog_api.domains.store_crm import can_read_customer_profiles, customer_profiles
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(tags=["reviews"])


class ReviewWrite(BaseModel):
    request_key: UUID
    rating: int = Field(ge=1, le=5)
    body: str = Field(min_length=1, max_length=4000)
    receipt_asset_id: UUID
    photo_asset_ids: list[UUID] = Field(min_length=1, max_length=8)


def clean_body(body: str) -> str:
    value = body.strip()
    if not value:
        raise HTTPException(422, detail={"code": "REVIEW_BODY_REQUIRED"})
    return value


def detail(conn, review_id: UUID, *, include_receipt: bool = False) -> dict:
    row = conn.execute(
        """SELECT id,store_id,visit_id,account_id,rating,body,status,created_at,updated_at,deleted_at
           FROM reviews WHERE id=%s""", (review_id,),
    ).fetchone()
    media = conn.execute(
        """SELECT asset_id,kind,position FROM review_media WHERE review_id=%s
           ORDER BY kind,position""", (review_id,),
    ).fetchall()
    reply = conn.execute(
        """SELECT id,body,created_at,updated_at FROM review_replies
           WHERE review_id=%s AND status='published'""", (review_id,),
    ).fetchone()
    return {**row, "media": [m for m in media if include_receipt or m["kind"] != "receipt"],
            "store_reply": reply}


def validate_assets(conn, account_id: UUID, store_id: UUID, visit_id: UUID,
                    data: ReviewWrite):
    ids = [data.receipt_asset_id, *data.photo_asset_ids]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, detail={"code": "REVIEW_DUPLICATE_IMAGE"})
    rows = conn.execute(
        """SELECT ru.asset_id FROM review_uploads ru JOIN media_assets a
             ON (a.id,a.store_id)=(ru.asset_id,ru.store_id)
           WHERE ru.asset_id=ANY(%s) AND ru.account_id=%s AND ru.store_id=%s
             AND ru.visit_id=%s AND a.status='ready'
             AND (a.expires_at IS NULL OR a.expires_at>now())""",
        (ids, account_id, store_id, visit_id),
    ).fetchall()
    if {r["asset_id"] for r in rows} != set(ids):
        raise HTTPException(422, detail={"code": "REVIEW_IMAGE_INVALID"})
    taken = conn.execute("SELECT 1 FROM review_media WHERE asset_id=ANY(%s)", (ids,)).fetchone()
    if taken:
        raise HTTPException(409, detail={"code": "REVIEW_IMAGE_ALREADY_USED"})


def attach_media(conn, review_id: UUID, store_id: UUID, data: ReviewWrite):
    for kind, position, asset_id in [("receipt", 0, data.receipt_asset_id)] + [
        ("visit_photo", i, value) for i, value in enumerate(data.photo_asset_ids)
    ]:
        conn.execute(
            """INSERT INTO review_media(id,review_id,store_id,asset_id,kind,position)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (uuid4(), review_id, store_id, asset_id, kind, position),
        )
    conn.execute("UPDATE media_assets SET expires_at=NULL WHERE id=ANY(%s)",
                 ([data.receipt_asset_id, *data.photo_asset_ids],))


def revision(conn, review_id: UUID, account_id: UUID, event: str, data: ReviewWrite):
    conn.execute(
        """INSERT INTO review_revisions
           (id,review_id,edited_by_account_id,request_key,event_type,rating,
            body_snapshot,receipt_asset_id,photo_asset_ids)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
        (uuid4(), review_id, account_id, data.request_key, event, data.rating,
         clean_body(data.body), data.receipt_asset_id,
         json.dumps([str(item) for item in data.photo_asset_ids])),
    )


@router.post("/customer/me/visits/{visit_id}/review", status_code=201)
def create_review(visit_id: UUID, data: ReviewWrite,
                  account: Annotated[dict, Depends(auth.current_account)]):
    body = clean_body(data.body)
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (visit_id,))
        visit = conn.execute("SELECT store_id FROM visits WHERE id=%s", (visit_id,)).fetchone()
        if not visit or not owns_visit(conn, account["id"], visit["store_id"], visit_id):
            raise HTTPException(404, detail={"code": "VISIT_NOT_FOUND"})
        existing = conn.execute("SELECT * FROM reviews WHERE visit_id=%s", (visit_id,)).fetchone()
        if existing:
            if existing["account_id"] == account["id"] and existing["request_key"] == data.request_key:
                old_media = conn.execute("SELECT asset_id,kind FROM review_media WHERE review_id=%s",
                                         (existing["id"],)).fetchall()
                if (existing["rating"] != data.rating or existing["body"] != body
                    or {m["asset_id"] for m in old_media} !=
                       {data.receipt_asset_id, *data.photo_asset_ids}):
                    raise HTTPException(409, detail={"code": "REVIEW_REQUEST_KEY_CONFLICT"})
                return detail(conn, existing["id"], include_receipt=True)
            raise HTTPException(409, detail={"code": "VISIT_ALREADY_REVIEWED"})
        validate_assets(conn, account["id"], visit["store_id"], visit_id, data)
        review_id = uuid4()
        conn.execute(
            """INSERT INTO reviews(id,account_id,store_id,visit_id,request_key,rating,body)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (review_id, account["id"], visit["store_id"], visit_id,
             data.request_key, data.rating, body),
        )
        attach_media(conn, review_id, visit["store_id"], data)
        revision(conn, review_id, account["id"], "created", data)
        reply_to_review(conn, visit["store_id"], review_id, data.rating)
        return detail(conn, review_id, include_receipt=True)


@router.get("/customer/me/reviews")
def my_reviews(account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn:
        ids = conn.execute("SELECT id FROM reviews WHERE account_id=%s ORDER BY created_at DESC",
                           (account["id"],)).fetchall()
        return [detail(conn, row["id"], include_receipt=True) for row in ids]


@router.put("/customer/me/reviews/{review_id}")
def edit_review(review_id: UUID, data: ReviewWrite,
                account: Annotated[dict, Depends(auth.current_account)]):
    body = clean_body(data.body)
    with auth.service_connection() as conn, conn.transaction():
        review = conn.execute("SELECT * FROM reviews WHERE id=%s FOR UPDATE", (review_id,)).fetchone()
        if not review or review["account_id"] != account["id"]:
            raise HTTPException(404, detail={"code": "REVIEW_NOT_FOUND"})
        old = conn.execute("""SELECT event_type,rating,body_snapshot,receipt_asset_id,photo_asset_ids
                              FROM review_revisions WHERE review_id=%s AND request_key=%s""",
                           (review_id, data.request_key)).fetchone()
        if old:
            if (old["event_type"] != "edited" or old["rating"] != data.rating
                or old["body_snapshot"] != body or old["receipt_asset_id"] != data.receipt_asset_id
                or old["photo_asset_ids"] != [str(value) for value in data.photo_asset_ids]):
                raise HTTPException(409, detail={"code": "REVIEW_REQUEST_KEY_CONFLICT"})
            return detail(conn, review_id, include_receipt=True)
        if review["status"] != "published":
            raise HTTPException(409, detail={"code": "REVIEW_DELETED"})
        current_media = conn.execute("SELECT asset_id FROM review_media WHERE review_id=%s",
                                     (review_id,)).fetchall()
        previous = [row["asset_id"] for row in current_media]
        conn.execute("DELETE FROM review_media WHERE review_id=%s", (review_id,))
        validate_assets(conn, account["id"], review["store_id"], review["visit_id"], data)
        attach_media(conn, review_id, review["store_id"], data)
        conn.execute("UPDATE reviews SET rating=%s,body=%s,updated_at=now() WHERE id=%s",
                     (data.rating, body, review_id))
        revision(conn, review_id, account["id"], "edited", data)
        # Old evidence remains in the revision audit; the media asset is kept on disk.
        conn.execute("UPDATE media_assets SET expires_at=NULL WHERE id=ANY(%s)", (previous,))
        return detail(conn, review_id, include_receipt=True)


@router.delete("/customer/me/reviews/{review_id}")
def delete_review(review_id: UUID, request_key: UUID,
                  account: Annotated[dict, Depends(auth.current_account)]):
    with auth.service_connection() as conn, conn.transaction():
        review = conn.execute("SELECT * FROM reviews WHERE id=%s FOR UPDATE", (review_id,)).fetchone()
        if not review or review["account_id"] != account["id"]:
            raise HTTPException(404, detail={"code": "REVIEW_NOT_FOUND"})
        old = conn.execute("SELECT event_type FROM review_revisions WHERE review_id=%s AND request_key=%s",
                           (review_id, request_key)).fetchone()
        if old:
            if old["event_type"] != "deleted":
                raise HTTPException(409, detail={"code": "REVIEW_REQUEST_KEY_CONFLICT"})
            return detail(conn, review_id, include_receipt=True)
        if review["status"] == "deleted":
            raise HTTPException(409, detail={"code": "REVIEW_DELETED"})
        media = conn.execute("SELECT asset_id,kind FROM review_media WHERE review_id=%s",
                             (review_id,)).fetchall()
        snapshot = ReviewWrite(request_key=request_key, rating=review["rating"],
                               body=review["body"],
                               receipt_asset_id=next(m["asset_id"] for m in media if m["kind"] == "receipt"),
                               photo_asset_ids=[m["asset_id"] for m in media if m["kind"] == "visit_photo"])
        conn.execute("UPDATE reviews SET status='deleted',deleted_at=now(),updated_at=now() WHERE id=%s",
                     (review_id,))
        revision(conn, review_id, account["id"], "deleted", snapshot)
        return detail(conn, review_id, include_receipt=True)


@router.get("/customer/stores/{store_id}/reviews")
def public_reviews(store_id: UUID):
    with auth.connection() as conn:
        store = conn.execute("SELECT 1 FROM stores WHERE id=%s AND status='active' AND is_published",
                             (store_id,)).fetchone()
        if not store:
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        ids = conn.execute("SELECT id FROM reviews WHERE store_id=%s AND status='published' ORDER BY created_at DESC LIMIT 100",
                           (store_id,)).fetchall()
        return [{key: value for key, value in detail(conn, row["id"]).items()
                 if key in {"id", "store_id", "rating", "body", "created_at", "updated_at", "media", "store_reply"}}
                for row in ids]


@router.get("/stores/{store_id}/reviews")
def store_reviews(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "reviews.read")
        ids = conn.execute("SELECT id FROM reviews WHERE store_id=%s ORDER BY created_at DESC LIMIT 100",
                           (store_id,)).fetchall()
        rows = [detail(conn, row["id"], include_receipt=True) for row in ids]
        profiles = customer_profiles(conn, store_id, [row["account_id"] for row in rows]) if can_read_customer_profiles(staff) else {}
        read_ids = {row["review_id"] for row in conn.execute(
            "SELECT review_id FROM store_review_reads WHERE store_id=%s AND account_id=%s",
            (store_id, account["id"]),
        ).fetchall()}
        return [{**row, "customer_profile": profiles.get(row["account_id"]),
                 "is_unread": row["status"] == "published" and row["id"] not in read_ids}
                for row in rows]
