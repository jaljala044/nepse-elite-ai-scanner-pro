import unittest
from unittest.mock import Mock
import httpx

from app.news_feed import (
    SOURCE_URLS, _normalise, _qualified_timestamp, fetch_news_payloads,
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


if __name__ == "__main__":
    unittest.main()
