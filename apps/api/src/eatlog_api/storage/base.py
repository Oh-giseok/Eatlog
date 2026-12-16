from typing import Literal, Protocol
from uuid import UUID

from starlette.responses import Response

Variant = Literal["thumb", "full"]


def validate_key(key: str) -> None:
    group, _, identifier = key.partition("/")
    if group not in ("menu", "review") or str(UUID(identifier)) != identifier:
        raise ValueError("Invalid media key")


class MediaStorage(Protocol):
    """Each storage_key identifies one immutable pair of WebP images."""

    def save(self, key: str, full: bytes, thumb: bytes) -> None: ...

    def response(self, key: str, variant: Variant, *, cache: bool = False) -> Response:
        """Raise FileNotFoundError for a missing variant."""
        ...

    def delete(self, key: str) -> None: ...
