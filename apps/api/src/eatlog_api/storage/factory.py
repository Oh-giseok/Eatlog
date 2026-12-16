import os
from pathlib import Path

from .base import MediaStorage, validate_key
from .local import LocalMediaStorage


def _local_root() -> Path:
    configured = os.getenv("EATLOG_MEDIA_ROOT")
    return Path(configured).resolve() if configured else Path(__file__).resolve().parents[5] / "var" / "media"


def media_root() -> Path:
    """Seed scripts write catalog files directly and must run in local mode."""
    if os.getenv("EATLOG_MEDIA_STORAGE", "local").strip().lower() != "local":
        raise ValueError("Local media paths require EATLOG_MEDIA_STORAGE=local")
    return _local_root()


def get_storage(key: str) -> MediaStorage:
    validate_key(key)
    mode = os.getenv("EATLOG_MEDIA_STORAGE", "local").strip().lower()
    if mode == "hybrid":
        mode = "r2" if key.startswith("menu/") else "local"
    if mode == "r2":
        from .r2 import configured_storage

        return configured_storage()
    if mode != "local":
        raise ValueError("Invalid EATLOG_MEDIA_STORAGE")
    return LocalMediaStorage(_local_root())
