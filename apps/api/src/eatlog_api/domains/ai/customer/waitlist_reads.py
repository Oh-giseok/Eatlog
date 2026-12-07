"""Bounded customer waitlist reads via shared account-scoped lookups."""

from uuid import UUID

from ...booking import waitlist_reads as shared

MAX_RESULTS = 20


def _summary(row):
    return {"entry_id": str(row.id), "store_id": str(row.store_id),
            "status": row.status, "position": row.position, "is_called": row.is_called,
            "waiting_team_count": row.waiting_team_count}


def my_waitlist(account_id: UUID):
    rows = shared.list_own_waitlist(account_id)
    return {"status": "ok" if rows else "no_results", "source": "customer_waitlist",
            "entries": [_summary(row) for row in rows[:MAX_RESULTS]],
            "more_results": len(rows) > MAX_RESULTS, "shown": min(len(rows), MAX_RESULTS)}


def my_waitlist_entry(account_id: UUID, entry_id: UUID):
    row = shared.load_waitlist_status(account_id, entry_id)
    return ({"status": "ok", "source": "customer_waitlist", "entry": _summary(row)}
            if row is not None else {"status": "not_found", "source": "customer_waitlist"})
