"""Use the real S3 request model with no network or Cloudflare credentials."""

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from botocore.stub import Stubber
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))

from eatlog_api.storage import get_storage, image_response, staged_image


class R2StorageTests(unittest.TestCase):
    def setUp(self):
        account = "a" * 32
        self.enterContext(patch.dict(os.environ, {
            "EATLOG_MEDIA_STORAGE": "r2",
            "R2_ACCOUNT_ID": account,
            "R2_ENDPOINT_URL": f"https://{account}.r2.cloudflarestorage.com",
            "R2_BUCKET_NAME": "test-bucket",
            "R2_ACCESS_KEY_ID": "test-only",
            "R2_SECRET_ACCESS_KEY": "test-only-secret",
        }))
        self.key = f"review/{uuid4()}"
        self.storage = get_storage(self.key)
        self.stub = self.enterContext(Stubber(self.storage.client))
        self.addCleanup(self.stub.assert_no_pending_responses)

    def params(self, variant):
        return {"Bucket": "test-bucket", "Key": f"{self.key}/{variant}.webp"}

    def put(self, variant):
        return dict(self.params(variant), Body=variant.encode(), ContentType="image/webp", IfNoneMatch="*")

    def test_pair_and_private_response(self):
        for variant in ("full", "thumb"):
            self.stub.add_response("put_object", {}, self.put(variant))
        with staged_image(self.key, b"full", b"thumb"):
            pass
        for variant, public in (("full", False), ("thumb", True)):
            body = io.BytesIO(variant.encode())
            self.stub.add_response("get_object", {"Body": body}, self.params(variant))
            result = image_response(self.key, variant, public=public)
            self.assertEqual(result.body, variant.encode())
            self.assertEqual(result.headers["cache-control"],
                             "private, no-store")
            self.assertTrue(body.closed)

    def test_missing_vs_denied(self):
        for code, status, expected in (("NoSuchKey", 404, 404), ("AccessDenied", 403, 503)):
            self.stub.add_client_error("get_object", code, http_status_code=status,
                                       expected_params=self.params("full"))
            with self.assertRaises(HTTPException) as failure:
                image_response(self.key, "full", public=False)
            self.assertEqual(failure.exception.status_code, expected)

    def test_write_denied_no_cleanup(self):
        self.stub.add_client_error("put_object", "AccessDenied", http_status_code=403,
                                   expected_params=self.put("full"))
        with self.assertRaises(HTTPException) as error:
            with staged_image(self.key, b"full", b"thumb"):
                self.fail("No metadata writes on a failed upload")
        self.assertEqual(error.exception.status_code, 503)

    def test_duplicate_thumbnail_preserved(self):
        self.stub.add_response("put_object", {}, self.put("full"))
        self.stub.add_client_error("put_object", "PreconditionFailed", http_status_code=412,
                                   expected_params=self.put("thumb"))
        self.stub.add_response("delete_object", {}, self.params("full"))
        with self.assertRaises(FileExistsError):
            self.storage.save(self.key, b"full", b"thumb")

    def test_database_failure_deletes_both_variants(self):
        for variant in ("full", "thumb"):
            self.stub.add_response("put_object", {}, self.put(variant))
        for variant in ("full", "thumb"):
            self.stub.add_response("delete_object", {}, self.params(variant))
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with staged_image(self.key, b"full", b"thumb"):
                raise RuntimeError("rollback")

    def test_reject_unsafe_configuration_and_paths(self):
        for field, value in (("R2_ENDPOINT_URL", "https://example.com"), ("R2_BUCKET_NAME", "../tmp"),
                             ("R2_SECRET_ACCESS_KEY", "")):
            with patch.dict(os.environ, {field: value}), self.assertRaises(ValueError):
                get_storage(self.key)
        with self.assertRaises(ValueError):
            self.storage.delete("../" + self.key)
        with self.assertRaises(ValueError):
            self.storage.response(self.key, "../other")

    def test_hybrid_keeps_reviews_local_and_catalog_in_r2(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "EATLOG_MEDIA_STORAGE": "hybrid", "EATLOG_MEDIA_ROOT": folder,
        }):
            with staged_image(self.key, b"receipt", b"thumb"):
                pass
            result = image_response(self.key, "full", public=False)
            self.assertEqual(Path(result.path).read_bytes(), b"receipt")
            self.assertEqual(result.headers["cdn-cache-control"], "no-store")
            self.key = f"menu/{uuid4()}"
            for variant in ("full", "thumb"):
                self.stub.add_response("put_object", {}, self.put(variant))
            with staged_image(self.key, b"full", b"thumb"):
                pass
            self.assertFalse((Path(folder) / self.key).exists())
            self.stub.add_client_error("get_object", "NoSuchKey", http_status_code=404)
            with self.assertRaises(HTTPException) as error:
                image_response(self.key, "thumb", public=True)
            self.assertEqual(error.exception.status_code, 404)

    def test_public_cache_etag_private_bypass_and_delete(self):
        self.key = f"menu/{uuid4()}"
        self.stub.add_response("get_object", {"Body": io.BytesIO(b"image")}, self.params("thumb"))
        result = image_response(self.key, "thumb", public=True)
        self.assertEqual(result.headers["cache-control"], "public, max-age=86400, s-maxage=300")
        self.assertEqual(result.headers["cdn-cache-control"], "public, max-age=300")
        cached = image_response(self.key, "thumb", public=True, if_none_match=result.headers["etag"])
        self.assertEqual((cached.status_code, cached.body), (304, b""))
        self.assertEqual(cached.headers["cache-control"], result.headers["cache-control"])
        self.assertEqual(cached.headers["cdn-cache-control"], result.headers["cdn-cache-control"])
        self.stub.add_response("get_object", {"Body": io.BytesIO(b"image")}, self.params("thumb"))
        private = image_response(self.key, "thumb", public=False)
        self.assertEqual(private.headers["cache-control"], "private, no-store")
        for variant in ("full", "thumb"):
            self.stub.add_response("delete_object", {}, self.params(variant))
        self.storage.delete(self.key)
        self.stub.add_client_error("get_object", "NoSuchKey", http_status_code=404)
        with self.assertRaises(HTTPException) as error:
            image_response(self.key, "thumb", public=True)
        self.assertEqual(error.exception.status_code, 404)

    def test_public_cache_ttl_and_budget(self):
        self.key = f"menu/{uuid4()}"
        with patch("eatlog_api.storage.r2.monotonic") as clock, patch(
            "eatlog_api.storage.r2.MAX_CACHE_BYTES", 5
        ):
            for instant, variant in [(0, "full"), (301, "full"), (302, "thumb"), (303, "full")]:
                clock.return_value = instant
                self.stub.add_response("get_object", {"Body": io.BytesIO(b"image")}, self.params(variant))
                self.assertEqual(image_response(self.key, variant, public=True).body, b"image")
                self.assertEqual(image_response(self.key, variant, public=True).body, b"image")
