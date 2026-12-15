"""Authenticated customer's app inbox. No browser push or external delivery."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from eatlog_api import auth


router = APIRouter(prefix="/customer/me/notifications", tags=["customer-notifications"])


@router.get("")
def list_notifications(account: Annotated[dict, Depends(auth.current_account)],
                       limit: Annotated[int, Query(ge=1, le=100)] = 50) -> dict:
    with auth.connection() as conn:
        rows = conn.execute(
            """SELECT n.id,n.store_id,s.name AS store_name,n.source_type,n.source_id,
                      n.event_type,n.created_at,n.read_at
               FROM notifications n JOIN stores s ON s.id=n.store_id
               WHERE n.account_id=%s AND n.dismissed_at IS NULL
               ORDER BY n.created_at DESC,n.id DESC LIMIT %s""",
            (account["id"], limit),
        ).fetchall()
        unread = conn.execute(
            """SELECT count(*) AS count FROM notifications
               WHERE account_id=%s AND read_at IS NULL AND dismissed_at IS NULL""",
            (account["id"],),
        ).fetchone()["count"]
        return {"notifications": rows, "unread_count": unread}


@router.patch("/{notification_id}/read")
def mark_notification_read(notification_id: UUID,
                           account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        row = conn.execute(
            """UPDATE notifications SET read_at=coalesce(read_at,now())
               WHERE id=%s AND account_id=%s AND dismissed_at IS NULL RETURNING id,read_at""",
            (notification_id, account["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "NOTIFICATION_NOT_FOUND"})
        return row


@router.patch("/read")
def mark_all_notifications_read(account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute(
            """UPDATE notifications SET read_at=now()
               WHERE account_id=%s AND dismissed_at IS NULL AND read_at IS NULL""",
            (account["id"],),
        )
    return {"ok": True}


@router.delete("")
def dismiss_all_notifications(account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute(
            "UPDATE notifications SET dismissed_at=now() WHERE account_id=%s AND dismissed_at IS NULL",
            (account["id"],),
        )
    return {"ok": True}


@router.delete("/{notification_id}")
def dismiss_notification(notification_id: UUID,
                         account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        row = conn.execute(
            """UPDATE notifications SET dismissed_at=coalesce(dismissed_at,now())
               WHERE id=%s AND account_id=%s RETURNING id""",
            (notification_id, account["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "NOTIFICATION_NOT_FOUND"})
    return {"ok": True}
