from datetime import datetime, timezone

from .... import auth
from ... import store_layout, store_menu, store_policies
from ...store_visit_writes import authorize


def store_menu_settings(account_id, store_id, query=None, offset=0):
    rows = store_menu.list_menu_settings(store_id, {"id": account_id})
    filtered = [row for row in rows if not query or query.casefold() in row["name"].casefold()]
    return {
        "status": "ok" if filtered else "no_results", "scope": "all_registered_menus",
        "registered_count": len(rows),
        "active_count": sum(row["is_active"] for row in rows),
        "inactive_count": sum(not row["is_active"] for row in rows),
        "matched_count": len(filtered), "shown": len(filtered[offset:offset + 50]),
        "more_results": len(filtered) > offset + 50,
        "menus": [{"menu_ref": str(row.get("menu_item_id") or f"{row['name']}:{row['current_price']}"), "name": row["name"], "description": row["description"],
                   "price": str(row["current_price"]), "currency": row["currency"],
                   "is_active": row["is_active"], **({"is_representative":row["is_representative"]} if "is_representative" in row else {})}
                  for row in filtered[offset:offset + 50]],
    }


def store_pos_menu(account_id, store_id, query=None, offset=0):
    rows = store_menu.list_pos_menu(store_id, {"id": account_id})
    filtered = [row for row in rows if not query or query.casefold() in row["name"].casefold()]
    return {
        "status": "ok" if filtered else "no_results", "scope": "active_pos_menus_only",
        "active_count": len(rows), "matched_count": len(filtered),
        "shown": len(filtered[offset:offset + 50]), "more_results": len(filtered) > offset + 50,
        "menus": [{"menu_ref": str(row.get("menu_item_id") or f"{row['name']}:{row['current_price']}"), "name": row["name"], "description": row["description"],
                   "price": str(row["current_price"]), "currency": row["currency"],
                   "is_active": True} for row in filtered[offset:offset + 50]],
    }


def store_current_policy(account_id, store_id):
    state = store_policies.get_policies(store_id, {"id": account_id})
    current = state["current_policy"]
    if current is None:
        return {"status": "not_configured", "scope": "current_policy_only"}
    fields = ("version", "effective_from", "reservation_enabled", "waitlist_enabled",
              "confirmation_mode", "booking_unit", "slot_minutes", "occupancy_minutes",
              "no_show_grace_minutes", "waitlist_call_grace_minutes", "cancellation_rule")
    return {"status": "ok", "scope": "current_policy_only",
            "policy": {key: current[key] for key in fields}}


def store_layout_overview(account_id, store_id, offset=0):
    account = {"id": account_id}
    tables = store_layout.list_tables(store_id, account)
    plans = store_layout.list_plans(store_id, account)
    now = datetime.now(timezone.utc)
    current = [plan for plan in plans if plan["status"] == "published"
               and plan["effective_from"] is not None and plan["effective_from"] <= now
               and (plan["effective_to"] is None or now < plan["effective_to"])]
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "stores.settings.read")
        parents = {row["id"]: row["parent_resource_id"] for row in conn.execute(
            "SELECT id,parent_resource_id FROM seating_resources WHERE store_id=%s AND resource_kind='table'",
            (store_id,),
        ).fetchall()}
    active = [row for row in tables if row["is_active"]]
    active_ids = {row["table_id"] for row in active}
    parent_ids = {parents.get(table_id) for table_id in active_ids}
    capacity = sum(row["max_capacity"] for row in active if row["table_id"] not in parent_ids)
    chosen = current[0] if len(current) == 1 else None
    placements = chosen["placements"] if chosen else []
    by_id = {row["table_id"]: row for row in tables}
    return {
        "status": "ok", "registered_count": len(tables), "active_count": len(active),
        "inactive_count": len(tables) - len(active), "max_capacity_without_parent_duplicates": capacity,
        "capacity_basis": "active_leaf_tables_max_capacity",
        "plan_status": "current" if chosen else "not_configured" if not current else "ambiguous",
        "plan_version": chosen["version"] if chosen else None,
        "canvas_width": chosen["canvas_width"] if chosen else None,
        "canvas_height": chosen["canvas_height"] if chosen else None,
        "tables": [{"table_ref": str(row["table_id"]), "name": row["label"], "min_capacity": row["min_capacity"],
                    "max_capacity": row["max_capacity"], "is_active": row["is_active"],
                    "has_parent": parents.get(row["table_id"]) is not None}
                   for row in tables[offset:offset + 50]],
        "tables_more_results": len(tables) > offset + 50,
        "placements": [{"table_ref": str(row["table_id"]), "name": by_id[row["table_id"]]["label"],
                        "x": str(row["x"]), "y": str(row["y"]),
                        "width": str(row["width"]), "height": str(row["height"]),
                        "rotation": str(row["rotation"]), "shape_code": row["shape_code"]}
                       for row in placements[offset:offset + 50] if row["table_id"] in by_id],
        "placements_more_results": len(placements) > offset + 50,
    }


