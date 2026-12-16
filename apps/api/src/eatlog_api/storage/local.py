from pathlib import Path

from starlette.responses import FileResponse

from .base import Variant, validate_key


class LocalMediaStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _folder(self, key: str) -> Path:
        validate_key(key)
        folder = self.root / key
        if folder.resolve() != folder:
            raise ValueError("Unexpected media directory link")
        return folder

    def save(self, key: str, full: bytes, thumb: bytes) -> None:
        folder = self._folder(key)
        folder.mkdir(parents=True, exist_ok=False)
        try:
            (folder / "full.webp").write_bytes(full)
            (folder / "thumb.webp").write_bytes(thumb)
        except Exception:
            self.delete(key)
            raise

    def response(self, key: str, variant: Variant, *, cache: bool = False) -> FileResponse:
        if variant not in ("full", "thumb"):
            raise ValueError("Invalid image variant")
        path = self._folder(key) / f"{variant}.webp"
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(key)
        return FileResponse(path, media_type="image/webp", stat_result=path.stat())

    def delete(self, key: str) -> None:
        folder = self._folder(key)
        for name in ("full.webp", "thumb.webp"):
            (folder / name).unlink(missing_ok=True)
        try:
            folder.rmdir()
        except FileNotFoundError:
            pass
