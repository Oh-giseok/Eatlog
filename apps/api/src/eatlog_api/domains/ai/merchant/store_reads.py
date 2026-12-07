"""Bounded own-store AI-4 facts from existing authorized settings services."""

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from ... import store_hours, store_settings

MAX_HOURS_EXCEPTIONS = 14
MAX_WEEKLY_HOURS = 70
EXCEPTION_DAYS = 30


def get_own_store_operations(account_id: UUID, store_id: UUID) -> dict:
    # Both common endpoints independently check the active staff row and the
    # stores.settings.read permission. No model-supplied store/account IDs.
    account = {"id": account_id}
    settings = store_settings.get_settings(store_id, account)
    hours = store_hours.get_hours(store_id, account)
    today = datetime.now(ZoneInfo(settings["timezone"])).date()
    exceptions = [item for item in hours["exceptions"]
                  if today <= item["service_date"] <= today + timedelta(days=EXCEPTION_DAYS)]
    return {
        "status": "ok",
        "source": "authorized_store_settings",
        "store": {"name": settings["name"], "address": settings["address"],
                  "timezone": settings["timezone"],
                  "is_published": settings["is_published"]},
        "setup_progress": settings["setup_progress"],
        "weekly_hours": [
            {"weekday": item["weekday"], "kind": item["period_kind"],
             "starts_at": item["starts_at"].isoformat(), "ends_at": item["ends_at"].isoformat(),
             "crosses_midnight": item["crosses_midnight"]}
            for item in hours["periods"][:MAX_WEEKLY_HOURS]
        ],
        "weekly_hours_more_results": len(hours["periods"]) > MAX_WEEKLY_HOURS,
        "hours_exceptions": [
            {"service_date": item["service_date"].isoformat(), "is_closed": item["is_closed"],
             "starts_at": item["starts_at"].isoformat() if item["starts_at"] else None,
             "ends_at": item["ends_at"].isoformat() if item["ends_at"] else None}
            for item in exceptions[:MAX_HOURS_EXCEPTIONS]
        ],
        "exceptions_window_days": EXCEPTION_DAYS,
        "exceptions_more_results": len(exceptions) > MAX_HOURS_EXCEPTIONS,
    }
