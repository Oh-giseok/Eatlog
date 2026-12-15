"""Customer READ projections of existing ownership and public API services."""

from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Response

from ... import complaints, notifications, reviews
from ...booking import reservation_slots
from ...booking import reservation_reads
from ...booking import booking_schedule
from ...booking import waitlist_eligibility
from ...discovery import kakao_places
from eatlog_api import auth


def available_times(store_id: UUID, service_date: date, party_size: int) -> dict:
    try:
        result = reservation_slots.list_reservation_slots(store_id, service_date, party_size)
    except HTTPException as exc:
        if exc.status_code in (404, 409):
            return {"status": "unavailable", "source": "customer_reservation_slots",
                    "store_id": str(store_id), "service_date": service_date.isoformat(),
                    "party_size": party_size}
        raise
    return {"status": "ok" if result.slots else "no_results",
            "source": "customer_reservation_slots", "availability_is_snapshot": True,
            **result.model_dump(mode="json"), "party_size": party_size}


def public_booking_policy(store_id: UUID) -> dict:
    try:
        policy = reservation_reads.load_booking_policy(store_id)
    except HTTPException as exc:
        if exc.status_code in (404, 409):
            return {"status": "unavailable", "source": "customer_booking_policy"}
        raise
    return {"status": "ok", "source": "customer_booking_policy", "store_id": str(store_id),
            **{k: v for k, v in policy.model_dump(mode="json").items() if k in
               ("reservation_duration_minutes", "reservation_interval_minutes", "reservation_grace_minutes")}}


def public_waitlist_policy(store_id: UUID) -> dict:
    """Expose only the effective public waitlist switch and call grace, not a join promise."""
    with auth.connection() as conn:
        visible = conn.execute("SELECT name FROM stores WHERE id=%s AND status='active' AND is_published", (store_id,)).fetchone()
        if not visible:
            return {"status": "not_found", "source": "customer_waitlist_policy"}
        try:
            policy_id = booking_schedule.active_policy_id(conn, store_id)
        except HTTPException as exc:
            if exc.status_code == 409:
                return {"status": "unavailable", "source": "customer_waitlist_policy", "store_id": str(store_id)}
            raise
        row = conn.execute("""SELECT waitlist_enabled,
                                     CASE WHEN waitlist_enabled THEN waitlist_call_grace_minutes END AS waitlist_call_grace_minutes,
                                     statement_timestamp() AS requested_at
                              FROM operating_policies WHERE id=%s AND store_id=%s
                                AND effective_from <= statement_timestamp()
                                AND (effective_to IS NULL OR statement_timestamp() < effective_to)""", (policy_id, store_id)).fetchone()
    if not row:
        return {"status": "unavailable", "source": "customer_waitlist_policy", "store_id": str(store_id)}
    return {"status": "ok", "source": "customer_waitlist_policy", "store_id": str(store_id),
            "store_name": visible['name'], "waitlist_enabled": row['waitlist_enabled'],
            "waitlist_call_grace_minutes": row['waitlist_call_grace_minutes']}


def customer_waitlist_terms(account_id: UUID, store_id: UUID, party_size: int | None = None, after_call: bool = False) -> dict:
    source = public_waitlist_policy(store_id)
    intake = "unsupported" if source.get("waitlist_enabled") is False else "unknown"
    result = {"status": source["status"], "party_size": party_size}
    if party_size is not None and source["status"] != "not_found":
        try:
            decision = waitlist_eligibility.get_waitlist_eligibility(store_id, party_size, Response(), {"id": account_id})
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return {"status": "not_found", "party_size": party_size, "intake_status": "unknown"}
        intake = {"AVAILABLE": "available_now", "WAITLIST_DISABLED": "unsupported",
                  "ALREADY_WAITING": "unavailable_now", "NOT_ELIGIBLE": "unavailable_now",
                  "SETUP_UNAVAILABLE": "unknown"}[decision.reason]
        if getattr(decision, "detail_code", None):
            result.update(detail_code=decision.detail_code, guidance=decision.guidance)
            if decision.checked_at:
                result["checked_at"] = decision.checked_at.isoformat()
            if getattr(decision, "admission_code", None):
                result["admission_code"] = decision.admission_code
            if decision.detail_code == "WALK_IN":
                intake = "walk_in_now"
        result["status"] = "ok"
        if decision.reason == "ALREADY_WAITING":
            result["own_waitlist_already_active"] = True
    elif intake == "unsupported" and not after_call:
        # No provisional headcount. The hours alone can rule out admission.
        with auth.connection() as conn:
            now = conn.execute("SELECT statement_timestamp() AS checked_at").fetchone()["checked_at"]
            _, closed = booking_schedule.current_service_days(conn, store_id, now)
            if closed:
                if closed == "OUTSIDE_HOURS":
                    closed = waitlist_eligibility._outside_hours(conn, store_id, now)
                result.update(admission_code=closed, checked_at=now.isoformat(),
                              guidance=waitlist_eligibility.DETAIL_MESSAGES[closed])
    result["intake_status"] = intake
    if source.get("store_name"):
        result["store_name"] = source["store_name"]
    if after_call and intake != "unsupported" and source.get("waitlist_call_grace_minutes") is not None:
        result["minutes_to_arrive_after_call"] = source["waitlist_call_grace_minutes"]
    return result


