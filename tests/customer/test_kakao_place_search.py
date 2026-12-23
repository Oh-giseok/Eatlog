import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from eatlog_api.domains.discovery.kakao_places import (
    PlaceSearchItem,
    create_place_search_router,
    search_kakao_places,
)
from eatlog_api.domains.discovery.store_search import StoreSearchResult


class KakaoPlaceSearchTests(unittest.TestCase):
    def test_region_limits_both_sources_and_next_page(self):
        addresses = ["경기도 수원시 팔달구 1", "부산광역시 수영구 수원로 2", "경기 수원시 영통구 3"]
        own = [StoreSearchResult(id=uuid4(), name="냉삼", address=a) for a in addresses]
        other = [PlaceSearchItem(source="kakao", id=str(i), name="냉삼집", address=a)
                 for i, a in enumerate(addresses)]
        remote = Mock(return_value=(other, True))
        app = FastAPI()
        app.include_router(create_place_search_router(lambda _: own, remote))
        with TestClient(app) as client:
            def results(region, page=1):
                response = client.get("/customer/places/search", params={"q": "냉삼", "region": region, "page": page})
                self.assertEqual(response.status_code, 200)
                return [item["address"] for item in response.json()["items"]]
            self.assertEqual(results("수원"), [addresses[0], addresses[2]] * 2)
            remote.assert_called_with("수원 냉삼", 1, 10)
            self.assertEqual(results("수원 팔달구", 2), [addresses[0]])
            remote.assert_called_with("수원 팔달구 냉삼", 2, 10)
            self.assertEqual(results("전국"), addresses * 2)
            remote.assert_called_with("냉삼", 1, 10)

    def test_kakao_request_filters_food_places_and_keeps_bars(self):
        payload = {
            "documents": [
                {"id": "12", "place_name": "동네 술집", "road_address_name": "서울 중구 1",
                 "address_name": "서울 중구 2", "category_group_code": "FD6",
                 "category_name": "음식점 > 술집 > 호프,요리주점",
                 "phone": "031-000-0000", "x": "127.1", "y": "37.2",
                 "place_url": "https://place.map.kakao.com/12"},
                {"id": "13", "place_name": "문구점", "address_name": "서울 중구 3",
                 "category_group_code": "", "category_name": "문구",
                 "place_url": "https://place.map.kakao.com/13"},
            ],
            "meta": {"is_end": False},
        }
        response = Mock()
        response.json.return_value = payload
        client = Mock()
        client.get.return_value = response
        with patch.dict(os.environ, {"EATLOG_KAKAO_LOCAL_REST_API_KEY": "test-key"}), \
             patch("eatlog_api.domains.discovery.kakao_places.httpx.Client") as client_type:
            client_type.return_value.__enter__.return_value = client
            places, more = search_kakao_places("성수 술집", 2, 10)
        self.assertEqual([(place.id, place.name) for place in places], [("12", "동네 술집")])
        self.assertTrue(more)
        self.assertEqual((places[0].phone, places[0].longitude, places[0].latitude),
                         ("031-000-0000", 127.1, 37.2))
        self.assertEqual(client.get.call_args.kwargs["params"], {
            "query": "성수 술집", "category_group_code": "FD6", "page": 2, "size": 10,
        })

    def test_provider_failure_does_not_expose_response_body(self):
        client = Mock()
        client.get.side_effect = httpx.ConnectError("provider failed")
        with patch.dict(os.environ, {"EATLOG_KAKAO_LOCAL_REST_API_KEY": "test-key"}), \
             patch("eatlog_api.domains.discovery.kakao_places.httpx.Client") as client_type:
            client_type.return_value.__enter__.return_value = client
            with self.assertRaises(HTTPException) as caught:
                search_kakao_places("비빔밥", 1, 10)
        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(caught.exception.detail, {"code": "KAKAO_LOCAL_UNAVAILABLE"})

    def test_kakao_forbidden_is_reported_as_configuration_problem(self):
        request = httpx.Request("GET", "https://dapi.kakao.com/v2/local/search/keyword.json")
        forbidden = httpx.Response(403, request=request, json={"message": "provider detail"})
        client = Mock()
        client.get.return_value = forbidden
        with patch.dict(os.environ, {"EATLOG_KAKAO_LOCAL_REST_API_KEY": "test-key"}), \
             patch("eatlog_api.domains.discovery.kakao_places.httpx.Client") as client_type:
            client_type.return_value.__enter__.return_value = client
            with self.assertRaises(HTTPException) as caught:
                search_kakao_places("한식", 1, 10)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail, {"code": "KAKAO_LOCAL_NOT_AUTHORIZED"})

    def test_combined_search_prioritizes_eatlog_and_pages_kakao_only(self):
        own = StoreSearchResult(id=uuid4(), name="우리 가게", address="서울 중구 1",
                                thumbnail_url="/customer/store-images/ready-asset/thumb")
        external = PlaceSearchItem(source="kakao", id="42", name="다른 가게",
                                   address="서울 중구 2", category="음식점 > 한식")
        local_search = Mock(return_value=[own])
        kakao_search = Mock(return_value=([external], True))
        app = FastAPI()
        app.include_router(create_place_search_router(local_search, kakao_search))
        with TestClient(app) as client:
            first = client.get("/customer/places/search", params={"q": "  한식  "})
            second = client.get("/customer/places/search", params={"q": "한식", "page": 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.headers["cache-control"], "no-store")
        self.assertEqual([item["source"] for item in first.json()["items"]], ["eatlog", "kakao"])
        self.assertEqual(first.json()["items"][0]["thumbnail_url"], own.thumbnail_url)
        self.assertIsNone(first.json()["items"][1]["thumbnail_url"])
        self.assertEqual(first.json()["next_page"], 2)
        self.assertEqual([item["source"] for item in second.json()["items"]], ["kakao"])
        local_search.assert_called_once_with("한식")

    def test_unconfigured_provider_keeps_eatlog_results_visible(self):
        own = StoreSearchResult(id=uuid4(), name="우리 가게", address="서울 중구 1")
        app = FastAPI()
        app.include_router(create_place_search_router(
            lambda keyword: [own],
            lambda keyword, page, size: (_ for _ in ()).throw(
                HTTPException(503, detail={"code": "KAKAO_LOCAL_NOT_CONFIGURED"})),
        ))
        with TestClient(app) as client:
            response = client.get("/customer/places/search", params={"q": "한식"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"][0]["source"], "eatlog")
        self.assertEqual(response.json()["external_error"], "KAKAO_LOCAL_NOT_CONFIGURED")


if __name__ == "__main__":
    unittest.main()
