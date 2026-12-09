"""Authenticated customer's confirmed visit history from the shared C08 read."""

from uuid import UUID

from ...customer_crm import visit_reads as shared
from .extra_reads import on_local_day

MAX_RESULTS = 20


def _project(row):
    return {"visit_id": str(row.id), "store_id": str(row.store_id),
            "store_name": row.store_name, "visited_at": row.visited_at.isoformat(),
            "menu_items": [{"name": item.name} for item in row.menu_items],
            "personal_payments": [{"currency": total.currency, "amount": str(total.amount)}
                                  for total in row.personal_payments]}


def my_visits(account_id: UUID, day=None):
    rows = shared.load_visit_history(account_id)
    if day:
        rows = [entry['row'] for entry in on_local_day(
            [{'store_id': row.store_id, 'visited_at': row.visited_at, 'row': row} for row in rows],
            day, 'visited_at')]
    return {"status": "ok" if rows else "no_results", "source": "confirmed_personal_visits",
            "visits": [_project(row) for row in rows[:MAX_RESULTS]],
            "day": day, "shown": min(len(rows), MAX_RESULTS), "more_results": len(rows) > MAX_RESULTS}


def my_visit(account_id: UUID, record_id: UUID):
    row = next((item for item in shared.load_visit_history(account_id) if item.id == record_id), None)
    return ({"status": "ok", "source": "confirmed_personal_visits", "visit": _project(row)}
            if row else {"status": "not_found", "source": "confirmed_personal_visits"})
