"""Per-staff unread feedback state for the CRM."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/feedback", tags=["store-feedback"])


@router.get("/unread")
def unread_feedback(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        try:
            staff = authorize(conn, account["id"], store_id, "reviews.read")
        except HTTPException:
            staff = authorize(conn, account["id"], store_id, "complaints.read")
        permissions = staff["permissions"] if isinstance(staff["permissions"], dict) else {}
        can_review = staff["role_code"] == "owner" or permissions.get("reviews.read") is True
        can_complaint = staff["role_code"] == "owner" or permissions.get("complaints.read") is True
        reviews = conn.execute(
            """SELECT count(*) AS count FROM reviews r
               WHERE r.store_id=%s AND r.status='published' AND NOT EXISTS
                 (SELECT 1 FROM store_review_reads x WHERE x.review_id=r.id AND x.account_id=%s)""",
            (store_id, account["id"]),
        ).fetchone()["count"] if can_review else 0
        complaints = conn.execute(
            """SELECT count(*) AS count FROM complaints c
               WHERE c.store_id=%s AND NOT EXISTS
                 (SELECT 1 FROM store_complaint_reads x WHERE x.complaint_id=c.id AND x.account_id=%s)""",
            (store_id, account["id"]),
        ).fetchone()["count"] if can_complaint else 0
        return {"reviews": reviews, "complaints": complaints}


def mark_read(conn, *, store_id: UUID, account_id: UUID, source_id: UUID,
              table: str, source_table: str, id_column: str, state_clause: str = "") -> dict:
    source = conn.execute(
        f"SELECT id FROM {source_table} WHERE id=%s AND store_id=%s {state_clause}",
        (source_id, store_id),
    ).fetchone()
    if source is None:
        raise HTTPException(404, detail={"code": "FEEDBACK_NOT_FOUND"})
    row = conn.execute(
        f"""INSERT INTO {table}(store_id,account_id,{id_column}) VALUES (%s,%s,%s)
            ON CONFLICT (account_id,{id_column}) DO NOTHING RETURNING read_at""",
        (store_id, account_id, source_id),
    ).fetchone()
    if row is None:
        row = conn.execute(
            f"SELECT read_at FROM {table} WHERE account_id=%s AND {id_column}=%s",
            (account_id, source_id),
        ).fetchone()
    return {"id": source_id, "read_at": row["read_at"]}


@router.patch("/reviews/{review_id}/read")
def read_review(store_id: UUID, review_id: UUID,
                account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reviews.read")
        return mark_read(conn, store_id=store_id, account_id=account["id"], source_id=review_id,
                         table="store_review_reads", source_table="reviews", id_column="review_id",
                         state_clause="AND status='published'")


@router.patch("/complaints/{complaint_id}/read")
def read_complaint(store_id: UUID, complaint_id: UUID,
                   account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "complaints.read")
        return mark_read(conn, store_id=store_id, account_id=account["id"], source_id=complaint_id,
                         table="store_complaint_reads", source_table="complaints", id_column="complaint_id")
