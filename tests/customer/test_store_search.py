import unittest
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from eatlog_api.domains.discovery.store_search import (
    StoreSearchResult,
    create_store_search_router,
)


class StoreSearchTests(unittest.TestCase):
    def setUp(self):
        self.search = Mock(return_value=[])
        app = FastAPI()
        app.include_router(create_store_search_router(lambda: self.search))
        self.client = self.enterContext(TestClient(app))

    def test_search_passes_trimmed_keyword_and_returns_store_summary(self):
        store = StoreSearchResult(id=uuid4(), name="EatLog Kitchen", address="Seoul")
        self.search.return_value = [store]

        response = self.client.get("/customer/stores", params={"q": "  비빔밥  "})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [store.model_dump(mode="json")])
        self.search.assert_called_once_with("비빔밥")

    def test_search_returns_empty_list_when_no_stores_match(self):
        response = self.client.get("/customer/stores", params={"q": "EatLog"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
        self.search.assert_called_once_with("EatLog")

    def test_missing_or_blank_keyword_does_not_run_search(self):
        for params in ({}, {"q": ""}, {"q": " \t\u3000"}):
            with self.subTest(params=params):
                response = self.client.get("/customer/stores", params=params)
                self.assertEqual(response.status_code, 422)

        self.search.assert_not_called()
