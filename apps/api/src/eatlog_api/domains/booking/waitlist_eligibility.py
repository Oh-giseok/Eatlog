"""Read-only C07 button state; the POST still makes the final decision."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from eatlog_api import auth

from .booking_schedule import eligible_waitlist_day
from .customer_waitlist import WaitlistRequest


router = APIRouter(prefix="/customer/stores", tags=["customer-waitlist"])


class WaitlistEligibility(BaseModel):
    store_id: UUID
    party_size: int
    can_join: bool
    reason: Literal["AVAILABLE", "WAITLIST_DISABLED", "ALREADY_WAITING",
                    "NOT_ELIGIBLE", "SETUP_UNAVAILABLE"]


@router.get("/{store_id}/waitlist-eligibility", response_model=WaitlistEligibility)
def get_waitlist_eligibility(
    store_id: UUID,
    party_size: Annotated[int, Query(ge=1, le=100)],
    response: Response,
    account: Annotated[dict, Depends(auth.current_account)],
) -> WaitlistEligibility:
    """Preview the current policy, hours and capacity-aware table availability."""
    response.headers["Cache-Control"] = "no-store"
    with auth.connection() as conn, conn.transaction():
        row = conn.execute(
            """SELECT s.id,p.id AS policy_id,p.waitlist_enabled,
                      statement_timestamp() AS checked_at
               FROM stores s LEFT JOIN LATERAL (
                   SELECT id,waitlist_enabled FROM operating_policies
                   WHERE store_id=s.id AND effective_from<=statement_timestamp()
                     AND (effective_to IS NULL OR statement_timestamp()<effective_to)
                   ORDER BY effective_from DESC,id DESC LIMIT 1
               ) p ON true
               WHERE s.id=%s AND s.status='active' AND s.is_published""",
            (store_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        if row["policy_id"] is None:
            reason = "SETUP_UNAVAILABLE"
        elif not row["waitlist_enabled"]:
            reason = "WAITLIST_DISABLED"
        elif conn.execute(
            """SELECT 1 FROM waitlist_entries
               WHERE store_id=%s AND requested_by_account_id=%s AND is_active LIMIT 1""",
            (store_id, account["id"]),
        ).fetchone():
            reason = "ALREADY_WAITING"
        else:
            request = WaitlistRequest(store_id=store_id, party_size=party_size)
            try:
                eligible = eligible_waitlist_day(conn, request, row["checked_at"])
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                reason = "SETUP_UNAVAILABLE"
            else:
                reason = "AVAILABLE" if eligible is not None else "NOT_ELIGIBLE"
        return WaitlistEligibility(store_id=store_id, party_size=party_size,
                                   can_join=reason == "AVAILABLE", reason=reason)
