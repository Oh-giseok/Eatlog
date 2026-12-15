"""Read-only C07 button state; the POST still makes the final decision."""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from eatlog_api import auth

from . import booking_storage
from .booking_schedule import operating_windows, published_plan_id, waitlist_schedule_decision
from .customer_waitlist import WaitlistRequest


router = APIRouter(prefix="/customer/stores", tags=["customer-waitlist"])


class WaitlistEligibility(BaseModel):
    store_id: UUID
    party_size: int
    checked_at: datetime | None = None
    detail_code: str | None = None
    admission_code: str | None = None
    guidance: str | None = None
    can_join: bool
    reason: Literal["AVAILABLE", "WAITLIST_DISABLED", "ALREADY_WAITING",
                    "NOT_ELIGIBLE", "SETUP_UNAVAILABLE"]


DETAIL_MESSAGES = {
    "WALK_IN": "요청 인원에 맞는 좌석이 있어 현재 웨이팅 없이 바로 입장하실 수 있어요. 방문 시점에 따라 좌석 상황은 달라질 수 있어요.",
    "SEAT_RESTRICTED": "예상 이용 시간에 좌석 배정이나 이용 제한이 겹쳐 지금 바로 이용할 수 있는 좌석이 없어요.",
    "AVAILABLE": "현재 요청 인원에 바로 배정할 좌석이 없어 웨이팅 신청이 가능해요.",
    "BREAK": "현재 브레이크 타임이에요.",
    "CLOSED": "현재는 영업시간이 아니에요.",
    "TEMP_CLOSED": "오늘은 매장이 휴무로 지정한 날이에요.",
    "NO_SCHEDULE_TODAY": "오늘은 정규 영업 일정이 없는 날이에요.",
    "PARTY_UNSUPPORTED": "현재 배치도에 요청 인원을 수용하는 테이블이 없어요.",
    "WAITLIST_DISABLED": "현재 매장에서 웨이팅 접수를 운영하지 않고 있어요.",
    "ALREADY_WAITING": "이미 신청하신 웨이팅이 있어요. 내 웨이팅에서 확인해 주세요.",
    "SETUP_UNAVAILABLE": "현재 웨이팅과 즉시 입장 가능 여부를 확인하기 어려워요.",
}


def _outside_hours(conn, store_id, at):
    row = conn.execute(
        """SELECT EXISTS(SELECT 1 FROM operating_exceptions WHERE store_id=s.id AND service_date=d AND is_closed) AS closed,
                  EXISTS(SELECT 1 FROM operating_exceptions WHERE store_id=s.id AND service_date=d AND starts_at IS NOT NULL)
                  OR EXISTS(SELECT 1 FROM operating_hours WHERE store_id=s.id AND period_kind='open'
                            AND weekday=EXTRACT(ISODOW FROM d)-1) AS opens_today,
                  EXISTS(SELECT 1 FROM operating_hours WHERE store_id=s.id AND period_kind='open') AS has_week
           FROM stores s CROSS JOIN LATERAL (SELECT (%s::timestamptz AT TIME ZONE s.timezone)::date AS d) dates
           WHERE s.id=%s""", (at, store_id),
    ).fetchone()
    if row["closed"]:
        return "TEMP_CLOSED"
    if row["opens_today"]:
        return "CLOSED"
    return "NO_SCHEDULE_TODAY" if row["has_week"] else "SETUP_UNAVAILABLE"


def _next_opening(conn, store_id, at):
    # Use dated exceptions and overnight windows from the booking schedule.
    for offset in range(8):
        candidates = []
        for _, opened, closed, breaks in operating_windows(conn, store_id, at + timedelta(days=offset)):
            start = max(opened, at)
            for pause, resume in sorted(breaks):
                if pause <= start < resume:
                    start = resume
            if at < start < closed:
                candidates.append(start)
        if candidates:
            return min(candidates)
    return None


