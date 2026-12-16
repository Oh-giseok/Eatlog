"""Private R2 objects. Only the domain endpoints decide who can read a file."""

import logging
import os
import re
from collections import OrderedDict
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from threading import Lock
from time import monotonic

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from starlette.responses import Response

from .base import Variant, validate_key

logger = logging.getLogger(__name__)
MAX_CACHE_BYTES = 16 * 1024 * 1024
CACHE_SECONDS = 300


class R2MediaStorage:
    def __init__(self, client, bucket: str):
        self.client = client
        self.bucket = bucket
        self._cache: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()
        self._size = 0
        self._lock = Lock()
        self._loads = [Lock() for _ in range(64)]

    def _put(self, name: str, data: bytes) -> None:
        try:
            self.client.put_object(Bucket=self.bucket, Key=name, Body=data,
                                   ContentType="image/webp", IfNoneMatch="*")
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("PreconditionFailed", "412"):
                raise FileExistsError(name) from exc
            raise OSError("R2 upload failed") from exc
        except BotoCoreError as exc:
            raise OSError("R2 upload failed") from exc

    def save(self, key: str, full: bytes, thumb: bytes) -> None:
        validate_key(key)
        self._put(f"{key}/full.webp", full)
        try:
            self._put(f"{key}/thumb.webp", thumb)
        except Exception:
            # The thumbnail may already belong to another upload.
            try:
                self._delete(f"{key}/full.webp")
            except OSError:
                logger.warning("Could not roll back R2 full image for %s", key)
            raise

    def response(self, key: str, variant: Variant, *, cache: bool = False) -> Response:
        validate_key(key)
        if variant not in ("full", "thumb"):
            raise ValueError("Invalid image variant")
        name = f"{key}/{variant}.webp"
        if not cache or not key.startswith("menu/"):
            return Response(self._read(name), media_type="image/webp")
        # The route has already verified publication. Cache immutable bytes only.
        with self._loads[hash(name) % len(self._loads)]:
            data, etag = self._cached_read(name)
        return Response(data, media_type="image/webp", headers={"ETag": etag})

    def _read(self, name: str) -> bytes:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=name)
            with closing(obj["Body"]) as body:
                return body.read()
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "NoSuchKey":
                raise FileNotFoundError(name) from exc
            raise OSError("R2 read failed") from exc
        except BotoCoreError as exc:
            raise OSError("R2 read failed") from exc

    def _evict(self, name: str) -> None:
        entry = self._cache.pop(name, None)
        if entry:
            self._size -= len(entry[1])

    def _cached_read(self, name: str) -> tuple[bytes, str]:
        with self._lock:
            entry = self._cache.get(name)
            if entry and entry[0] > monotonic():
                self._cache.move_to_end(name)
                return entry[1], entry[2]
            self._evict(name)
        data = self._read(name)
        etag = '"' + sha256(data).hexdigest() + '"'
        if len(data) <= MAX_CACHE_BYTES:
            with self._lock:
                while self._size + len(data) > MAX_CACHE_BYTES:
                    self._evict(next(iter(self._cache)))
                self._cache[name] = (monotonic() + CACHE_SECONDS, data, etag)
                self._size += len(data)
        return data, etag

    def _delete(self, name: str) -> None:
        try:
            with self._loads[hash(name) % len(self._loads)]:
                self.client.delete_object(Bucket=self.bucket, Key=name)
                with self._lock:
                    self._evict(name)
        except (BotoCoreError, ClientError) as exc:
            raise OSError("R2 delete failed") from exc

    def delete(self, key: str) -> None:
        validate_key(key)
        try:
            self._delete(f"{key}/full.webp")
        finally:
            self._delete(f"{key}/thumb.webp")


def configured_storage() -> R2MediaStorage:
    def required(name: str) -> str:
        value = os.getenv(name, "").strip()
        if not value or "<" in value:
            raise ValueError(f"{name} is required for R2")
        return value

    account = required("R2_ACCOUNT_ID")
    endpoint = required("R2_ENDPOINT_URL").rstrip("/")
    if not re.fullmatch("[0-9a-f]{32}", account) or endpoint != f"https://{account}.r2.cloudflarestorage.com":
        raise ValueError("R2_ENDPOINT_URL must match the R2 account endpoint")
    bucket = required("R2_BUCKET_NAME")
    if not re.fullmatch("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
        raise ValueError("Invalid R2_BUCKET_NAME")
    return _storage(endpoint, bucket, required("R2_ACCESS_KEY_ID"), required("R2_SECRET_ACCESS_KEY"))


@lru_cache(maxsize=1)
def _storage(endpoint: str, bucket: str, access: str, secret: str) -> R2MediaStorage:
    client = boto3.session.Session().client(
        "s3", endpoint_url=endpoint, region_name="auto",
        aws_access_key_id=access, aws_secret_access_key=secret,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 3},
                      request_checksum_calculation="when_required",
                      response_checksum_validation="when_required"),
    )
    return R2MediaStorage(client, bucket)
