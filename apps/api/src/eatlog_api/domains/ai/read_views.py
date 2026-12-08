"""Allowlisted display projections of successful, authorized merchant READ calls."""

FIELDS = {
    "store_reservations": ("reservations", ("reservation_id", "status", "party_size", "scheduled_start", "scheduled_end", "table_label")),
    "store_reservation": ("reservation", ("reservation_id", "status", "party_size", "scheduled_start", "scheduled_end")),
    "store_waitlist": ("entries", ("entry_id", "status", "party_size", "queue_number", "service_date", "registered_at", "called_at", "wait_minutes", "table_label")),
    "store_waitlist_entry": ("entry", ("entry_id", "status", "party_size", "queue_number", "service_date", "registered_at", "called_at", "admitted_at")),
    "store_visits": ("visits", ("visit_id", "entry_channel", "party_size", "status", "arrived_at", "completed_at")),
    "store_visit": ("visit", ("visit_id", "entry_channel", "party_size", "status", "arrived_at", "completed_at")),
    "store_customers": ("customers", ("customer_ref", "status", "visit_count", "last_visited_at")),
    "store_customer": ("customer", ("customer_ref", "status", "visit_count", "last_visited_at")),
}


def project(name, result):
    if not isinstance(result, dict) or result.get("status") not in ("ok", "no_results"):
        return None
    if name == "store_today_operations" and result["status"] == "ok":
        fields = ("date", "timezone", "reservation_count", "not_admitted_reservations",
                  "waiting_teams", "called_teams", "visit_count", "guest_count")
        return {"kind": name, **{field: result[field] for field in fields}}
    if name == "store_visit_comparison" and result["status"] == "ok":
        return {"kind": name, "current": result["current"], "previous": result["previous"],
                "guest_difference": result["guest_difference"], "guest_change_percent": result["guest_change_percent"],
                "period_days": result["period_days"], "timezone": result["timezone"]}
    if name == "store_sales_summary" and result["status"] == "ok":
        summary = result.get("summary", {})
        return {"kind": "store_visit_summary", "visit_count": summary.get("visit_count"),
                "start": summary.get("period_start"), "end": summary.get("period_end")}
    if name == "store_customer_overview" and result["status"] == "ok":
        return {"kind": name, "customer_count": result.get("customer_count")}
    if name not in FIELDS:
        return None
    key, fields = FIELDS[name]
    source = result.get(key, [] if name.endswith("s") or name == "store_waitlist" else {})
    if isinstance(source, list):
        data = [{field: row[field] for field in fields if field in row} for row in source[:20] if isinstance(row, dict)]
    elif isinstance(source, dict):
        data = {field: source[field] for field in fields if field in source}
    else:
        return None
    return {"kind": name, "data": data, "shown": result.get("shown"), "as_of": result.get("as_of"),
            "more_results": result.get("more_results", False),
            "source_may_be_truncated": result.get("source_may_be_truncated", False),
            "scope": result.get("scope")}


def select_today_metrics(view, message):
    if view.get("kind") != "store_today_operations":
        return view
    text = "".join(message.split())
    if len(text) > 100 or any(word in text for word in ("전체", "종합", "비교", "그리고", "동시에", "및", "함께", "각각", "매출", "분석")):
        return view
    import re
    patterns = (
        (r"(?:오늘)?(?:아직)?입장하지않은(?:확정)?예약(?:고객|손님|팀|건)?(?:이|은|는)?(?:있나요|있어요|있어|몇팀인가요|몇건인가요|몇팀이야|몇건이야|몇팀|몇건|알려주세요)[?.!]*", ("not_admitted_reservations",)),
        (r"(?:오늘)?(?:방문현황|방문인원과건수)(?:을|를)?(?:정리해주세요|알려주세요)?[?.!]*", ("guest_count", "visit_count")),
        (r"(?:오늘)?(?:웨이팅현황|대기현황)(?:을|를)?(?:정리해주세요|알려주세요)?[?.!]*", ("waiting_teams", "called_teams")),
        (r"(?:오늘)?예약(?:건수|기록수)(?:를|는|가)?(?:알려주세요|몇건인가요|몇건이야)?[?.!]*", ("reservation_count",)),
    )
    for pattern, metrics in patterns:
        if re.fullmatch(pattern, text) and all(type(view.get(key)) is int for key in metrics):
            return {**view, "display_metrics": list(metrics)}
    return view
