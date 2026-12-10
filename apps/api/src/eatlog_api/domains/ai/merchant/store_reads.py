"""Bounded own-store AI-4 facts from existing authorized settings services."""

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from eatlog_api import auth
from ... import store_hours, store_settings
from ...discovery.store_reads import representative_category_sql
from ...store_visit_writes import authorize

MAX_HOURS_EXCEPTIONS = 14
EXCEPTION_DAYS = 30


def get_own_store_operations(account_id: UUID, store_id: UUID, exception_days: int = EXCEPTION_DAYS,
                             exception_offset: int = 0) -> dict:
    if not 1 <= exception_days <= 90 or not 0 <= exception_offset <= 1000:
        raise ValueError("Invalid exception range")
    with auth.service_connection() as conn, conn.transaction():
        staff = authorize(conn, account_id, store_id, "stores.settings.read")
        settings = store_settings.read_settings(conn, store_id, staff["role_code"])
        hours = store_hours.read_hours(conn, store_id)
        profile = conn.execute(
            f"""SELECT s.introduction, s.contact_phone, {representative_category_sql('s.id')},
                       policy.reservation_enabled, policy.waitlist_enabled
                FROM stores s LEFT JOIN LATERAL (
                    SELECT reservation_enabled, waitlist_enabled FROM operating_policies
                    WHERE store_id=s.id AND effective_from<=now() AND (effective_to IS NULL OR effective_to>now())
                    ORDER BY effective_from DESC,id DESC LIMIT 1
                ) policy ON true WHERE s.id=%s AND s.status='active'""", (store_id,)
        ).fetchone() or {}
    today = datetime.now(ZoneInfo(settings["timezone"])).date()
    exceptions = [item for item in hours["exceptions"]
                  if today <= item["service_date"] <= today + timedelta(days=exception_days)]
    return {
        "status": "ok",
        "source": "authorized_store_settings",
        "store": {**profile, "name": settings["name"], "address": settings["address"],
                  "timezone": settings["timezone"],
                  "is_published": settings["is_published"]},
        "setup_progress": settings["setup_progress"],
        "weekly_hours": [
            {"weekday": item["weekday"], "kind": item["period_kind"],
             "starts_at": item["starts_at"].isoformat(), "ends_at": item["ends_at"].isoformat(),
             "crosses_midnight": item["crosses_midnight"]}
            for item in hours["periods"]
        ],
        "weekly_hours_more_results": False,
        "hours_exceptions": [
            {"service_date": item["service_date"].isoformat(), "is_closed": item["is_closed"],
             "starts_at": item["starts_at"].isoformat() if item["starts_at"] else None,
             "ends_at": item["ends_at"].isoformat() if item["ends_at"] else None}
            for item in exceptions[exception_offset:exception_offset + MAX_HOURS_EXCEPTIONS]
        ],
        "exceptions_window_days": exception_days,
        "exceptions_offset": exception_offset,
        "exceptions_more_results": len(exceptions) > exception_offset + MAX_HOURS_EXCEPTIONS,
    }
