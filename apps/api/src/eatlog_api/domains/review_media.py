"""Private review evidence upload and scoped image reads."""

import asyncio
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse

from eatlog_api import auth
from eatlog_api.domains.store_media import ALLOWED_TYPES, MAX_UPLOAD_BYTES, convert_image, media_root
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(tags=["review-images"])


def optional_account(session: Annotated[str | None, Cookie(alias=auth.COOKIE)] = None):
    return auth.current_account(session) if session else None


def owns_visit(conn, account_id: UUID, store_id: UUID, visit_id: UUID) -> bool:
    return conn.execute(
        """SELECT 1 FROM visit_customers vc JOIN visits v
             ON (v.id,v.store_id)=(vc.visit_id,vc.store_id)
           WHERE vc.account_id_at_confirmation=%s AND vc.store_id=%s
             AND vc.visit_id=%s AND v.status IN ('arrived','completed') LIMIT 1""",
        (account_id, store_id, visit_id),
    ).fetchone() is not None


def save_image(account_id: UUID, store_id: UUID, visit_id: UUID, name: str,
               full: bytes, thumb: bytes) -> UUID:
    asset_id = uuid4()
    folder = media_root() / "review" / str(asset_id)
    folder.mkdir(parents=True, exist_ok=False)
    try:
        (folder / "full.webp").write_bytes(full)
        (folder / "thumb.webp").write_bytes(thumb)
        with auth.connection() as conn, conn.transaction():
            if not owns_visit(conn, account_id, store_id, visit_id):
                raise HTTPException(404, detail={"code": "VISIT_NOT_FOUND"})
            conn.execute(
                """INSERT INTO media_assets
                   (id,owner_account_id,store_id,storage_key,mime_type,byte_size,
                    original_name,status,expires_at)
                   VALUES (%s,%s,%s,%s,'image/webp',%s,%s,'ready',now()+interval '1 day')""",
                (asset_id, account_id, store_id, f"review/{asset_id}",
                 len(full) + len(thumb), name),
            )
            conn.execute(
                "INSERT INTO review_uploads(asset_id,store_id,visit_id,account_id) VALUES (%s,%s,%s,%s)",
                (asset_id, store_id, visit_id, account_id),
            )
        return asset_id
    except Exception:
        (folder / "full.webp").unlink(missing_ok=True)
        (folder / "thumb.webp").unlink(missing_ok=True)
        folder.rmdir()
        raise


@router.post("/customer/me/visits/{visit_id}/review-images", status_code=201)
async def upload_review_image(
    visit_id: UUID, request: Request,
    account: Annotated[dict, Depends(auth.current_account)],
    x_file_name: Annotated[str | None, Header(alias="X-File-Name")] = None,
) -> dict:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower().strip()
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(415, detail={"code": "UNSUPPORTED_IMAGE_TYPE"})
    length = request.headers.get("content-length")
    if length and length.isdecimal() and int(length) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, detail={"code": "IMAGE_TOO_LARGE"})
    with auth.connection() as conn:
        visit = conn.execute("SELECT store_id FROM visits WHERE id=%s", (visit_id,)).fetchone()
        if not visit or not owns_visit(conn, account["id"], visit["store_id"], visit_id):
            raise HTTPException(404, detail={"code": "VISIT_NOT_FOUND"})
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, detail={"code": "IMAGE_TOO_LARGE"})
    if not data:
        raise HTTPException(422, detail={"code": "INVALID_IMAGE"})
    full, thumb = await asyncio.to_thread(convert_image, bytes(data), content_type)
    asset_id = await asyncio.to_thread(save_image, account["id"], visit["store_id"], visit_id,
                                       Path(x_file_name or "review-image").name[:120], full, thumb)
    return {"asset_id": asset_id}


@router.get("/review-images/{asset_id}/{variant}")
def read_review_image(asset_id: UUID, variant: Literal["thumb", "full"],
                      account: Annotated[dict | None, Depends(optional_account)] = None):
    with auth.connection() as conn:
        row = conn.execute(
            """SELECT a.owner_account_id,a.store_id,rm.kind,r.status,r.id AS review_id,
                      s.status AS store_status,s.is_published
               FROM media_assets a LEFT JOIN review_media rm ON rm.asset_id=a.id
               LEFT JOIN reviews r ON r.id=rm.review_id
               LEFT JOIN stores s ON s.id=a.store_id
               WHERE a.id=%s AND a.status='ready' AND a.storage_key=%s""",
            (asset_id, f"review/{asset_id}"),
        ).fetchone()
        if not row:
            raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
        public = (row["kind"] == "visit_photo" and row["status"] == "published"
                  and row["store_status"] == "active" and row["is_published"])
        owner = account is not None and account["id"] == row["owner_account_id"]
        staff = False
        if not public and not owner and account is not None and row["review_id"]:
            try:
                authorize(conn, account["id"], row["store_id"], "reviews.read")
                staff = True
            except HTTPException:
                pass
        if not (public or owner or staff):
            raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    path = media_root() / "review" / str(asset_id) / f"{variant}.webp"
    if not path.is_file():
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"})
    return FileResponse(path, media_type="image/webp", headers={
        "Cache-Control": "public, max-age=300" if public else "private, max-age=60",
    })
