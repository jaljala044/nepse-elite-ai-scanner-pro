import unittest
from unittest.mock import Mock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.news_feed import (
    SOURCE_URLS, _normalise, _qualified_timestamp, fetch_news_payloads, router,
)


class NewsFeedTests(unittest.TestCase):
    def test_naive_timestamp_is_not_assumed_to_be_nepal_time(self):
        value, status = _qualified_timestamp("2026-12-15T11:58:59.593")
        self.assertIsNone(value)
        self.assertEqual(status, "timezone_missing")

    def test_timezone_qualified_timestamp_is_normalised(self):
        value, status = _qualified_timestamp("2026-12-15T11:58:59+05:45")
        self.assertEqual(status, "qualified")
        self.assertEqual(value, "2026-12-15T06:13:59Z")

    def test_disclosure_keeps_mirror_tier_and_nepse_attachment_separate(self):
        item = _normalise("disclosures", {
            "id": 123, "symbol": "nabil", "title": "AGM Notice",
            "body": "Annual general meeting", "publishedAt": "2026-12-15T10:00:00",
            "documents": [{"id": 1, "fileUrl": "https://www.nepalstock.com.np/api/nots/security/fetchFiles?fileLocation=x.pdf"}],
        })
        self.assertEqual(item["source_tier"], "third_party_mirror")
        self.assertEqual(item["symbol"], "NABIL")
        self.assertIsNone(item["published_at"])
        self.assertEqual(item["timestamp_status"], "timezone_missing")
        self.assertIn("nepalstock.com.np", item["attachment_url"])
        self.assertIn("not independently verified", item["attachment_label"])

    def test_rejects_non_nepse_attachment_host(self):
        item = _normalise("exchange_messages", {
            "id": 7, "title": "Dividend", "fileUrl": "https://evil.example/file.pdf"
        })
        self.assertIsNone(item["attachment_url"])

    def test_missing_publication_date_is_not_replaced_by_expiry(self):
        item = _normalise("notices", {
            "id": 8, "title": "Exchange circular", "expiresAt": "2026-12-20"
        })
        self.assertIsNone(item["published_at"])
        self.assertIsNone(item["published_date"])
        self.assertEqual(item["expires_at"], "2026-12-20")

    def test_stable_identity_includes_feed_and_record_id(self):
        a = _normalise("disclosures", {"id": 1, "title": "Same headline"})
        b = _normalise("exchange_messages", {"id": 1, "title": "Same headline"})
        self.assertNotEqual(a["id"], b["id"])

    def test_fetch_rejects_wrong_feed_shapes(self):
        class FakeClient:
            def get(self, url):
                response = Mock()
                response.raise_for_status.return_value = None
                response.content = b"[]"
                response.json.return_value = {"wrong": []} if url.endswith("disclosures.json") else []
                return response
        items, errors = fetch_news_payloads(FakeClient())
        self.assertTrue(any(x["feed"] == "disclosures" for x in errors))
        self.assertIsInstance(items, list)


class NewsRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)
        self.payload = {
            "status": "available", "source": "YONEPSE mirror",
            "source_id": "yonepse_public_mirror", "source_tier": "third_party_mirror",
            "retrieved_at": "2026-12-15T12:00:00Z", "cache_ttl_seconds": 300,
            "freshness": "source_freshness_unverified", "errors": [],
            "items": [
                {"id": "mirror:disclosures:1", "symbol": "NABIL", "category": "Dividend",
                 "record_type": "disclosures", "published_date": "2026-12-14"},
                {"id": "mirror:exchange_messages:2", "symbol": "EBL", "category": "AGM/SGM",
                 "record_type": "exchange_messages", "published_date": "2026-12-15"},
            ],
        }

    def test_symbol_category_and_type_filters(self):
        with patch("app.news_feed.get_news", return_value=self.payload):
            response = self.client.get("/v1/news", params={
                "symbol": "NABIL", "category": "Dividend", "record_type": "disclosures"
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["items"][0]["symbol"], "NABIL")

    def test_date_filter_excludes_rows_without_source_date(self):
        with patch("app.news_feed.get_news", return_value=self.payload):
            response = self.client.get("/v1/news", params={"date_from": "2026-12-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["items"][0]["symbol"], "EBL")

    def test_invalid_symbol_and_reversed_date_range_rejected(self):
        with patch("app.news_feed.get_news", return_value=self.payload):
            invalid_symbol = self.client.get("/v1/news", params={"symbol": "bad-symbol"})
            reversed_dates = self.client.get("/v1/news", params={
                "date_from": "2026-12-16", "date_to": "2026-12-15"
            })
        self.assertEqual(invalid_symbol.status_code, 422)
        self.assertEqual(reversed_dates.status_code, 422)


if __name__ == "__main__":
    unittest.main()
