"""Filesystem tests isolated from the repository's media and database."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from eatlog_api.storage import get_storage, image_response, staged_image
from eatlog_api.storage.factory import media_root


class MediaStorageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "EATLOG_MEDIA_ROOT": str(self.root), "EATLOG_MEDIA_STORAGE": "local",
        }))
        self.key = f"menu/{uuid4()}"

    def test_defaults_and_unavailable_backend(self):
        del os.environ["EATLOG_MEDIA_STORAGE"]
        del os.environ["EATLOG_MEDIA_ROOT"]
        self.assertEqual(media_root(), ROOT / "var" / "media")
        os.environ["EATLOG_MEDIA_STORAGE"] = "unknown"
        with self.assertRaisesRegex(ValueError, "EATLOG_MEDIA_STORAGE"):
            get_storage(self.key)
        os.environ["EATLOG_MEDIA_STORAGE"] = "r2"
        with self.assertRaisesRegex(ValueError, "EATLOG_MEDIA_STORAGE"):
            media_root()

    def test_variants_visibility_and_cleanup(self):
        storage = get_storage(self.key)
        storage.save(self.key, b"full", b"thumb")
        for variant, public, cache in (("full", False, "private, no-store"),
                                      ("thumb", True, "public, max-age=86400, s-maxage=300")):
            response = image_response(self.key, variant, public=public)
            self.assertEqual(Path(response.path).read_bytes(), variant.encode())
            self.assertEqual(response.headers["cache-control"], cache)
            self.assertEqual(response.media_type, "image/webp")
        storage.delete(self.key)
        storage.delete(self.key)
        with self.assertRaises(HTTPException) as error:
            image_response(self.key, "thumb", public=True)
        self.assertEqual(error.exception.status_code, 404)

    def test_metadata_failure_cleans_up_only_new_files(self):
        key = f"review/{uuid4()}"
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with staged_image(key, b"full", b"thumb"):
                raise RuntimeError("rollback")
        self.assertFalse((self.root / key).exists())
        with staged_image(key, b"original", b"thumb"):
            pass
        with self.assertRaises(HTTPException) as conflict:
            with staged_image(key, b"replacement", b"other"):
                self.fail("Duplicate upload must not open a transaction")
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual((self.root / key / "full.webp").read_bytes(), b"original")

    def test_reject_invalid_paths(self):
        storage = get_storage(self.key)
        for key in ("../" + self.key, "menu/../review", "review/invalid", "other/" + str(uuid4())):
            with self.assertRaises(ValueError):
                storage.delete(key)
        with self.assertRaises(ValueError):
            storage.response(self.key, "../thumb")
