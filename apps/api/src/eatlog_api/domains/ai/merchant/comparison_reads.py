"""Calendar-aligned, authorized visit comparison for the selected store."""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .... import auth
from ...store_visit_writes import authorize

KST = ZoneInfo("Asia/Seoul")


def store_visit_comparison(account_id, store_id, period_days: int, zone=KST):
    if period_days not in (7, 15, 30):
        raise ValueError("Unsupported comparison period")
    # Compare complete calendar days, excluding the unfinished current day.
    current_end_day = datetime.now(zone).date()
    current_start_day = current_end_day - timedelta(days=period_days)
    previous_start_day = current_start_day - timedelta(days=period_days)

    def boundary(day):
        return datetime.combine(day, time.min, zone).astimezone(timezone.utc)

    previous_start, current_start, current_end = map(boundary, (previous_start_day, current_start_day, current_end_day))
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reports.read")
        row = conn.execute(
            """SELECT count(*) FILTER (WHERE arrived_at >= %s) AS current_visits,
                      count(*) FILTER (WHERE arrived_at < %s) AS previous_visits,
                      coalesce(sum(party_size) FILTER (WHERE arrived_at >= %s),0) AS current_guests,
                      coalesce(sum(party_size) FILTER (WHERE arrived_at < %s),0) AS previous_guests
               FROM visits WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s""",
            (current_start, current_start, current_start, current_start, store_id, previous_start, current_end),
        ).fetchone()
    current = int(row["current_guests"])
    previous = int(row["previous_guests"])
    return {
        "status": "ok", "period_days": period_days,
        "current": {"start": current_start_day.isoformat(), "end_exclusive": current_end_day.isoformat(),
                    "visit_count": int(row["current_visits"]), "guest_count": current},
        "previous": {"start": previous_start_day.isoformat(), "end_exclusive": current_start_day.isoformat(),
                     "visit_count": int(row["previous_visits"]), "guest_count": previous},
        "guest_difference": current - previous,
        "guest_change_percent": round((current - previous) * 100 / previous, 1) if previous else None,
        "timezone": zone.key, "basis": "confirmed_visit_arrivals",
    }


def store_today_operations(account_id, store_id, zone=KST):
    today = datetime.now(zone).date()
    start = datetime.combine(today, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(today + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reservations.manage")
        authorize(conn, account_id, store_id, "visits.read")
        reservations = conn.execute(
            """SELECT count(*) AS total,
                      count(*) FILTER (WHERE status IN ('confirmed','called')) AS not_admitted
               FROM reservations WHERE store_id=%s AND scheduled_start >= %s AND scheduled_start < %s""",
            (store_id, start, end),
        ).fetchone()
        waitlist = conn.execute(
            """SELECT count(*) FILTER (WHERE status='waiting') AS waiting,
                      count(*) FILTER (WHERE status='called') AS called
               FROM waitlist_entries WHERE store_id=%s AND service_date=%s""",
            (store_id, today),
        ).fetchone()
        visits = conn.execute(
            """SELECT count(*) AS visits, coalesce(sum(party_size),0) AS guests
               FROM visits WHERE store_id=%s AND status<>'cancelled' AND arrived_at >= %s AND arrived_at < %s""",
            (store_id, start, end),
        ).fetchone()
    return {"status": "ok", "date": today.isoformat(), "timezone": zone.key,
            "reservation_count": int(reservations["total"]),
            "not_admitted_reservations": int(reservations["not_admitted"]),
            "waiting_teams": int(waitlist["waiting"]), "called_teams": int(waitlist["called"]),
            "visit_count": int(visits["visits"]), "guest_count": int(visits["guests"])}
