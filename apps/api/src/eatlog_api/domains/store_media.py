"""Bounded menu image upload; binary files stay outside PostgreSQL and Git."""

import asyncio
import io
import logging
import os
import warnings
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(tags=["store-menu-images"])
logger = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


class RepresentativeImageUpdate(BaseModel):
    asset_id: UUID
Image.MAX_IMAGE_PIXELS = 20_000_000


def media_root() -> Path:
    configured = os.environ.get("EATLOG_MEDIA_ROOT")
    return Path(configured).resolve() if configured else Path(__file__).resolve().parents[5] / "var" / "media"


def remove_asset_files(asset_id: UUID) -> None:
    """Remove only the two generated variants under the configured media root."""
    root = media_root().resolve()
    folder = (root / "menu" / str(asset_id)).resolve()
    if not folder.is_relative_to(root):
        raise ValueError("Image path escapes the media root")
    try:
        (folder / "full.webp").unlink(missing_ok=True)
        (folder / "thumb.webp").unlink(missing_ok=True)
        folder.rmdir()
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning("Could not remove orphaned menu image files for asset %s", asset_id)


def convert_image(data: bytes, declared_type: str) -> tuple[bytes, bytes]:
    expected = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if expected.get(image.format) != declared_type:
                    raise ValueError("Image content does not match its type")
                image.load()
                oriented = ImageOps.exif_transpose(image)
                if oriented.mode in ("RGBA", "LA") or "transparency" in oriented.info:
                    rgba = oriented.convert("RGBA")
                    rgb = Image.new("RGB", rgba.size, "white")
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    rgb = oriented.convert("RGB")
                rgb.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
                preview = rgb.copy()
                preview.thumbnail((480, 480), Image.Resampling.LANCZOS)
                full_buffer, preview_buffer = io.BytesIO(), io.BytesIO()
                rgb.save(full_buffer, format="WEBP", quality=80, method=6)
                preview.save(preview_buffer, format="WEBP", quality=72, method=6)
                return full_buffer.getvalue(), preview_buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise HTTPException(422, detail={"code": "INVALID_IMAGE"}) from exc


def check_upload_access(account_id: UUID, store_id: UUID):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "stores.settings.manage")


def persist_image(account_id: UUID, store_id: UUID, original_name: str,
                  full: bytes, preview: bytes) -> UUID:
    asset_id = uuid4()
    folder = media_root() / "menu" / str(asset_id)
    folder.mkdir(parents=True, exist_ok=False)
    full_path, preview_path = folder / "full.webp", folder / "thumb.webp"
    try:
        full_path.write_bytes(full)
        preview_path.write_bytes(preview)
        with auth.connection() as conn, conn.transaction():
            authorize(conn, account_id, store_id, "stores.settings.manage")
            conn.execute(
                """INSERT INTO media_assets
                   (id,owner_account_id,store_id,storage_key,mime_type,byte_size,
                    original_name,status,expires_at)
                   VALUES (%s,%s,%s,%s,'image/webp',%s,%s,'ready',now()+interval '1 day')""",
                (asset_id, account_id, store_id, f"menu/{asset_id}",
                 len(full) + len(preview), original_name),
            )
        return asset_id
    except Exception:
        full_path.unlink(missing_ok=True)
        preview_path.unlink(missing_ok=True)
        folder.rmdir()
        raise


@router.post("/stores/{store_id}/settings/menu-images", status_code=201)
async def upload_menu_image(
    store_id: UUID, request: Request,
    account: Annotated[dict, Depends(auth.current_account)],
    x_file_name: Annotated[str | None, Header(alias="X-File-Name")] = None,
) -> dict:
    asset_id = await receive_image(store_id, request, account, x_file_name)
    return {
        "asset_id": asset_id,
        "preview_url": f"/stores/{store_id}/settings/menu-images/{asset_id}/thumb",
    }


async def receive_image(store_id: UUID, request: Request, account: dict,
                        x_file_name: str | None) -> UUID:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower().strip()
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(415, detail={"code": "UNSUPPORTED_IMAGE_TYPE"})
    length = request.headers.get("content-length")
    if length and length.isdecimal() and int(length) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, detail={"code": "IMAGE_TOO_LARGE"})
    await asyncio.to_thread(check_upload_access, account["id"], store_id)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, detail={"code": "IMAGE_TOO_LARGE"})
    if not data:
        raise HTTPException(422, detail={"code": "INVALID_IMAGE"})
    full, preview = await asyncio.to_thread(convert_image, bytes(data), content_type)
    original_name = Path(x_file_name or "menu-image").name[:120]
    asset_id = await asyncio.to_thread(persist_image, account["id"], store_id,
                                       original_name, full, preview)
    return asset_id