def publication_readiness(account_id, store_id):
    from ...store_publication_readiness import get_publication_readiness
    state = get_publication_readiness(store_id, {"id":account_id})
    return {"status":"ok", "ready":state["ready"], "published":state["is_published"],
            "checks":state["checks"], "missing":state["missing"]}


def pos_operating_hours(account_id, store_id):
    from ...store_hours import get_pos_hours
    state = get_pos_hours(store_id, {"id":account_id})
    return {"status":"ok", "current_status":state["current_status"], "local_date":str(state["local_date"]),
            "periods":[{k:str(r[k]) for k in ("weekday","period_kind","starts_at","ends_at")} for r in state["periods"]],
            "exceptions":[{k:str(r[k]) if r[k] is not None else None for k in ("service_date","is_closed","starts_at","ends_at")}
                          for r in state["exceptions"] if r["service_date"]==state["local_date"]]}


def reservation_journey(account_id, store_id, reservation_id):
    from ...store_reservation_writes import reservation_journey as journey
    result = journey(store_id,reservation_id,{"id":account_id})
    def events(rows):
        return [{"event":r["event_type"], "status":r["to_status"], "at":r["occurred_at"].isoformat()} for r in rows]
    return {"status":"ok", "reservation_status":result["reservation_status"],
            "events":events(result["reservation_events"]), "linked_waitlist":[
                {"number":r["queue_number"], "status":r["status"], "events":events(r["events"])}
                for r in result["linked_waitlist_entries"]]}


def reservation_tables(account_id, store_id):
    from ...store_reservation_writes import list_store_booking_tables
    tables = list_store_booking_tables(store_id, {"id":account_id})
    return {"status":"ok" if tables else "no_results", "tables":[
        {k:r[k] for k in ("label","min_capacity","max_capacity")} for r in tables]}


def visit_orders(account_id, store_id, visit_id):
    from ...store_visit_writes import get_visit_detail
    result = get_visit_detail(store_id,visit_id,{"id":account_id})
    return {"status":"ok", "visit_status":result["visit"].status,
            "orders":[{"status":o["status"], "currency":o["currency"], "amount":str(o["net_amount"]),
                       "ordered_at":o["ordered_at"].isoformat(),"payments":[
                           {k:str(p[k]) for k in ("amount","currency","status","paid_at","refunded_amount")}
                           for p in o["payments"]]} for o in result["orders"]]}


def policy_versions(account_id, store_id):
    result = store_policies.get_policies(store_id,{"id":account_id})
    fields = ("version","effective_from","effective_to","reservation_enabled","waitlist_enabled","slot_minutes",
              "occupancy_minutes","no_show_grace_minutes","waitlist_call_grace_minutes")
    pending = result["pending_policy"]
    return {"status":"ok","pending_version":pending["version"] if pending else None,
            "versions":[{k:r[k] for k in fields} for r in result["versions"][:20]],
            "more_results":len(result["versions"])>20}


def floor_plan_versions(account_id, store_id):
    plans = store_layout.list_plans(store_id,{"id":account_id})
    return {"status":"ok" if plans else "no_results","plans":[
        {"version":p["version"],"status":p["status"],"canvas_width":p["canvas_width"],"canvas_height":p["canvas_height"],
         "table_count":len(p["placements"])} for p in plans[:20]],"more_results":len(plans)>20}
