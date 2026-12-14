from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from ... import auth
from .customer_waitlist import WaitlistStatus, WaitlistStatusLookup, create_waitlist_status_router
from .reservation_reads import require_customer_account_id


WAITLIST_FOR_ACCOUNT = """
            SELECT w.id, w.store_id, w.origin_reservation_id, w.status, w.registered_at, w.party_size,
                   CASE WHEN w.is_active AND w.called_at IS NULL
                                  AND w.admitted_at IS NULL AND w.cancelled_at IS NULL
                        THEN 1 + queue.ahead END AS position,
                   coalesce(w.is_active AND w.admitted_at IS NULL AND w.cancelled_at IS NULL
                     AND now() < w.called_at + p.waitlist_call_grace_minutes * interval '1 minute', false)
                     AS is_called,
                   queue.waiting_team_count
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


@router.get("/customer/me/waitlist", tags=["customer-waitlist"])
def list_own_waitlist(
    account_id: Annotated[UUID, Depends(require_customer_account_id)],
) -> list[WaitlistStatus]:
    with auth.connection() as conn:
        rows = conn.execute(
            WAITLIST_FOR_ACCOUNT + " ORDER BY w.registered_at DESC, w.id",
            (account_id,),
        ).fetchall()
    return [WaitlistStatus.model_validate(row) for row in rows]