def _walk_in_detail(conn, request, at, occupancy_minutes):
    # Match seat_walk_in's stay interval, allocation/block checks and reservation setup boundary.
    end = at + timedelta(minutes=occupancy_minutes or 60)
    plan = booking_storage.load_registered_floor_plan(
        conn, store_id=request.store_id, floor_plan_id=published_plan_id(conn, request.store_id, at),
        starts_at=at, ends_at=end, party_size=request.party_size,
    )
    if not plan:
        return "SETUP_UNAVAILABLE"
    setup_conflict = False
    for table in plan.tables:
        if not table.is_available:
            continue
        if not booking_storage.reservation_setup_reached(
            conn, store_id=request.store_id, table_id=table.table_id, now=at, expected_end=end,
        ):
            return "WALK_IN"
        setup_conflict = True
    return "RESERVATION_SETUP" if setup_conflict else "SEAT_RESTRICTED"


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
            """SELECT s.id,s.timezone,p.id AS policy_id,p.waitlist_enabled,p.occupancy_minutes,
                      statement_timestamp() AS checked_at
               FROM stores s LEFT JOIN LATERAL (
                   SELECT id,waitlist_enabled,occupancy_minutes FROM operating_policies
                   WHERE store_id=s.id AND effective_from<=statement_timestamp()
                     AND (effective_to IS NULL OR statement_timestamp()<effective_to)
                   ORDER BY effective_from DESC,id DESC LIMIT 1
               ) p ON true
               WHERE s.id=%s AND s.status='active' AND s.is_published""",
            (store_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        detail = None
        if row["policy_id"] is None:
            reason = "SETUP_UNAVAILABLE"
        elif row["waitlist_enabled"] and conn.execute(
            """SELECT 1 FROM waitlist_entries
               WHERE store_id=%s AND requested_by_account_id=%s AND is_active LIMIT 1""",
            (store_id, account["id"]),
        ).fetchone():
            reason = "ALREADY_WAITING"
        else:
            request = WaitlistRequest(store_id=store_id, party_size=party_size)
            try:
                eligible, detail = waitlist_schedule_decision(conn, request, row["checked_at"])
                if detail == "OUTSIDE_HOURS":
                    detail = _outside_hours(conn, store_id, row["checked_at"])
                elif detail == "CHECK_WALK_IN":
                    detail = _walk_in_detail(conn, request, row["checked_at"], row["occupancy_minutes"])
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                detail = reason = "SETUP_UNAVAILABLE"
            else:
                reason = "AVAILABLE" if eligible is not None else "NOT_ELIGIBLE"
        detail = detail or reason
        if detail == "RESERVATION_SETUP":
            detail = "SEAT_RESTRICTED"  # Preserve the existing public code.
            guidance = "예상 이용 시간이 다음 예약 준비 시간과 겹쳐 지금 바로 입장할 수 있는 좌석이 없어요."
        else:
            guidance = DETAIL_MESSAGES[detail]
        if detail == "PARTY_UNSUPPORTED":
            plan = booking_storage.load_registered_floor_plan(
                conn, store_id=store_id, floor_plan_id=published_plan_id(conn,store_id,row["checked_at"]),
                starts_at=row["checked_at"], ends_at=row["checked_at"]+timedelta(microseconds=1), party_size=party_size)
            if plan and plan.tables:
                ranges = sorted({(t.min_capacity,t.max_capacity) for t in plan.tables})
                guidance += " 테이블별 이용 인원은 " + ", ".join(
                    f"{a}~{b}인" if a != b else f"{a}인" for a,b in ranges) + "이에요."
        if detail in ("CLOSED", "TEMP_CLOSED", "NO_SCHEDULE_TODAY", "BREAK"):
            opening = _next_opening(conn, store_id, row["checked_at"])
            if opening:
                local = opening.astimezone(ZoneInfo(row["timezone"]))
                if detail == "CLOSED":
                    today = row["checked_at"].astimezone(ZoneInfo(row["timezone"])).date()
                    guidance = ("아직 영업 시작 전이에요." if local.date()==today else "오늘 영업이 종료됐어요.")
                guidance += f" 다음 영업 예정 시각은 매장 현지 시간 {local:%m월 %d일 %H:%M}이에요."
        admission = None
        if row["policy_id"] is not None and not row["waitlist_enabled"]:
            # A closed queue does not decide walk-in eligibility. Keep the original
            # intake contract and expose the independently verified seating snapshot.
            if detail == "AVAILABLE":
                detail = "SEAT_RESTRICTED"
                guidance = DETAIL_MESSAGES[detail]
            admission = detail
            reason = detail = "WAITLIST_DISABLED"
            guidance = DETAIL_MESSAGES[reason] + " " + guidance
        return WaitlistEligibility(store_id=store_id, party_size=party_size,
                                   detail_code=detail, admission_code=admission, guidance=guidance, checked_at=row["checked_at"],
                                   can_join=reason == "AVAILABLE", reason=reason)
