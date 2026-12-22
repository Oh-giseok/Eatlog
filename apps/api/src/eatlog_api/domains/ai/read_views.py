"""Allowlisted display projections of successful, authorized merchant READ calls."""

FIELDS = {
    "store_reservations": ("reservations", ("reservation_id", "customer_label", "status", "party_size", "scheduled_start", "scheduled_end", "table_label")),
    "store_reservation": ("reservation", ("reservation_id", "status", "party_size", "scheduled_start", "scheduled_end")),
    "store_waitlist": ("entries", ("entry_id", "customer_label", "status", "party_size", "queue_number", "service_date", "registered_at", "called_at", "wait_minutes", "table_label")),
    "store_waitlist_entry": ("entry", ("entry_id", "status", "party_size", "queue_number", "service_date", "registered_at", "called_at", "admitted_at")),
    "store_visits": ("visits", ("visit_id", "entry_channel", "party_size", "status", "arrived_at", "completed_at")),
    "store_visit": ("visit", ("visit_id", "entry_channel", "party_size", "status", "arrived_at", "completed_at")),
    "store_customers": ("customers", ("customer_ref", "status", "visit_count", "last_visited_at")),
    "store_customer": ("customer", ("customer_ref", "status", "visit_count", "last_visited_at")),
}


CUSTOMER_FIELDS = {
    "search_public_menus_by_price": ("stores", "max_price", "inclusive", "currency", "shown", "more_results"),
    "get_public_store_detail": ("store", "timezone", "menu", "menu_more_results", "weekly_hours", "weekly_hours_more_results",
                                "hours_exceptions", "exceptions_window_days", "exceptions_more_results",
                                "scheduled_open_now", "hours_as_of", "local_weekday"),
    "my_reservations": ("reservations", "shown", "more_results", "day", "date_basis", "status_filter"),
    "my_reservation": ("reservation",),
    "my_waitlist": ("entries", "shown", "more_results", "day", "status_filter"),
    "my_waitlist_entry": ("entry",),
    "my_review_receipts": ("receipts",),
    "my_reviewable_visits": ("visits",),
    "my_visits": ("visits", "shown", "more_results", "day"),
    "my_visit": ("visit",),
    "reservation_floor_plan": ("store_id", "scheduled_start", "party_size", "plan_state", "canvas_width", "canvas_height", "tables", "more_results",
                               "availability_is_snapshot"),
    "reservation_available_times": ("store_name","store_id", "service_date", "timezone", "party_size",
                                    "duration_minutes", "slots", "availability_is_snapshot",
                                    "requested_time", "requested_available_table_count"),
    "public_booking_policy": ("store_id", "reservation_duration_minutes", "reservation_interval_minutes",
                              "reservation_grace_minutes"),
    # Server-only reference for a follow-up turn; omitted on delivery and history restore.
    "public_waitlist_policy": ("party_size", "store_name", "detail_code", "checked_at"),
    "my_notifications": ("notifications", "unread_count", "shown", "source_may_be_truncated", "day", "unread_only"),
    "my_reviews": ("reviews", "shown", "more_results", "day"),
    "public_store_reviews": ("store_id", "reviews", "shown", "more_results", "source_may_be_truncated"),
    "my_complaint_list": ("complaints", "shown", "more_results", "source_may_be_truncated", "day", "status_filter"),
    "my_complaint_detail": ("complaint",),
    "search_external_places": ("places", "more_results", "eatlog_booking_available", "error_code"),
}


def project_customer(name, result):
    """Return only user-facing READ fields; server account scope is enforced upstream."""
    fields = CUSTOMER_FIELDS.get(name)
    if not fields or not isinstance(result, dict) or result.get("status") not in (
            "ok", "no_results", "not_found", "unavailable"):
        return None
    return {"kind": name, "status": result["status"],
            **{key: result[key] for key in fields if key in result}}


def project(name, result):
    view = _project_card(name, result)
    if not view or not any(key in result for key in ("groups", "series", "aggregates", "buckets")):
        return view
    from . import conversation_reports, report_fields
    if view["kind"] in conversation_reports.GROUPS or view["kind"] in report_fields.SOURCES:
        view.update(report_fields.project_groups(result, conversation_reports.FIELDS))
    return view


