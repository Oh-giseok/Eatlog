"""Offline checks for the catalog-only R2 copy operation."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from botocore.exceptions import ClientError
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))
from eatlog_api.storage.local import LocalMediaStorage
from scripts.copy_catalog_media import sync_catalog


class CatalogCopyTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.key = f"menu/{uuid4()}"
        self.local = LocalMediaStorage(Path(self.enterContext(tempfile.TemporaryDirectory())))
        buf = io.BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "WEBP")
        self.data = buf.getvalue()
        self.local.save(self.key, self.data, self.data)
        self.remote = Mock(bucket="test-bucket")
        self.objects = []
        self.remote.client.get_paginator.return_value.paginate.return_value = [{"Contents": self.objects}]
        self.remote.response.return_value.body = self.data

    def test_review_is_excluded_before_network_access(self):
        with self.assertRaises(ValueError):
            sync_catalog([self.key, f"review/{uuid4()}"], self.local, self.remote, True)
        self.remote.client.get_paginator.assert_not_called()
        self.remote.client.put_object.assert_not_called()

    def test_dry_run_then_resume(self):
        keys = [self.key]
        self.assertEqual(sync_catalog(keys, self.local, self.remote, False), {"pending": 2})
        self.remote.client.put_object.assert_not_called()
        self.objects.append({"Key": f"{self.key}/full.webp"})
        self.assertEqual(sync_catalog(keys, self.local, self.remote, True), {"matched": 1, "copied": 1})
        self.remote.client.put_object.assert_called_once_with(
            Bucket="test-bucket", Key=f"{self.key}/thumb.webp", Body=self.data,
            ContentType="image/webp", IfNoneMatch="*",
        )

    def test_concurrent_conflict_never_overwrites_or_deletes(self):
        self.remote.client.put_object.side_effect = ClientError(
            {"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.remote.response.return_value.body = b"x" * len(self.data)
        self.assertEqual(sync_catalog([self.key], self.local, self.remote, True), {"conflict": 2})
        self.remote.client.delete_object.assert_not_called()
