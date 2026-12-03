import unittest
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from eatlog_api.domains.discovery.store_discovery import (
    StoreDiscoveryQuery,
    create_store_discovery_router,
)
from eatlog_api.domains.discovery.store_search import StoreSearchResult


class StoreDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.store = StoreSearchResult(id=uuid4(), name="EatLog Kitchen", address="Seoul")
        self.lookup = Mock(return_value=[self.store])
        app = FastAPI()
        app.include_router(create_store_discovery_router(lambda: self.lookup))
        self.client = self.enterContext(TestClient(app))

    def test_coordinates_are_forwarded_as_a_pair(self):
        response = self.client.get(
            "/customer/discovery/stores", params={"latitude": 0, "longitude": 127.01}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [self.store.model_dump(mode="json")])
        self.lookup.assert_called_once_with(StoreDiscoveryQuery(latitude=0, longitude=127.01))

    def test_selected_region_works_without_coordinates_and_allows_empty_results(self):
        self.lookup.return_value = []
        response = self.client.get("/customer/discovery/stores", params={"region": "  서울  "})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
        self.lookup.assert_called_once_with(StoreDiscoveryQuery(region="서울"))

    def test_invalid_locations_never_run_store_lookup(self):
        invalid_locations = (
            {},
            {"region": "  "},
            {"latitude": 37.5},
            {"longitude": 127.01},
            {"latitude": 91, "longitude": 127.01},
            {"latitude": 37.5, "longitude": 181},
            {"region": "서울", "latitude": 37.5, "longitude": 127.01},
        )
        for params in invalid_locations:
            with self.subTest(params=params):
                response = self.client.get("/customer/discovery/stores", params=params)
                self.assertEqual(response.status_code, 422)
        self.lookup.assert_not_called()
