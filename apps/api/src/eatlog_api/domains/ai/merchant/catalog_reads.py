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
                   "is_active": row["is_active"]}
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
