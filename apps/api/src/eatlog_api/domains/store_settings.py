"""M01 store settings: basic information and factual setup progress."""

from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize
from .visit_purposes import Choices, store_purposes_sql


router = APIRouter(prefix="/stores/{store_id}/settings", tags=["store-settings"])
FoodCategory = Literal["한식", "중식", "일식", "양식", "분식"]


class BasicStoreUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = Field(default=None, min_length=1)
    timezone: str | None = Field(default=None, min_length=1, max_length=120)
    food_category: FoodCategory | None = None
    visit_purposes: Choices | None = None

    @field_validator("name", "address", "timezone")
    @classmethod
    def nonblank(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Field must not be blank")
        return value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError("Unknown timezone") from exc
        return value

    @model_validator(mode="after")
    def provided_fields(self):
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("At least one non-null field is required")
        return self


def read_settings(conn, store_id: UUID, role_code: str) -> dict:
    row = conn.execute(
        f"""SELECT s.id AS store_id,s.name,s.address,s.timezone,s.is_published,
                  {store_purposes_sql('s.id')},
                  btrim(s.name)<>'' AND btrim(s.address)<>'' AND btrim(s.timezone)<>'' AS has_basic_info,
                  (SELECT fc.name FROM store_food_categories sfc
                   JOIN food_categories fc ON fc.id=sfc.food_category_id
                   WHERE sfc.store_id=s.id AND fc.status='active'
                     AND fc.parent_id IS NULL
                     AND fc.name IN ('한식','중식','일식','양식','분식')
                     AND fc.parent_id IS NULL
                     AND fc.name IN ('한식','중식','일식','양식','분식')
                   ORDER BY sfc.created_at,sfc.id LIMIT 1) AS food_category,
                  EXISTS(SELECT 1 FROM seating_resources r
                         WHERE r.store_id=s.id AND r.is_active) AS has_active_tables,
                  EXISTS(SELECT 1 FROM floor_plan_versions f
                         WHERE f.store_id=s.id AND f.status='published'
                           AND f.effective_from<=now()
                           AND (f.effective_to IS NULL OR f.effective_to>now())) AS has_published_floor_plan,
                  EXISTS(SELECT 1 FROM menu_items m
                         WHERE m.store_id=s.id AND m.is_active) AS has_active_menu_items,
                  EXISTS(SELECT 1 FROM operating_hours h
                         WHERE h.store_id=s.id) AS has_operating_hours,
                  EXISTS(SELECT 1 FROM operating_policies p
                         WHERE p.store_id=s.id AND p.effective_from<=now()
                           AND (p.effective_to IS NULL OR p.effective_to>now())) AS has_effective_policy,
                  (SELECT si.asset_id FROM store_images si JOIN media_assets a
                     ON (a.id,a.store_id)=(si.asset_id,si.store_id)
                    WHERE si.store_id=s.id AND si.display_order=0 AND a.status='ready'
                    LIMIT 1) AS representative_image_asset_id
           FROM stores s WHERE s.id=%s AND s.status='active'""",
        (store_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})
    return {
        "store_id": row["store_id"],
        "name": row["name"],
        "address": row["address"],
        "timezone": row["timezone"],
        "food_category": row["food_category"],
        "visit_purposes": row["visit_purposes"],
        "is_published": row["is_published"],
        "representative_image_asset_id": row["representative_image_asset_id"],
        "representative_image_url": (
            f"/stores/{store_id}/settings/store-images/{row['representative_image_asset_id']}/thumb"
            if row["representative_image_asset_id"] else None
        ),
        "role_code": role_code,
        "setup_progress": {
            "basic_info": row["has_basic_info"],
            "food_category": row["food_category"] is not None,
            "active_tables": row["has_active_tables"],
            "published_floor_plan": row["has_published_floor_plan"],
            "active_menu_items": row["has_active_menu_items"],
            "operating_hours": row["has_operating_hours"],
            "effective_policy": row["has_effective_policy"],
        },
    }


@router.get("")
def get_settings(
    store_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "stores.settings.read")
        return read_settings(conn, store_id, staff["role_code"])


@router.patch("")
def update_settings(
    store_id: UUID,
    request: BasicStoreUpdate,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    changes = request.model_dump(exclude_unset=True)
    food_category = changes.pop("food_category", None)
    purposes = changes.pop("visit_purposes", None)
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        staff = authorize(conn, account["id"], store_id, "stores.settings.manage")
        if purposes is not None:
            conn.execute("DELETE FROM store_visit_purposes WHERE store_id=%s", (store_id,))
            conn.execute(
                "INSERT INTO store_visit_purposes(store_id,purpose) SELECT %s,unnest(%s::text[])",
                (store_id, purposes),
            )
        if "timezone" in changes:
            current = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
            if current["timezone"] != changes["timezone"]:
                upcoming = conn.execute(
                    """SELECT EXISTS(
                         SELECT 1 FROM reservations
                         WHERE store_id=%s AND scheduled_end>now()
                           AND status IN ('confirmed','called','grace_expired')
                       ) OR EXISTS(
                         SELECT 1 FROM waitlist_entries
                         WHERE store_id=%s AND is_active
                       ) AS busy""",
                    (store_id, store_id),
                ).fetchone()
                if upcoming["busy"]:
                    raise HTTPException(409, detail={"code": "STORE_TIMEZONE_LOCKED"})
        if changes:
            assignments = ", ".join(f"{field}=%s" for field in changes)
            conn.execute(
                f"UPDATE stores SET {assignments} WHERE id=%s AND status='active'",
                (*changes.values(), store_id),
            )
        if food_category is not None:
            category = conn.execute(
                """SELECT id FROM food_categories WHERE name=%s AND status='active'
                   AND parent_id IS NULL ORDER BY created_at,id LIMIT 1""",
                (food_category,),
            ).fetchone()
            if category is None:
                raise HTTPException(422, detail={"code": "FOOD_CATEGORY_UNAVAILABLE"})
            conn.execute("DELETE FROM store_food_categories WHERE store_id=%s", (store_id,))
            conn.execute(
                """INSERT INTO store_food_categories(id,store_id,food_category_id)
                   VALUES (gen_random_uuid(),%s,%s)""",
                (store_id, category["id"]),
            )
        return read_settings(conn, store_id, staff["role_code"])