@router.post("/stores/{store_id}/settings/store-images", status_code=201)
async def upload_store_image(
    store_id: UUID, request: Request,
    account: Annotated[dict, Depends(auth.current_account)],
    x_file_name: Annotated[str | None, Header(alias="X-File-Name")] = None,
) -> dict:
    asset_id = await receive_image(store_id, request, account, x_file_name)
    return {"asset_id": asset_id,
            "preview_url": f"/stores/{store_id}/settings/store-images/{asset_id}/thumb"}


@router.put("/stores/{store_id}/settings/representative-image")
def set_representative_image(store_id: UUID, request: RepresentativeImageUpdate,
                             account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        asset = conn.execute(
            """SELECT 1 FROM media_assets WHERE id=%s AND store_id=%s
               AND status='ready' AND (expires_at IS NULL OR expires_at>now())""",
            (request.asset_id, store_id),
        ).fetchone()
        if not asset:
            raise HTTPException(422, detail={"code": "STORE_IMAGE_UNAVAILABLE"})
        conn.execute("DELETE FROM store_images WHERE store_id=%s AND display_order=0", (store_id,))
        conn.execute(
            "INSERT INTO store_images(id,store_id,asset_id,display_order) VALUES (%s,%s,%s,0)",
            (uuid4(), store_id, request.asset_id),
        )
        conn.execute("UPDATE media_assets SET expires_at=NULL WHERE id=%s", (request.asset_id,))
    return {"asset_id": request.asset_id,
            "image_url": f"/stores/{store_id}/settings/store-images/{request.asset_id}/thumb"}


@router.delete("/stores/{store_id}/settings/representative-image", status_code=204)
def delete_representative_image(store_id: UUID,
                                account: Annotated[dict, Depends(auth.current_account)]) -> None:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        conn.execute("DELETE FROM store_images WHERE store_id=%s AND display_order=0", (store_id,))


@router.get("/stores/{store_id}/settings/store-images/{asset_id}/{variant}")
def get_settings_store_image(store_id: UUID, asset_id: UUID, variant: Literal["thumb", "full"],
                             account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        exists = conn.execute(
            """SELECT 1 FROM store_images si JOIN media_assets a
                 ON (a.id,a.store_id)=(si.asset_id,si.store_id)
               WHERE si.store_id=%s AND si.asset_id=%s AND a.status='ready'""",
            (store_id, asset_id),
        ).fetchone()
    if not exists:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return send_image(asset_id, variant, public=False)


@router.get("/customer/store-images/{asset_id}/{variant}")
def get_public_store_image(asset_id: UUID, variant: Literal["thumb", "full"]):
    with auth.connection() as conn:
        exists = conn.execute(
            """SELECT 1 FROM store_images si JOIN media_assets a
                 ON (a.id,a.store_id)=(si.asset_id,si.store_id)
               JOIN stores s ON s.id=si.store_id
               WHERE si.asset_id=%s AND a.status='ready'
                 AND s.status='active' AND s.is_published LIMIT 1""",
            (asset_id,),
        ).fetchone()
    if not exists:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return send_image(asset_id, variant, public=True)


def send_image(asset_id: UUID, variant: Literal["thumb", "full"], *, public: bool) -> FileResponse:
    path = media_root() / "menu" / str(asset_id) / f"{variant}.webp"
    if not path.is_file():
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return FileResponse(path, media_type="image/webp", headers={
        "Cache-Control": "public, max-age=300" if public else "private, max-age=60",
    })


@router.get("/stores/{store_id}/settings/menu-images/{asset_id}/{variant}")
def get_settings_image(store_id: UUID, asset_id: UUID, variant: Literal["thumb", "full"],
                       account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        exists = conn.execute(
            "SELECT 1 FROM media_assets WHERE id=%s AND store_id=%s AND status='ready'",
            (asset_id, store_id),
        ).fetchone()
    if not exists:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return send_image(asset_id, variant, public=False)


@router.get("/stores/{store_id}/pos/menu-images/{asset_id}/{variant}")
def get_pos_image(store_id: UUID, asset_id: UUID, variant: Literal["thumb", "full"],
                  account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "pos.manage")
        exists = conn.execute(
            """SELECT 1 FROM menu_items m JOIN media_assets a
                 ON (a.id,a.store_id)=(m.image_asset_id,m.store_id)
               WHERE m.store_id=%s AND a.id=%s AND m.is_active AND a.status='ready'""",
            (store_id, asset_id),
        ).fetchone()
    if not exists:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return send_image(asset_id, variant, public=False)


@router.get("/customer/menu-images/{asset_id}/{variant}")
def get_public_image(asset_id: UUID, variant: Literal["thumb", "full"]):
    with auth.connection() as conn:
        exists = conn.execute(
            """SELECT 1 FROM media_assets a JOIN menu_items m
                 ON (m.image_asset_id,m.store_id)=(a.id,a.store_id)
               JOIN stores s ON s.id=m.store_id
               WHERE a.id=%s AND a.status='ready' AND m.is_active
                 AND s.status='active' AND s.is_published LIMIT 1""",
            (asset_id,),
        ).fetchone()
    if not exists:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return send_image(asset_id, variant, public=True)
