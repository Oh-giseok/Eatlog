"""Bounded customer waitlist reads via shared account-scoped lookups."""

from uuid import UUID

from eatlog_api import auth
from ...booking import waitlist_reads as shared

MAX_RESULTS = 20


def _summary(row, timing):
    return {"entry_id": str(row.id), "store_id": str(row.store_id),
            "status": row.status, "position": row.position, "is_called": row.is_called,
            "teams_ahead": row.position - 1 if row.position is not None else None,
            **timing}


def _timings(account_id, rows, day=None):
    if not rows:
        return {}
    with auth.connection() as conn:
        items = conn.execute(
            """SELECT id,service_date,registered_at,
                      (SELECT name FROM stores WHERE id=waitlist_entries.store_id) AS store_name,
                      CASE WHEN is_active AND status IN ('waiting','called') AND registered_at <= now()
                           THEN floor(extract(epoch FROM now()-registered_at)/60)::integer END AS wait_minutes
               FROM waitlist_entries WHERE requested_by_account_id=%s AND id=ANY(%s)
                 AND (%s::date IS NULL OR service_date=%s)""",
            (account_id, [row.id for row in rows], day, day)).fetchall()
    return {item['id']: {'store_name': item.get('store_name'), 'service_date': item['service_date'].isoformat(),
                         'registered_at': item['registered_at'].isoformat(),
                         'wait_minutes': item['wait_minutes']} for item in items}


def my_waitlist(account_id: UUID, day=None, status=None, current_only=False, store_id=None):
    rows = (shared.list_own_waitlist(account_id, current_only=current_only, store_id=store_id)
            if current_only or store_id else shared.list_own_waitlist(account_id))
    if status:
        rows = [row for row in rows if row.status == status]
    timings = _timings(account_id, rows if day else rows[:MAX_RESULTS], day)
    if day:
        rows = [row for row in rows if row.id in timings]
    return {"status": "ok" if rows else "no_results", "source": "customer_waitlist",
            "day": day.isoformat() if day else None, "status_filter": status,
            "entries": [_summary(row, timings.get(row.id, {})) for row in rows[:MAX_RESULTS]],
            "more_results": len(rows) > MAX_RESULTS, "shown": min(len(rows), MAX_RESULTS)}


def my_waitlist_entry(account_id: UUID, entry_id: UUID):
    row = shared.load_waitlist_status(account_id, entry_id)
    return ({"status": "ok", "source": "customer_waitlist", "entry": _summary(row, _timings(account_id, [row]).get(row.id, {}))}
            if row is not None else {"status": "not_found", "source": "customer_waitlist"})