def _project_card(name, result):
    if not isinstance(result, dict):
        return None
    if name == "store_staff_summary" and result.get("status") == "ok" and result.get("show_roster") is True:
        # Store only a marker. The visible session response resolves current staff.
        return {"kind": name}
    if name in ("store_pos_tables","store_pos_arrivals","store_conversation_index") and result.get("status") in ("ok","no_results"):
        fields = {"tables":("label","pos_state","min_capacity","max_capacity"),
                  "arrivals":("receipt_number","party_size","kind","status","table_label","business_date"),
                  "folders":("name",),"records":("title","created_at")}
        return {"kind":name,"more_results":bool(result.get("more_results")),
                **({"seat_layout":result["seat_layout"]} if name=="store_pos_tables" and result.get("seat_layout") else {}),
                **{k:[{f:r[f] for f in keys if f in r} for r in result[k]] for k,keys in fields.items() if k in result}}
    if name in ("store_phone_groups", "store_anonymous_visits", "store_pos_segments") and result.get("status") == "ok":
        return {"kind": name, **{k:result[k] for k in (
            "period","segments","basis","dimension","menu_name","group_count","reservation_count",
            "visit_count","repeated_groups","party_total") if k in result}}
    if name == "store_coupon_history":
        return {"kind":name, **{k:result[k] for k in ("entries","issued_count","redeemed_count","more_results","source_may_be_truncated")}}
    if name == "store_coupon_totals":
        return {"kind": name, **{key: result[key] for key in ("status", "issued_count", "redeemed_count")}}
    if name == "store_campaigns" and "issued_count" in result:
        return {"kind": name, "status": result["status"], "issued_count": result["issued_count"]}
    if name == "store_phone_booking_form" and result.get("status") == "ok":
        return {"kind":name, **{k:result[k] for k in ("store_id","store_name","timezone")}}
    if name == 'store_unsettled_orders' and result.get('status') == 'ok':
        return {'kind': name, **{k: result.get(k) for k in ('unsettled_count','start_date','end_date')}}
    if name == "store_recall_candidates" and len(result.get("entries", [])) > 1:
        return {"kind":name, "entries":result["entries"]}
    if name == "store_active_waitlist" and result.get("status") in ("ok", "no_results"):
        return {"kind": name, **{key: result[key] for key in
                ("status", "as_of", "timezone", "total_active", "total", "queue_status", "waiting_teams", "called_teams", "waiting_people", "called_people", "offset", "more_results", "next_queue_candidate_ref",
                 "call_execution_available", "entries") if key in result}}
    if name == "store_today_reservation_people" and result.get("status") in ("ok", "no_results"):
        return {"kind": name, **{key: result[key] for key in
                ("status", "scope", "date", "timezone", "total", "offset", "more_results", "reservations") if key in result}}
    if name == "store_current_visitor_people" and result.get("status") in ("ok", "no_results"):
        return {"kind": name, **{key: result[key] for key in
                ("status", "visit_count", "offset", "more_results", "visits", "basis") if key in result}}
    if name == "get_own_store_operations" and result.get("status") == "ok":
        return {"kind": name, **{key: result[key] for key in
                ("store", "weekly_hours", "hours_exceptions", "exceptions_window_days", "exceptions_offset",
                 "weekly_hours_more_results", "exceptions_more_results", "scheduled_open_now",
                 "hours_as_of", "local_weekday") if key in result}}
    if name in ("store_operations_report", "store_pos_report", "store_recorded_payments", "store_booking_comparison",
                "store_repeat_visits", "store_daily_report", "store_current_waiting",
                "store_current_visits") and result.get("status") == "ok":
        allowed = {
            "store_operations_report": ("period", "reservation_total", "reservation_by_status", "cancellation_percent", "no_show_percent", "waitlist_total", "waitlist_by_status", "visit_count", "guest_count", "hourly_arrivals", "admitted_sample", "average_wait_minutes", "median_wait_minutes", "max_wait_minutes", "over_day_count", "call_sample", "average_call_to_admit_minutes", "basis"),
            "store_booking_comparison": ("current_period", "previous_period", "current", "previous", "basis"),
            "store_pos_report": ("period", "orders_by_status", "popular_menu", "basis"),
            "store_recorded_payments": ("period", "current", "previous", "previous_start", "previous_end", "basis"),
            "store_repeat_visits": ("period", "identified_customers", "returning_customers", "return_rate_pct", "cancelled_count", "basis"),
            "store_daily_report": ("days", "timezone", "period_start", "period_end", "visit_count", "visitor_count", "paid_totals_by_currency", "refund_totals_by_currency", "net_totals_by_currency", "daily", "basis"),
            "store_current_waiting": ("date", "timezone", "waiting_teams", "called_teams", "waiting_people", "called_people", "estimated_minutes", "basis"),
            "store_current_visits": ("visit_count", "guest_count", "offset", "visits", "more_results", "basis"),
        }[name]
        return {"kind": name, **{key: result[key] for key in allowed if key in result}}
    if name in ("store_order_detail", "store_customer_name_candidates", "store_booking_name_candidates", "store_field_customer_candidates",
                "store_booking_status_list", "store_reviews",
                "store_complaints", "store_complaint", "store_refunds", "store_review_report") and result.get("status") in ("ok", "no_results"):
        allowed = {
            "store_order_detail": ("order",),
            "store_customer_name_candidates": ("total", "offset", "ambiguous", "more_results", "candidates"),
            "store_booking_name_candidates": ("kind", "ambiguous", "more_results", "candidates"),
            "store_field_customer_candidates": ("total", "offset", "ambiguous", "more_results", "candidates", "basis"),
            "store_booking_status_list": ("kind", "period", "status_filter", "total", "offset", "more_results", "records"),
            "store_reviews": ("reviews", "more_results", "source_may_be_truncated"),
            "store_complaints": ("complaints", "more_results", "source_may_be_truncated"),
            "store_complaint": ("complaint",),
            "store_refunds": ("period", "totals", "total", "offset", "refunds", "more_results", "basis"),
            "store_review_report": ("period", "review_count", "replied_count", "unanswered_count", "average_rating", "reviews", "source_may_be_truncated", "basis"),
        }[name]
        content = {key: result[key] for key in allowed if key in result}
        if name == "store_booking_status_list":
            content["booking_kind"] = content.pop("kind", None)
        return {"kind": name, "status": result["status"], **content}
    if name in ("store_menu_settings", "store_pos_menu") and result.get("status") in ("ok", "no_results"):
        return {"kind": name, **{key: result[key] for key in
                ("scope", "registered_count", "active_count", "inactive_count", "matched_count",
                 "shown", "more_results", "menus") if key in result}}
    if name == "store_current_policy" and result.get("status") in ("ok", "not_configured"):
        return {"kind": name, "status": result["status"], "policy": result.get("policy")}
    if name == "store_layout_overview" and result.get("status") == "ok":
        return {"kind": name, **{key: result[key] for key in
                ("registered_count", "active_count", "inactive_count", "max_capacity_without_parent_duplicates",
                 "capacity_basis", "plan_status", "plan_version", "canvas_width", "canvas_height",
                 "tables", "tables_more_results", "placements", "placements_more_results")}}
    if name == "store_current_seats" and result.get("status") in ("ok", "not_configured", "ambiguous"):
        return {"kind": name, "status": result["status"], **{key: result[key] for key in
                ("as_of", "plan_version", "seat_layout", "active_placed_count", "counts", "waiting_teams", "called_teams", "waiting_people", "called_people", "tables", "more_results")
                if key in result}}
    if name == "store_selected_customer_membership" and result.get("status") == "not_found":
        return {"kind": name, "status": "not_found"}
    if result.get("status") not in ("ok", "no_results"):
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
                "visit_count_by_channel":[{"entry_channel":v["entry_channel"],"visit_count":v["visit_count"]}
                                          for v in summary.get("visit_count_by_channel",[])],
                "start": summary.get("period_start"), "end": summary.get("period_end"),
                "paid_totals_by_currency": [{"currency": row["currency"], "paid_amount": str(row["paid_amount"]),
                                             **{key:str(row[key]) for key in ("refund_amount","net_amount") if row.get(key) is not None},
                                             **{key:str(row[key]) for key in ("attributed_amount","unattributed_amount")
                                                if row.get(key) is not None}}
                                           for row in summary.get("paid_totals_by_currency", [])]}
    if name == "store_no_show_report" and result["status"] == "ok":
        return {"kind": name, **{key: result[key] for key in
                ("timezone", "days", "period_start", "period_end", "reservation_count", "no_show_count",
                 "grace_expired_count", "cancelled_count", "daily", "basis") if key in result}}
    if name == "store_selected_customer_membership" and result["status"] == "ok":
        return {"kind": name, **{key: result[key] for key in
                ("customer_ref", "member_status", "joined_at", "points_balance", "available_coupon_count",
                 "points", "points_more_results", "coupons", "coupons_more_results",
                 "benefits", "benefits_more_results", "basis") if key in result}}
    if name in ("store_customer_visit_analysis", "store_customer_booking_analysis",
                "store_customer_payment_menu_analysis") and result["status"] == "ok":
        return {"kind": name, **{key: value for key, value in result.items() if key != "status"}}
    if name == "store_customer_overview" and result["status"] == "ok":
        return {"kind": name, "customer_count": result.get("customer_count")}
    if name == "store_complaint_summary" and result["status"] == "ok":
        return {"kind": name, "complaint_counts": result.get("complaint_counts", [])}
    if name == "store_customer_attributed_payments" and result["status"] == "ok":
        return {"kind": name, "customer_ref": result.get("customer_ref"),
                "attribution_status": result.get("attribution_status"),
                "personal_payment_totals_by_currency": result.get("personal_payment_totals_by_currency", [])}
    if name == "store_customer" and result["status"] == "ok":
        customer = result.get("customer", {})
        return {"kind": name, "data": {key: customer[key] for key in
                ("customer_ref", "status", "visit_count", "more_visits") if key in customer},
                "visits": [{key: visit[key] for key in
                            ("visit_id", "entry_channel", "status", "arrived_at", "completed_at") if key in visit}
                           for visit in customer.get("visits", [])[:20]]}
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


def attach_customer_labels(view, account_id, store_id):
    """UI-only scoped identity lookup; tool result sent to the model stays opaque."""
    if view.get("kind") not in ("store_customer_name_candidates", "store_field_customer_candidates"):
        return view
    from .merchant.extra_reads import customer_card_labels
    crm = view["kind"] == "store_customer_name_candidates"
    ids = [row["customer_ref" if crm else "record_id"] for row in view.get("candidates", [])]
    return {**view, "display_labels": customer_card_labels(account_id, store_id, "crm" if crm else "booking", ids)}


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
