"""M01 1F: factual setup checks before a separate owner-initiated publication."""

from typing import Annotated
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/settings", tags=["store-publication-readiness"])


def evaluate_publication_readiness(conn, store_id: UUID) -> dict:
    """Use the same DB checks again under the store lock when stage 2 publishes."""
    row = conn.execute(
        """SELECT s.id,s.name,s.address,s.timezone,s.is_published,
                  statement_timestamp() AS evaluated_at,
                  (SELECT count(*) FROM seating_resources r
                   WHERE r.store_id=s.id AND r.resource_kind='table' AND r.is_active)
                   AS active_tables,
                  (SELECT count(*) FROM floor_plan_versions f
                   WHERE f.store_id=s.id AND f.status='published'
                     AND f.effective_from<=statement_timestamp()
                     AND (f.effective_to IS NULL OR f.effective_to>statement_timestamp())) AS current_plans,
                  (SELECT count(*) FROM floor_plan_placements p
                   JOIN floor_plan_versions f ON (f.id,f.store_id)=(p.floor_plan_id,p.store_id)
                   JOIN seating_resources r ON (r.id,r.store_id)=(p.resource_id,p.store_id)
                   WHERE p.store_id=s.id AND f.status='published'
                     AND f.effective_from<=statement_timestamp()
                     AND (f.effective_to IS NULL OR f.effective_to>statement_timestamp())
                     AND r.resource_kind='table' AND r.is_active) AS placed_active_tables,
                  (SELECT count(*) FROM menu_items m WHERE m.store_id=s.id
                     AND m.is_active AND btrim(m.name)<>'' AND m.current_price>0)
                   AS active_menu_items,
                  (SELECT count(*) FROM store_food_categories sfc
                   JOIN food_categories fc ON fc.id=sfc.food_category_id
                   WHERE sfc.store_id=s.id AND fc.status='active'
                     AND fc.parent_id IS NULL
                     AND fc.name IN ('한식','중식','일식','양식','분식')) AS food_categories,
                  (SELECT count(*) FROM operating_hours h WHERE h.store_id=s.id
                     AND h.period_kind='open') AS opening_periods,
                  (SELECT count(*) FROM operating_policies p WHERE p.store_id=s.id
                     AND p.effective_from<=statement_timestamp()
                     AND (p.effective_to IS NULL OR p.effective_to>statement_timestamp())
                     AND p.confirmation_mode='instant' AND p.booking_unit='table'
                     AND (NOT p.reservation_enabled OR
                          (p.slot_minutes IS NOT NULL AND p.occupancy_minutes IS NOT NULL
                           AND p.no_show_grace_minutes IS NOT NULL))
                     AND (NOT p.waitlist_enabled OR p.waitlist_call_grace_minutes IS NOT NULL))
                   AS complete_current_policies
           FROM stores s WHERE s.id=%s AND s.status='active'""",
        (store_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})
    try:
        valid_timezone = bool(row["timezone"] and ZoneInfo(row["timezone"]))
    except (ZoneInfoNotFoundError, ValueError):
        valid_timezone = False
    checks = [
        {"key": "basic_info", "step": "1A", "count": int(bool(
            row["name"].strip() and row["address"].strip() and valid_timezone)),
         "required_min": 1},
        {"key": "food_category", "step": "1A", "count": row["food_categories"],
         "required_min": 1},
        {"key": "active_tables", "step": "1B", "count": row["active_tables"],
         "required_min": 1},
        {"key": "published_floor_plan", "step": "1B",
         "count": row["placed_active_tables"] if row["current_plans"] == 1 else 0,
         "required_min": 1},
        {"key": "active_menu_items", "step": "1C", "count": row["active_menu_items"],
         "required_min": 1},
        {"key": "operating_hours", "step": "1D", "count": row["opening_periods"],
         "required_min": 1},
        {"key": "effective_policy", "step": "1E",
         "count": row["complete_current_policies"] if row["complete_current_policies"] == 1 else 0,
         "required_min": 1},
    ]
    for check in checks:
        check["complete"] = check["count"] >= check["required_min"]
    missing = [check["key"] for check in checks if not check["complete"]]
    return {"store_id": store_id, "is_published": row["is_published"],
            "ready": not missing, "missing": missing, "checks": checks,
            "evaluated_at": row["evaluated_at"]}


def publication_guard_snapshot(conn, store_id: UUID) -> set[str] | None:
    state = evaluate_publication_readiness(conn, store_id)
    return set(state["missing"]) if state["is_published"] else None


def preserve_published_readiness(conn, store_id: UUID, previous_missing: set[str] | None) -> None:
    if previous_missing is not None:
        state = evaluate_publication_readiness(conn, store_id)
        newly_missing = sorted(set(state["missing"]) - previous_missing)
        if newly_missing:
            raise HTTPException(409, detail={
                "code": "PUBLISHED_STORE_REQUIRES_SETTINGS", "missing": newly_missing,
            })


@router.get("/publication-readiness")
def get_publication_readiness(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        return evaluate_publication_readiness(conn, store_id)


@router.post("/publication")
def publish_store(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    """Expose a ready store to customer search after the owner explicitly requests it."""
    with auth.connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        staff = authorize(conn, account["id"], store_id, "stores.settings.manage")
        if staff["role_code"] != "owner":
            raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})
        state = evaluate_publication_readiness(conn, store_id)
        if state["is_published"]:
            return state
        if not state["ready"]:
            raise HTTPException(409, detail={
                "code": "STORE_PUBLICATION_NOT_READY", "missing": state["missing"],
            })
        conn.execute("UPDATE stores SET is_published=true WHERE id=%s AND is_published=false", (store_id,))
        conn.execute(
            """INSERT INTO store_publication_events
               (id,store_id,actor_account_id,previous_is_published,new_is_published)
               VALUES (%s,%s,%s,false,true)""",
            (uuid4(), store_id, account["id"]),
        )
        return evaluate_publication_readiness(conn, store_id)