def on_local_day(rows, day, timestamp):
    """Filter already authorized rows by the calendar day at their own store."""
    if day is None or not rows:
        return rows
    with auth.connection() as conn:
        zones = {str(s['id']): ZoneInfo(s['timezone']) for s in conn.execute(
            "SELECT id,timezone FROM stores WHERE id=ANY(%s::uuid[])",
            (list({str(row['store_id']) for row in rows}),)).fetchall()}
    return [row for row in rows if str(row['store_id']) in zones and
            row[timestamp].astimezone(zones[str(row['store_id'])]).date() == day]


def own_notifications(account_id: UUID, day=None, unread_only=False, reservation_calls_only=False) -> dict:
    result = notifications.list_notifications({"id": account_id}, limit=50)
    rows = on_local_day(result['notifications'], day, 'created_at')
    if reservation_calls_only:
        rows = [row for row in rows if row["event_type"] == "reservation_start_called"]
    if unread_only:
        rows = [row for row in rows if row['read_at'] is None]
    items = [{key: row[key] for key in ("id", "store_id", "store_name", "source_type",
              "event_type", "created_at", "read_at") if key in row}
             for row in rows]
    return {"status": "ok" if items else "no_results", "source": "customer_notifications",
            "unread_count": result["unread_count"], "notifications": items,
            "day": day, "unread_only": unread_only,
            "shown": len(items), "source_may_be_truncated": len(result['notifications']) == 50}


def own_reviews(account_id: UUID, day=None) -> dict:
    rows = on_local_day(reviews.my_reviews({"id": account_id}), day, 'created_at')
    items = [{key: row[key] for key in ("id", "store_id", "rating", "status", "body",
              "created_at", "updated_at", "store_reply") if key in row} for row in rows[:50]]
    return {"status": "ok" if items else "no_results", "source": "customer_owned_reviews",
            "reviews": items, "day": day, "shown": len(items), "more_results": len(rows) > 50}


def public_store_reviews(store_id: UUID) -> dict:
    try:
        rows = reviews.public_reviews(store_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"status": "not_found", "source": "published_store_reviews", "store_id": str(store_id)}
        raise
    items = [{key: row[key] for key in ("id", "store_id", "rating", "body", "created_at",
              "updated_at", "store_reply") if key in row} for row in rows[:20]]
    return {"status": "ok" if items else "no_results", "source": "published_store_reviews", "store_id": str(store_id),
            "reviews": items, "shown": len(items),
            "source_may_be_truncated": len(rows) == 100, "more_results": len(rows) > 20}


def own_complaint(account_id: UUID, record_id: UUID) -> dict:
    try:
        row = complaints.get_my_complaint(record_id, {"id": account_id})
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"status": "not_found", "source": "customer_complaints"}
        raise
    return {"status": "ok", "source": "customer_complaints",
            "complaint": {key: row[key] for key in ("id", "store_id", "subject", "body",
                          "status", "created_at", "resolved_at", "public_replies") if key in row}}


def own_complaints(account_id: UUID, day=None, status=None) -> dict:
    source_rows = complaints.list_my_complaints({"id": account_id})
    rows = on_local_day(source_rows, day, 'created_at')
    if status:
        rows = [row for row in rows if row['status'] == status]
    items = [{key: row[key] for key in ("id", "store_id", "subject", "status",
              "created_at", "resolved_at") if key in row} for row in rows[:20]]
    return {"status": "ok" if items else "no_results", "source": "customer_complaints",
            "complaints": items, "shown": len(items),
            "day": day, "status_filter": status,
            "more_results": len(rows) > 20, "source_may_be_truncated": len(source_rows) == 100}


def external_places(query: str) -> dict:
    try:
        rows, more = kakao_places.search_kakao_places(query, 1, 10)
    except HTTPException as exc:
        return {"status": "unavailable", "source": "kakao_places",
                "error_code": exc.detail.get("code", "KAKAO_LOCAL_UNAVAILABLE")}
    return {"status": "ok" if rows else "no_results", "source": "kakao_places",
            "eatlog_booking_available": False,
            "places": [row.model_dump(mode="json") for row in rows], "more_results": more}
