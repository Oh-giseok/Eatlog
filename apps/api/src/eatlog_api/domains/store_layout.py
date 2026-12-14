"""Store-owned table settings and floor-plan publication (M02)."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from psycopg import errors
from psycopg.types.json import Jsonb

from eatlog_api import auth
from eatlog_api.domains.floor_plan_elements import FloorElement
from eatlog_api.domains.store_visit_writes import authorize
from eatlog_api.domains.store_publication_readiness import (
    preserve_published_readiness, publication_guard_snapshot,
)


router = APIRouter(prefix="/stores/{store_id}/settings", tags=["store-layout"])


def fail(code: str, status: int = 409):
    raise HTTPException(status, detail={"code": code})


def lock_store(conn, store_id: UUID):
    # The same lock is used by reservation, waitlist and POS seat writes.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))


class TableCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=120)
    min_capacity: int = Field(ge=1)
    max_capacity: int = Field(ge=1)

    @field_validator("label")
    @classmethod
    def clean_label(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A table label is required")
        return value

    @model_validator(mode="after")
    def valid_capacity(self):
        if self.max_capacity < self.min_capacity:
            raise ValueError("Maximum capacity must be at least minimum capacity")
        return self


class TableUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, min_length=1, max_length=120)
    min_capacity: int | None = Field(default=None, ge=1)
    max_capacity: int | None = Field(default=None, ge=1)
    is_active: bool | None = None

    @field_validator("label")
    @classmethod
    def clean_label(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("A table label is required")
        return value

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("At least one non-null field is required")
        return self


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canvas_width: int = Field(gt=0, le=10000)
    canvas_height: int = Field(gt=0, le=10000)


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table_id: UUID
    x: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    y: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    width: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    height: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    rotation: Decimal = Field(default=Decimal("0"), ge=-180, le=180)
    shape_code: str = Field(default="rectangle", min_length=1, max_length=120)


class PlacementSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placements: list[Placement] = Field(max_length=300)
    elements: list[FloorElement] | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def no_duplicate_table(self):
        ids = [item.table_id for item in self.placements]
        if len(ids) != len(set(ids)):
            raise ValueError("A table can only appear once")
        if self.elements is not None and len({item.id for item in self.elements}) != len(self.elements):
            raise ValueError("A floor element can only appear once")
        return self


def table_row(conn, store_id: UUID, table_id: UUID) -> dict:
    row = conn.execute(
        """SELECT id AS table_id,store_id,label,min_capacity,max_capacity,is_active
           FROM seating_resources WHERE id=%s AND store_id=%s AND resource_kind='table'""",
        (table_id, store_id),
    ).fetchone()
    if row is None:
        fail("TABLE_NOT_FOUND", 404)
    return dict(row)


def plan_row(conn, store_id: UUID, plan_id: UUID) -> dict:
    row = conn.execute(
        """SELECT id AS floor_plan_id,store_id,version,status,canvas_width,canvas_height,
                  effective_from,effective_to,elements
           FROM floor_plan_versions WHERE id=%s AND store_id=%s""",
        (plan_id, store_id),
    ).fetchone()
    if row is None:
        fail("FLOOR_PLAN_NOT_FOUND", 404)
    placements = conn.execute(
        """SELECT p.resource_id AS table_id,r.label,p.x,p.y,p.width,p.height,p.rotation,p.shape_code
           FROM floor_plan_placements p JOIN seating_resources r
             ON (r.id,r.store_id)=(p.resource_id,p.store_id)
           WHERE p.floor_plan_id=%s AND p.store_id=%s ORDER BY r.label,r.id""",
        (plan_id, store_id),
    ).fetchall()
    return {**dict(row), "placements": [dict(item) for item in placements]}


def has_blocking_allocation(conn, store_id: UUID, table_id: UUID | None = None) -> bool:
    query = """SELECT 1 FROM seat_allocations a
               WHERE a.store_id=%s AND a.is_blocking AND a.ends_at>now()"""
    params = [store_id]
    if table_id is not None:
        query += """ AND EXISTS(
          SELECT 1 FROM seating_resources target JOIN seating_resources allocated
            ON allocated.id=a.resource_id AND allocated.store_id=target.store_id
          WHERE target.id=%s AND target.store_id=a.store_id
            AND (allocated.id=target.id OR allocated.parent_resource_id=target.id
                 OR target.parent_resource_id=allocated.id))"""
        params.append(table_id)
    return conn.execute(query + " LIMIT 1", params).fetchone() is not None


@router.get("/tables")
def list_tables(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        return [dict(row) for row in conn.execute(
            """SELECT id AS table_id,store_id,label,min_capacity,max_capacity,is_active
               FROM seating_resources WHERE store_id=%s AND resource_kind='table'
               ORDER BY label,id""", (store_id,),
        ).fetchall()]


@router.post("/tables", status_code=201)
def create_table(store_id: UUID, request: TableCreate,
                 account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    try:
        with auth.service_connection() as conn, conn.transaction():
            lock_store(conn, store_id)
            authorize(conn, account["id"], store_id, "stores.settings.manage")
            table_id = uuid4()
            conn.execute(
                """INSERT INTO seating_resources
                   (id,store_id,resource_kind,label,min_capacity,max_capacity)
                   VALUES (%s,%s,'table',%s,%s,%s)""",
                (table_id, store_id, request.label, request.min_capacity, request.max_capacity),
            )
            return table_row(conn, store_id, table_id)
    except errors.UniqueViolation as exc:
        raise HTTPException(409, detail={"code": "TABLE_LABEL_EXISTS"}) from exc


@router.patch("/tables/{table_id}")
def update_table(store_id: UUID, table_id: UUID, request: TableUpdate,
                 account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    try:
        with auth.service_connection() as conn, conn.transaction():
            lock_store(conn, store_id)
            authorize(conn, account["id"], store_id, "stores.settings.manage")
            old = table_row(conn, store_id, table_id)
            previous_missing = publication_guard_snapshot(conn, store_id)
            changes = request.model_dump(exclude_unset=True)
            next_row = {**old, **changes}
            if next_row["max_capacity"] < next_row["min_capacity"]:
                fail("INVALID_CAPACITY", 422)
            if any(next_row[key] != old[key] for key in ("min_capacity", "max_capacity", "is_active")):
                if has_blocking_allocation(conn, store_id, table_id):
                    fail("TABLE_HAS_ACTIVE_ALLOCATION")
            assignments = ", ".join(f"{key}=%s" for key in changes)
            conn.execute(
                f"UPDATE seating_resources SET {assignments} WHERE id=%s AND store_id=%s",
                (*changes.values(), table_id, store_id),
            )
            preserve_published_readiness(conn, store_id, previous_missing)
            return table_row(conn, store_id, table_id)
    except errors.UniqueViolation as exc:
        raise HTTPException(409, detail={"code": "TABLE_LABEL_EXISTS"}) from exc


@router.get("/floor-plans")
def list_plans(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        ids = conn.execute(
            "SELECT id FROM floor_plan_versions WHERE store_id=%s ORDER BY version DESC", (store_id,),
        ).fetchall()
        return [plan_row(conn, store_id, row["id"]) for row in ids]


@router.post("/floor-plans/drafts", status_code=201)
def create_draft(store_id: UUID, request: PlanDraft,
                 account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        lock_store(conn, store_id)
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        if conn.execute(
            "SELECT 1 FROM floor_plan_versions WHERE store_id=%s AND status='draft' LIMIT 1", (store_id,),
        ).fetchone():
            fail("FLOOR_PLAN_DRAFT_EXISTS")
        version = conn.execute(
            "SELECT COALESCE(MAX(version),0)+1 AS next_version FROM floor_plan_versions WHERE store_id=%s",
            (store_id,),
        ).fetchone()["next_version"]
        plan_id = uuid4()
        conn.execute(
            """INSERT INTO floor_plan_versions
               (id,store_id,version,status,canvas_width,canvas_height,elements)
               VALUES (%s,%s,%s,'draft',%s,%s,
                 (SELECT elements FROM floor_plan_versions WHERE store_id=%s AND status='published'
                  AND effective_from<=now() AND (effective_to IS NULL OR effective_to>now())
                  ORDER BY effective_from DESC,version DESC LIMIT 1))""",
            (plan_id, store_id, version, request.canvas_width, request.canvas_height, store_id),
        )
        return plan_row(conn, store_id, plan_id)


@router.patch("/floor-plans/{plan_id}")
def resize_draft(store_id: UUID, plan_id: UUID, request: PlanDraft,
                 account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        lock_store(conn, store_id)
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        plan = plan_row(conn, store_id, plan_id)
        if plan["status"] != "draft":
            fail("FLOOR_PLAN_NOT_DRAFT")
        if any(p["x"] + p["width"] > request.canvas_width or
               p["y"] + p["height"] > request.canvas_height for p in plan["placements"]):
            fail("PLACEMENT_OUT_OF_BOUNDS", 422)
        if any(p["x"] + p["width"] > request.canvas_width or
               p["y"] + p["height"] > request.canvas_height for p in plan["elements"] or []):
            fail("FLOOR_ELEMENT_OUT_OF_BOUNDS", 422)
        conn.execute(
            """UPDATE floor_plan_versions SET canvas_width=%s,canvas_height=%s
               WHERE id=%s AND store_id=%s""",
            (request.canvas_width, request.canvas_height, plan_id, store_id),
        )
        return plan_row(conn, store_id, plan_id)


@router.put("/floor-plans/{plan_id}/placements")
def replace_placements(store_id: UUID, plan_id: UUID, request: PlacementSet,
                       account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        lock_store(conn, store_id)
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        plan = plan_row(conn, store_id, plan_id)
        if plan["status"] != "draft":
            fail("FLOOR_PLAN_NOT_DRAFT")
        for item in request.placements:
            table = table_row(conn, store_id, item.table_id)
            if not table["is_active"]:
                fail("TABLE_INACTIVE")
            if item.x + item.width > plan["canvas_width"] or item.y + item.height > plan["canvas_height"]:
                fail("PLACEMENT_OUT_OF_BOUNDS", 422)
        if request.elements is not None:
            if any(item.x + item.width > plan["canvas_width"] or
                   item.y + item.height > plan["canvas_height"] for item in request.elements):
                fail("FLOOR_ELEMENT_OUT_OF_BOUNDS", 422)
            conn.execute(
                "UPDATE floor_plan_versions SET elements=%s WHERE id=%s AND store_id=%s",
                (Jsonb([item.model_dump(exclude_none=True) for item in request.elements]), plan_id, store_id),
            )
        conn.execute(
            "DELETE FROM floor_plan_placements WHERE floor_plan_id=%s AND store_id=%s",
            (plan_id, store_id),
        )
        for item in request.placements:
            conn.execute(
                """INSERT INTO floor_plan_placements
                   (id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (uuid4(), store_id, plan_id, item.table_id, item.x, item.y,
                 item.width, item.height, item.rotation, item.shape_code),
            )
        return plan_row(conn, store_id, plan_id)


