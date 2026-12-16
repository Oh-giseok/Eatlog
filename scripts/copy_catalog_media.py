"""Copy only permanent catalog images from local storage to a named R2 bucket."""

import argparse
import hashlib
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import psycopg
from botocore.exceptions import BotoCoreError, ClientError

from eatlog_api.storage.factory import media_root
from eatlog_api.storage.local import LocalMediaStorage
from eatlog_api.storage.r2 import configured_storage


def catalog_keys(dsn):
    if urlsplit(dsn).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Local database required")
    with psycopg.connect(dsn) as conn:
        conn.read_only = True
        return [row[0] for row in conn.execute(
            """SELECT storage_key FROM media_assets
               WHERE storage_key = 'menu/' || id::text AND status='ready'
                 AND expires_at IS NULL AND mime_type='image/webp'
               ORDER BY storage_key"""
        )]


def sync_catalog(keys, local, remote, apply):
    def inspect(key):
        if not key.startswith("menu/"):
            raise ValueError("Catalog images only")
        for variant in ("full", "thumb"):
            path = local.response(key, variant).path
            data = path.read_bytes()
            if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
                raise ValueError("Invalid local WebP")
            yield (key, variant, path, len(data), hashlib.sha256(data).digest())

    files = [item for key in keys for item in inspect(key)]
    if not files:
        raise ValueError("No catalog images")
    pages = remote.client.get_paginator("list_objects_v2").paginate(Bucket=remote.bucket, Prefix="menu/")
    existing = {obj["Key"] for page in pages for obj in page.get("Contents", [])}
    print(f"catalog={len(keys)} files={len(files)} bytes={sum(f[3] for f in files)}", flush=True)

    def transfer(item):
        key, variant, path, size, digest = item
        name = f"{key}/{variant}.webp"
        status = "matched"
        try:
            if name not in existing:
                if not apply:
                    return "pending"
                data = path.read_bytes()
                if hashlib.sha256(data).digest() != digest:
                    return "changed"
                try:
                    remote.client.put_object(Bucket=remote.bucket, Key=name, Body=data,
                                             ContentType="image/webp", IfNoneMatch="*")
                    status = "copied"
                except ClientError as exc:
                    if exc.response["Error"]["Code"] not in ("PreconditionFailed", "412"):
                        raise
            result = remote.response(key, variant).body
            if len(result) != size or hashlib.sha256(result).digest() != digest:
                return "conflict"
            return status
        except (OSError, ClientError, BotoCoreError):
            return "failed"

    counts = Counter()
    with ThreadPoolExecutor(max_workers=10) as pool:
        for index, status in enumerate(pool.map(transfer, files), 1):
            counts[status] += 1
            if index % 500 == 0 or index == len(files):
                print(index, dict(counts), flush=True)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--apply", action="store_true", help="Copy missing objects and verify by SHA-256")
    args = parser.parse_args()
    remote = configured_storage()
    if remote.bucket != args.bucket:
        parser.error("Requested bucket differs from R2_BUCKET_NAME")
    local = LocalMediaStorage(media_root())
    counts = sync_catalog(catalog_keys(os.environ["DATABASE_URL"]), local, remote, args.apply)
    if counts["conflict"] or counts["changed"] or counts["failed"]:
        raise SystemExit("Verification incomplete. No existing objects were overwritten.")


if __name__ == "__main__":
    main()
