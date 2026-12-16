"""Shared media operations. Callers check ownership and visibility before serving."""

import logging
from contextlib import contextmanager

from fastapi import HTTPException
from starlette.responses import Response

from .base import MediaStorage, Variant
from .factory import get_storage

logger = logging.getLogger(__name__)


def remove_files(storage: MediaStorage, key: str) -> None:
    try:
        storage.delete(key)
    except OSError:
        logger.warning("Could not remove orphaned image files for %s", key)


@contextmanager
def staged_image(key: str, full: bytes, thumb: bytes):
    """Keep the files only if the caller's metadata transaction succeeds."""
    storage = get_storage(key)
    try:
        storage.save(key, full, thumb)
    except FileExistsError as exc:
        raise HTTPException(409, detail={"code": "MEDIA_ALREADY_EXISTS"}) from exc
    except OSError as exc:
        raise HTTPException(503, detail={"code": "MEDIA_STORAGE_UNAVAILABLE"}) from exc
    try:
        yield
    except Exception:
        remove_files(storage, key)
        raise


def image_response(key: str, variant: Variant, *, public: bool,
                   if_none_match: str | None = None) -> Response:
    catalog = public and key.startswith("menu/")
    try:
        response = get_storage(key).response(key, variant, cache=catalog)
    except FileNotFoundError as exc:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"}) from exc
    except OSError as exc:
        raise HTTPException(503, detail={"code": "MEDIA_STORAGE_UNAVAILABLE"}) from exc
    if not catalog:
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["CDN-Cache-Control"] = "no-store"
        return response
    # Asset UUIDs change on replacement. Shared caches keep their shorter lifetime.
    response.headers["Cache-Control"] = "public, max-age=86400, s-maxage=300"
    response.headers["CDN-Cache-Control"] = "public, max-age=300"
    etag = response.headers.get("etag")
    if etag and if_none_match and any(
        tag.strip().removeprefix("W/") in ("*", etag) for tag in if_none_match.split(",")
    ):
        return Response(status_code=304, headers={
            name: response.headers[name] for name in ("etag", "cache-control", "cdn-cache-control")
        })
    return response
