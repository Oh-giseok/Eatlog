import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from eatlog_api.domains.discovery.store_detail import (
    StoreDetail,
    create_store_detail_router,
)


class StoreDetailTests(unittest.TestCase):
    def setUp(self):
        self.store_id = uuid4()
        self.store = StoreDetail(
            id=self.store_id,
            name="Test store",
            introduction=None,
            address="Test address",
            latitude=None,
            longitude=None,
            timezone="Asia/Seoul",
            image_urls=[],
            menu=[],
            weekly_hours=[],
            hours_exceptions=[],
        )

    def test_detail_uses_the_requested_store_and_exposes_customer_fields(self):
        def load_store(store_id: UUID) -> StoreDetail:
            self.assertEqual(store_id, self.store_id)
            return self.store

        app = FastAPI()
        app.include_router(create_store_detail_router(load_store))
        with TestClient(app) as client:
            response = client.get(f"/customer/stores/{self.store_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.store.model_dump(mode="json"))

    def test_missing_or_mismatched_store_returns_404(self):
        for result in (None, self.store):
            with self.subTest(result=result):
                app = FastAPI()
                app.include_router(create_store_detail_router(lambda: result))
                with TestClient(app) as client:
                    response = client.get(f"/customer/stores/{uuid4()}")
                self.assertEqual(response.status_code, 404)

    def test_lookup_access_failure_is_preserved(self):
        def load_store():
            raise HTTPException(status_code=401, detail="Authentication required")

        app = FastAPI()
        app.include_router(create_store_detail_router(load_store))
        with TestClient(app) as client:
            response = client.get(f"/customer/stores/{self.store_id}")
        self.assertEqual(response.status_code, 401)
