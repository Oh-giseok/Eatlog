from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from ... import auth
from .customer_waitlist import WaitlistStatus, WaitlistStatusLookup, create_waitlist_status_router
from .reservation_reads import require_customer_account_id


# 예약과 같은 기준: 입장 완료(admitted)는 방문 퇴장이 끝났거나 웨이팅 영업일이 매장 시간대로 오늘 이전이면 숨길 수 있다.
DISMISSIBLE_WAITLIST = """(w.status IN ('cancelled','call_expired') OR
    (w.status='admitted' AND (EXISTS (
        SELECT 1 FROM visits v WHERE v.waitlist_entry_id=w.id AND v.store_id=w.store_id
        AND v.completed_at IS NOT NULL) OR EXISTS (
        SELECT 1 FROM stores ws WHERE ws.id=w.store_id
        AND w.service_date < (statement_timestamp() AT TIME ZONE ws.timezone)::date))))"""

WAITLIST_FOR_ACCOUNT = f"""
            SELECT w.id, w.store_id, w.origin_reservation_id, w.status, w.registered_at, w.party_size,
                   CASE WHEN w.is_active AND w.called_at IS NULL
                                  AND w.admitted_at IS NULL AND w.cancelled_at IS NULL
                        THEN 1 + queue.ahead END AS position,
                   coalesce(w.is_active AND w.admitted_at IS NULL AND w.cancelled_at IS NULL
                     AND now() < w.called_at + p.waitlist_call_grace_minutes * interval '1 minute', false)
                     AS is_called,
                   queue.waiting_team_count, {DISMISSIBLE_WAITLIST} AS can_dismiss
            FROM waitlist_entries AS w
            JOIN operating_policies AS p ON (p.id, p.store_id) = (w.policy_id, w.store_id)
            CROSS JOIN LATERAL (
                SELECT count(*) AS waiting_team_count,
                       count(*) FILTER (WHERE q.queue_number < w.queue_number) AS ahead
                FROM waitlist_entries AS q
                WHERE q.store_id = w.store_id AND q.service_date = w.service_date
                  AND q.is_active AND q.called_at IS NULL
                  AND q.admitted_at IS NULL AND q.cancelled_at IS NULL
            ) AS queue
            WHERE w.requested_by_account_id = %s
            """


def load_waitlist_status(account_id: UUID, entry_id: UUID) -> WaitlistStatus | None:
    with auth.service_connection() as conn:
        row = conn.execute(
            WAITLIST_FOR_ACCOUNT + " AND w.id = %s",
            (account_id, entry_id),
        ).fetchone()
    return WaitlistStatus.model_validate(row) if row else None


def get_waitlist_status_lookup() -> WaitlistStatusLookup:
    return load_waitlist_status


router = APIRouter()
router.include_router(create_waitlist_status_router(require_customer_account_id, get_waitlist_status_lookup))


def list_own_waitlist(
    account_id: UUID, *, hide_dismissed: bool = False, current_only: bool = False, store_id: UUID | None = None,
) -> list[WaitlistStatus]:
    visibility = (
        f" AND (w.customer_history_dismissed_at IS NULL OR w.called_at > w.customer_history_dismissed_at"
        f" OR NOT {DISMISSIBLE_WAITLIST})" if hide_dismissed else ""
    )
    params = [account_id]
    if current_only:
        visibility += " AND w.is_active AND w.admitted_at IS NULL AND w.cancelled_at IS NULL"
    if store_id is not None:
        visibility += " AND w.store_id = %s"
        params.append(store_id)
    with auth.connection() as conn:
        rows = conn.execute(
            WAITLIST_FOR_ACCOUNT + visibility + " ORDER BY w.registered_at DESC, w.id",
            tuple(params),
        ).fetchall()
    return [WaitlistStatus.model_validate(row) for row in rows]


@router.get("/customer/me/waitlist", tags=["customer-waitlist"])
def customer_waitlist_history(
    account_id: Annotated[UUID, Depends(require_customer_account_id)],
) -> list[WaitlistStatus]:
    return list_own_waitlist(account_id, hide_dismissed=True)


@router.delete("/customer/me/waitlist/{entry_id}/history", tags=["customer-waitlist"])
def dismiss_waitlist_history(
    entry_id: UUID,
    account_id: Annotated[UUID, Depends(require_customer_account_id)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        row = conn.execute(
            f"""UPDATE waitlist_entries w SET customer_history_dismissed_at=now()
                WHERE w.id=%s AND w.requested_by_account_id=%s AND {DISMISSIBLE_WAITLIST} RETURNING w.id""",
            (entry_id, account_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "BOOKING_HISTORY_NOT_DISMISSIBLE"})
    return {"ok": True}
