"""M01 menu settings and the same-store active menu read for the virtual POS."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from eatlog_api import auth
from eatlog_api.domains.store_media import remove_asset_files
from eatlog_api.domains.store_publication_readiness import (
    preserve_published_readiness, publication_guard_snapshot,
)
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}", tags=["store-menu"])
MenuKind = Literal["food", "side", "drink", "alcohol"]
MenuGroup = Annotated[str, Field(min_length=1, max_length=40)]


class MenuCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    current_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="KRW", pattern=r"^[A-Z]{3}$")
    image_asset_id: UUID | None = None
    is_representative: bool = False
    menu_kind: MenuKind = "food"
    menu_group: MenuGroup = "기본 메뉴"
    is_best: bool = False

    @field_validator("menu_group", mode="before")
    @classmethod
    def clean_group(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A menu name is required")
        return value

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class MenuUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    current_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    is_active: bool | None = None
    image_asset_id: UUID | None = None
    is_representative: bool | None = None
    menu_kind: MenuKind | None = None
    menu_group: MenuGroup | None = None
    is_best: bool | None = None

    @field_validator("menu_group", mode="before")
    @classmethod
    def clean_group(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("A menu name is required")
        return value

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set - {"description", "image_asset_id"}
        ):
            raise ValueError("At least one valid field is required")
        return self


def read_menu(conn, store_id: UUID, menu_item_id: UUID) -> dict:
    row = conn.execute(
        """SELECT id AS menu_item_id,store_id,name,description,current_price,currency,
                  is_active,image_asset_id,is_representative,menu_kind,menu_group,is_best
           FROM menu_items WHERE id=%s AND store_id=%s""",
        (menu_item_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "MENU_ITEM_NOT_FOUND"})
    return {
        **dict(row),
        "image_url": (f"/stores/{store_id}/settings/menu-images/{row['image_asset_id']}/thumb"
                      if row["image_asset_id"] else None),
    }


def require_image(conn, store_id: UUID, asset_id: UUID | None) -> None:
    if asset_id is None:
        return
    row = conn.execute(
        """SELECT 1 FROM media_assets
           WHERE id=%s AND store_id=%s AND status='ready'
             AND (expires_at IS NULL OR expires_at>now()) FOR SHARE""",
        (asset_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(422, detail={"code": "MENU_IMAGE_UNAVAILABLE"})


def retain_image(conn, store_id: UUID, asset_id: UUID | None) -> None:
    if asset_id is not None:
        conn.execute(
            "UPDATE media_assets SET expires_at=NULL WHERE id=%s AND store_id=%s",
            (asset_id, store_id),
        )


def prepare_representative(conn, store_id: UUID, currency: str, active: bool, menu_kind: str) -> None:
    if currency != "KRW" or not active or menu_kind not in ("food", "side"):
        raise HTTPException(422, detail={"code": "REPRESENTATIVE_MENU_REQUIRES_ACTIVE_KRW"})
    conn.execute(
        "UPDATE menu_items SET is_representative=false WHERE store_id=%s AND is_representative",
        (store_id,),
    )


def prepare_best(conn, store_id: UUID, kind: str, group: str) -> None:
    conn.execute(
        """UPDATE menu_items SET is_best=false
           WHERE store_id=%s AND menu_kind=%s AND lower(btrim(menu_group))=lower(%s) AND is_best""",
        (store_id, kind, group),
    )


@router.get("/settings/menu")
def list_menu_settings(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        return [{
            **dict(row),
            "image_url": (f"/stores/{store_id}/settings/menu-images/{row['image_asset_id']}/thumb"
                          if row["image_asset_id"] else None),
        } for row in conn.execute(
            """SELECT id AS menu_item_id,store_id,name,description,current_price,currency,
                      is_active,image_asset_id,is_representative,menu_kind,menu_group,is_best
               FROM menu_items WHERE store_id=%s ORDER BY name,id""", (store_id,),
        ).fetchall()]


@router.post("/settings/menu", status_code=201)
def create_menu_item(
    store_id: UUID, request: MenuCreate,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        require_image(conn, store_id, request.image_asset_id)
        if request.is_representative:
            prepare_representative(conn, store_id, request.currency, True, request.menu_kind)
        if request.is_best:
            prepare_best(conn, store_id, request.menu_kind, request.menu_group)
        menu_item_id = uuid4()
        conn.execute(
            """INSERT INTO menu_items
               (id,store_id,name,description,current_price,currency,is_active,image_asset_id,is_representative,
                menu_kind,menu_group,is_best)
               VALUES (%s,%s,%s,%s,%s,%s,true,%s,%s,%s,%s,%s)""",
            (menu_item_id, store_id, request.name, request.description,
             request.current_price, request.currency, request.image_asset_id, request.is_representative,
             request.menu_kind, request.menu_group, request.is_best),
        )
        retain_image(conn, store_id, request.image_asset_id)
        return read_menu(conn, store_id, menu_item_id)


@router.patch("/settings/menu/{menu_item_id}")
def update_menu_item(
    store_id: UUID, menu_item_id: UUID, request: MenuUpdate,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        menu = read_menu(conn, store_id, menu_item_id)
        previous_missing = publication_guard_snapshot(conn, store_id)
        changes = request.model_dump(exclude_unset=True)
        currency = changes.get("currency", menu["currency"])
        active = changes.get("is_active", menu["is_active"])
        kind = changes.get("menu_kind", menu["menu_kind"])
        group = changes.get("menu_group", menu["menu_group"])
        if changes.get("is_representative"):
            prepare_representative(conn, store_id, currency, active, kind)
        elif menu["is_representative"] and (not active or currency != "KRW" or kind not in ("food", "side")):
            changes["is_representative"] = False
        if not active:
            changes["is_best"] = False
        elif changes.get("is_best", menu["is_best"]) and (
            "is_best" in changes or kind != menu["menu_kind"] or group != menu["menu_group"]
        ):
            prepare_best(conn, store_id, kind, group)
            changes["is_best"] = True
        if "image_asset_id" in changes:
            require_image(conn, store_id, changes["image_asset_id"])
        assignments = ", ".join(f"{field}=%s" for field in changes)
        conn.execute(
            f"UPDATE menu_items SET {assignments} WHERE id=%s AND store_id=%s",
            (*changes.values(), menu_item_id, store_id),
        )
        if "image_asset_id" in changes:
            retain_image(conn, store_id, changes["image_asset_id"])
        preserve_published_readiness(conn, store_id, previous_missing)
        return read_menu(conn, store_id, menu_item_id)


@router.delete("/settings/menu/{menu_item_id}", status_code=204)
def delete_menu_item(
    store_id: UUID, menu_item_id: UUID,
    account: Annotated[dict, Depends(auth.current_account)],
) -> None:
    orphan_asset_id = None
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        menu = read_menu(conn, store_id, menu_item_id)
        previous_missing = publication_guard_snapshot(conn, store_id)
        conn.execute(
            """UPDATE sales_order_items SET menu_item_id=NULL
               WHERE store_id=%s AND menu_item_id=%s""",
            (store_id, menu_item_id),
        )
        conn.execute("DELETE FROM menu_items WHERE id=%s AND store_id=%s", (menu_item_id, store_id))
        asset_id = menu["image_asset_id"]
        if asset_id is not None:
            orphan = conn.execute(
                """DELETE FROM media_assets a WHERE a.id=%s AND a.store_id=%s
                   AND NOT EXISTS(SELECT 1 FROM menu_items m
                                  WHERE m.store_id=a.store_id AND m.image_asset_id=a.id)
                   AND NOT EXISTS(SELECT 1 FROM store_images si
                                  WHERE si.store_id=a.store_id AND si.asset_id=a.id)
                   RETURNING a.id""",
                (asset_id, store_id),
            ).fetchone()
            orphan_asset_id = orphan["id"] if orphan else None
        preserve_published_readiness(conn, store_id, previous_missing)
    if orphan_asset_id is not None:
        remove_asset_files(orphan_asset_id)


@router.get("/pos/menu")
def list_pos_menu(
    store_id: UUID, account: Annotated[dict, Depends(auth.current_account)],
) -> list[dict]:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "pos.manage")
        return [{
            **dict(row),
            "image_url": (f"/stores/{store_id}/pos/menu-images/{row['image_asset_id']}/thumb"
                          if row["image_asset_id"] else None),
        } for row in conn.execute(
            """SELECT id AS menu_item_id,name,description,current_price,currency,image_asset_id,
                      menu_kind,menu_group,is_best,is_representative
               FROM menu_items WHERE store_id=%s AND is_active ORDER BY name,id""",
            (store_id,),
        ).fetchall()]
