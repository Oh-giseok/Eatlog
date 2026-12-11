"""Customer inbox, review and inquiry proposals. Only the decision endpoint executes them."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .. import complaints, notifications, reviews


class RecordAction(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReadNotification(RecordAction):
    action: Literal["read_notification"]
    notification_id: UUID


class SubmitInquiry(RecordAction):
    action: Literal["submit_inquiry"]
    store_id: UUID
    subject: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=4000)


class DeleteReview(RecordAction):
    action: Literal["delete_review"]
    review_id: UUID


class EditReview(RecordAction):
    action: Literal["edit_review"]
    review_id: UUID
    rating: int | None = Field(default=None, ge=1, le=5)
    body: str | None = Field(default=None, min_length=1, max_length=4000)


adapter = TypeAdapter(Annotated[ReadNotification | SubmitInquiry | DeleteReview | EditReview, Field(discriminator="action")])
ACTIONS = {"read_notification", "submit_inquiry", "delete_review", "edit_review"}


def snapshot(conn, request, account_id):
    proposal = adapter.validate_python(request)
    before = None
    if isinstance(proposal, ReadNotification):
        row = conn.execute("""SELECT n.store_id,s.name AS store_name,n.created_at,n.read_at
                             FROM notifications n JOIN stores s ON s.id=n.store_id
                             WHERE n.id=%s AND n.account_id=%s FOR UPDATE OF n""",
                           (proposal.notification_id, account_id)).fetchone()
        if not row or row["read_at"] is not None:
            raise HTTPException(409, detail={"code": "UNREAD_NOTIFICATION_REQUIRED"})
        fields = {"registered_at": row["created_at"].isoformat()}
        title = "알림 읽음 처리"
    elif isinstance(proposal, (DeleteReview, EditReview)):
        row = conn.execute("""SELECT r.store_id,s.name AS store_name,r.rating,r.body,r.status,r.updated_at
                             FROM reviews r JOIN stores s ON s.id=r.store_id
                             WHERE r.id=%s AND r.account_id=%s FOR UPDATE OF r""",
                           (proposal.review_id, account_id)).fetchone()
        if not row or row["status"] == "deleted":
            raise HTTPException(404, detail={"code": "REVIEW_NOT_FOUND"})
        fields = {"rating": row["rating"], "body": row["body"]}
        title = "내 리뷰 삭제"
        if isinstance(proposal, EditReview):
            before = dict(fields)
            if proposal.rating is not None:
                fields["rating"] = proposal.rating
            if proposal.body is not None:
                fields["body"] = reviews.clean_body(proposal.body)
            if fields == before:
                raise HTTPException(409, detail={"code": "REVIEW_UNCHANGED"})
            title = "내 리뷰 수정"
    else:
        row = conn.execute("""SELECT id AS store_id,name AS store_name FROM stores
                             WHERE id=%s AND is_published AND status='active' FOR SHARE""",
                           (proposal.store_id,)).fetchone()
        if not row:
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        fields = {"subject": complaints.clean(proposal.subject, "SUBJECT"),
                  "body": complaints.clean(proposal.body, "BODY")}
        title = "매장 문의 등록"
    scope = {"store_id": str(row["store_id"])}
    if "updated_at" in row:
        scope["version"] = row["updated_at"].isoformat()
    card = {"action": proposal.action, "title": title, "after": {"store_name": row["store_name"], **fields},
            "availability_is_snapshot": True, "confirmation_id": None, "execution_available": False}
    if before:
        card["before"] = before
    return card, scope


def execute(request, account_id, turn_id, preview):
    proposal = adapter.validate_python(request)
    account = {"id": account_id}
    if isinstance(proposal, ReadNotification):
        result = notifications.mark_notification_read(proposal.notification_id, account)
        return {"read_at": result["read_at"].isoformat()}
    if isinstance(proposal, DeleteReview):
        result = reviews.delete_review(proposal.review_id, turn_id, account)
    elif isinstance(proposal, EditReview):
        from ... import auth
        with auth.service_connection() as conn:
            assets = conn.execute("SELECT kind,asset_id FROM review_media WHERE review_id=%s ORDER BY position",
                                  (proposal.review_id,)).fetchall()
        data = reviews.ReviewWrite(request_key=turn_id, rating=preview["after"]["rating"], body=preview["after"]["body"],
                                   receipt_asset_id=next(a["asset_id"] for a in assets if a["kind"]=="receipt"),
                                   photo_asset_ids=[a["asset_id"] for a in assets if a["kind"]=="visit_photo"])
        result = reviews.edit_review(proposal.review_id, data, account)
    else:
        data = complaints.ComplaintRequest(**proposal.model_dump(exclude={"action"}), request_key=turn_id)
        result = complaints.create_complaint(data, account)
    return {"status": result["status"]}
