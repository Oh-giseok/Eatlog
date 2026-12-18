from .... import auth
from .waitlist_reads import queue_counts
from ...store_visit_writes import authorize


def floor_snapshot(plan, tables):
    """Card-only geometry, aligned with the returned rows from the same read."""
    fields = ("x", "y", "width", "height", "rotation", "shape_code")
    if not tables or not plan.get("canvas_width") or not plan.get("canvas_height"):
        return {}
    if not all(all(t.get(k) is not None for k in fields[:4]) for t in tables):
        return {}
    return {"seat_layout": {
        "width": plan["canvas_width"], "height": plan["canvas_height"],
        "placements": [{k: t.get(k) for k in fields} for t in tables],
    }}


def _overlaps(left, right, parents):
    return left == right or parents.get(left) == right or parents.get(right) == left


def store_current_seats(account_id, store_id, offset=0):
    with auth.connection() as conn, conn.transaction():
        staff = authorize(conn, account_id, store_id, "seating.manage")
        now = conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]
        plans = conn.execute(
            """SELECT id,version,canvas_width,canvas_height FROM floor_plan_versions WHERE store_id=%s
               AND status='published' AND effective_from<=%s
               AND (effective_to IS NULL OR effective_to>%s) LIMIT 2""",
            (store_id, now, now),
        ).fetchall()
        if len(plans) != 1:
            return {"status": "not_configured" if not plans else "ambiguous",
                    "as_of": now.isoformat(), "scope": "current_published_plan"}
        tables = conn.execute(
            """SELECT r.id,r.parent_resource_id,r.label,r.min_capacity,r.max_capacity,
                      p.x,p.y,p.width,p.height,p.rotation,p.shape_code
               FROM floor_plan_placements p JOIN seating_resources r
                 ON (r.id,r.store_id)=(p.resource_id,p.store_id)
               WHERE p.floor_plan_id=%s AND p.store_id=%s
                 AND r.resource_kind='table' AND r.is_active
               ORDER BY r.label,r.id""",
            (plans[0]["id"], store_id),
        ).fetchall()
        parents = {row["id"]: row["parent_resource_id"] for row in conn.execute(
            "SELECT id,parent_resource_id FROM seating_resources WHERE store_id=%s",
            (store_id,),
        ).fetchall()}
        allocations = conn.execute(
            """SELECT a.resource_id,a.reservation_id,a.waitlist_entry_id,a.visit_id,
                      a.released_at,v.status AS visit_status,r.status AS reservation_status,
                      w.status AS waitlist_status
               FROM seat_allocations a
               LEFT JOIN visits v ON (v.id,v.store_id)=(a.visit_id,a.store_id)
               LEFT JOIN reservations r ON (r.id,r.store_id)=(a.reservation_id,a.store_id)
               LEFT JOIN waitlist_entries w ON (w.id,w.store_id)=(a.waitlist_entry_id,a.store_id)
               WHERE a.store_id=%s AND a.is_blocking AND a.starts_at<=%s
                 AND (a.ends_at>%s OR a.status='called_hold' OR v.status='arrived')""",
            (store_id, now, now),
        ).fetchall()
        blocks = conn.execute(
            """SELECT resource_id FROM seating_blocks
               WHERE store_id=%s AND starts_at<=%s AND ends_at>%s""",
            (store_id, now, now),
        ).fetchall()
        permissions = staff["permissions"]
        can_read_queue = staff["role_code"] == "owner" or (
            isinstance(permissions, dict) and permissions.get("reservations.manage") is True
        )
        queue = queue_counts(conn, store_id) if can_read_queue else {}
    results = []
    counts = {key: 0 for key in ("free", "occupied", "reservation_hold", "waitlist_hold", "restricted", "unknown")}
    for row in tables:
        signals = set()
        for block in blocks:
            if block["resource_id"] is None or _overlaps(row["id"], block["resource_id"], parents):
                signals.add("restricted")
        for allocation in allocations:
            if not _overlaps(row["id"], allocation["resource_id"], parents):
                continue
            if allocation["visit_id"] is not None:
                signals.add("occupied" if allocation["visit_status"] == "arrived" and allocation["released_at"] is None else "unknown")
            elif allocation["waitlist_entry_id"] is not None:
                signals.add("waitlist_hold" if allocation["waitlist_status"] == "called" else "unknown")
            elif allocation["reservation_id"] is not None:
                signals.add("reservation_hold" if allocation["reservation_status"] in ("confirmed", "called", "grace_expired") else "unknown")
            else:
                signals.add("unknown")
        state = next(iter(signals)) if len(signals) == 1 else "unknown" if signals else "free"
        counts[state] += 1
        results.append({"table_ref": str(row["id"]), "name": row["label"], "min_capacity": row["min_capacity"],
                        "max_capacity": row["max_capacity"], "state": state})
    return {"status": "ok", "as_of": now.isoformat(), "scope": "current_published_plan",
            "plan_version": plans[0]["version"], "active_placed_count": len(tables),
            **(floor_snapshot(plans[0], tables) if offset == 0 and len(tables) <= 50 else {}),
            "counts": counts, **queue, "tables": results[offset:offset + 50],
            "shown": len(results[offset:offset + 50]), "more_results": len(results) > offset + 50,
            "note": "Free means no current occupancy, hold or restriction; it does not prove reservation availability."}
