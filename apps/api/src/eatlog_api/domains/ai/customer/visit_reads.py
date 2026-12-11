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


def reviewable_visits(account_id: UUID):
    """Start with the same personal visit records as the customer's history screen."""
    from .... import auth
    visits = shared.load_visit_history(account_id)
    with auth.connection() as conn:
        eligible = {row["id"] for row in conn.execute(
            """SELECT v.id FROM visits v WHERE v.id=ANY(%s::uuid[]) AND v.status IN ('arrived','completed')
               AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.visit_id=v.id)""",
            ([visit.id for visit in visits],)).fetchall()}
    return {"status":"ok" if eligible else "no_results", "visits":[
        {"visit_id":str(v.id), "store_name":v.store_name, "visited_at":v.visited_at.isoformat()}
        for v in visits if v.id in eligible]}


def my_review_receipts(account_id: UUID):
    """Receipt images submitted for my reviews. These are not newly issued payment receipts."""
    from ... import reviews
    from .... import auth
    rows = reviews.my_reviews({"id":account_id})
    receipts = [(r,m) for r in rows for m in r["media"] if m["kind"]=="receipt"]
    with auth.connection() as conn:
        visits = {v["id"]:v for v in conn.execute(
            """SELECT v.id,v.arrived_at,s.name FROM visits v JOIN stores s ON s.id=v.store_id
               WHERE v.id=ANY(%s::uuid[])""", ([r["visit_id"] for r,_ in receipts],)).fetchall()}
    return {"status":"ok" if receipts else "no_results","receipts":[
        {"store_name":visits[r["visit_id"]]["name"],"visited_at":visits[r["visit_id"]]["arrived_at"].isoformat(),
         "asset_id":str(m["asset_id"])} for r,m in receipts if r["visit_id"] in visits]}