@router.post("/floor-plans/{plan_id}/publish")
def publish_plan(store_id: UUID, plan_id: UUID,
                 account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        lock_store(conn, store_id)
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        plan = plan_row(conn, store_id, plan_id)
        if plan["status"] != "draft":
            fail("FLOOR_PLAN_NOT_DRAFT")
        if not plan["placements"]:
            fail("FLOOR_PLAN_EMPTY")
        if any(p["x"] + p["width"] > plan["canvas_width"] or
               p["y"] + p["height"] > plan["canvas_height"] for p in plan["elements"] or []):
            fail("FLOOR_ELEMENT_OUT_OF_BOUNDS", 422)
        if has_blocking_allocation(conn, store_id):
            fail("FLOOR_PLAN_HAS_ACTIVE_ALLOCATION")
        if conn.execute(
            """SELECT 1 FROM floor_plan_versions WHERE store_id=%s AND status='published'
               AND effective_from>now() LIMIT 1""", (store_id,),
        ).fetchone():
            fail("FLOOR_PLAN_SCHEDULED")
        if conn.execute(
            """SELECT 1 FROM floor_plan_placements p JOIN seating_resources r
                 ON (r.id,r.store_id)=(p.resource_id,p.store_id)
               WHERE p.floor_plan_id=%s AND p.store_id=%s AND NOT r.is_active LIMIT 1""",
            (plan_id, store_id),
        ).fetchone():
            fail("FLOOR_PLAN_HAS_INACTIVE_TABLE")
        at = conn.execute("SELECT statement_timestamp() AS at").fetchone()["at"]
        conn.execute(
            """UPDATE floor_plan_versions SET effective_to=%s
               WHERE store_id=%s AND status='published' AND effective_from<=%s
                 AND (effective_to IS NULL OR effective_to>%s)""",
            (at, store_id, at, at),
        )
        conn.execute(
            """UPDATE floor_plan_versions SET status='published',effective_from=%s
               WHERE id=%s AND store_id=%s""", (at, plan_id, store_id),
        )
        return plan_row(conn, store_id, plan_id)
