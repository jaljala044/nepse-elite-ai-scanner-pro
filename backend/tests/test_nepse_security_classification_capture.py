from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from capture_nepse_security_classification import capture, main


class _Response:
    def __init__(self, body: bytes, page: int, status: int = 200):
        self.url = f"https://nepalstock.com.np/api/nots/security/classification?page={page}"
        self.status_code = status
        self.content = body
        self.headers = {"content-type": "application/json"}

    def read(self):
        return self.content


class _PaginatedClient:
    def __init__(self, timeout, pages, statuses=None):
        self.client = SimpleNamespace(event_hooks={"response": []})
        self.pages = pages
        self.statuses = statuses or {}

    def requestGETAPI(self, path):
        page = int(path.rsplit("page=", 1)[1])
        body = self.pages[page]
        response = _Response(body, page, self.statuses.get(page, 200))
        for hook in self.client.event_hooks["response"]:
            hook(response)
        return json.loads(body)

    def close(self):
        pass


class NepseSecurityClassificationCaptureTests(unittest.TestCase):
    def _client_patch(self, pages, statuses=None):
        class Client(_PaginatedClient):
            def __init__(self, timeout):
                super().__init__(timeout, pages, statuses)
        return patch.dict(sys.modules, {"nepse_client": SimpleNamespace(NepseClient=Client)})

    def _pages(self):
        return {
            0: b'{"content":[{"id":1,"symbol":"AAA","listingDate":"2020-01-01","tradingStartDate":"2020-01-02"}],"totalPages":2}',
            1: b'{"content":[{"id":2,"symbol":"BBB","listingDate":"2021-05-05","tradingStartDate":"2021-05-06"}],"totalPages":2}',
        }

    def test_complete_capture_preserves_all_pages_and_hashes(self):
        with tempfile.TemporaryDirectory() as tmp, self._client_patch(self._pages()):
            report = capture(Path(tmp))
            self.assertTrue(report["capture_complete"], report["integrity_errors"])
            self.assertEqual(report["pages_captured"], 2)
            self.assertEqual(report["row_count"], 2)
            self.assertEqual(report["unique_symbol_count"], 2)
            self.assertEqual(report["unique_security_id_count"], 2)
            self.assertEqual(report["request_errors"], [])
            self.assertEqual(len((Path(tmp) / "SHA256SUMS").read_text().strip().splitlines()), 2)
            parsed = json.loads((Path(tmp) / "parsed-classification.json").read_text())
            self.assertEqual([row["symbol"] for row in parsed], ["AAA", "BBB"])
            self.assertFalse(report["canonical_promotion_allowed"])

    def test_non_200_response_cannot_be_complete(self):
        with tempfile.TemporaryDirectory() as tmp, self._client_patch(self._pages(), {1: 503}):
            report = capture(Path(tmp))
        self.assertFalse(report["capture_complete"])
        self.assertIn("page_1:http_status_not_200", report["integrity_errors"])

    def test_max_pages_limit_cannot_be_reported_as_complete(self):
        with tempfile.TemporaryDirectory() as tmp, self._client_patch(self._pages()):
            report = capture(Path(tmp), max_pages=1)
        self.assertFalse(report["capture_complete"])
        self.assertTrue(any("MaxPagesExceeded" in error["type"] for error in report["request_errors"]))

    def test_duplicate_security_identity_fails_integrity(self):
        pages = self._pages()
        pages[1] = b'{"content":[{"id":1,"symbol":"AAA"}],"totalPages":2}'
        with tempfile.TemporaryDirectory() as tmp, self._client_patch(pages):
            report = capture(Path(tmp))
        self.assertFalse(report["capture_complete"])
        self.assertIn("duplicate_security_id", report["integrity_errors"])
        self.assertIn("duplicate_symbol", report["integrity_errors"])

    def test_inconsistent_total_pages_fails_integrity(self):
        pages = self._pages()
        pages[1] = b'{"content":[{"id":2,"symbol":"BBB"}],"totalPages":3}'
        with tempfile.TemporaryDirectory() as tmp, self._client_patch(pages):
            report = capture(Path(tmp))
        self.assertFalse(report["capture_complete"])
        self.assertTrue(any("InconsistentTotalPages" == error["type"] for error in report["request_errors"]))

    def test_network_error_is_preserved_and_capture_fails_closed(self):
        class OfflineClient:
            def __init__(self, timeout):
                self.client = SimpleNamespace(event_hooks={"response": []})
            def requestGETAPI(self, path):
                raise RuntimeError("fixture network failure")
            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(sys.modules, {"nepse_client": SimpleNamespace(NepseClient=OfflineClient)}):
                report = capture(Path(tmp))
        self.assertFalse(report["capture_complete"])
        self.assertEqual(report["pages_captured"], 0)
        self.assertEqual(report["request_errors"][0]["type"], "RuntimeError")

    def test_main_returns_nonzero_for_empty_or_incomplete_capture(self):
        class EmptyClient:
            def __init__(self, timeout):
                self.client = SimpleNamespace(event_hooks={"response": []})
            def requestGETAPI(self, path):
                return {"content": [], "totalPages": 1}
            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            output = io.StringIO()
            with patch.dict(sys.modules, {"nepse_client": SimpleNamespace(NepseClient=EmptyClient)}):
                with patch.object(sys, "argv", ["capture", "--output-dir", tmp]):
                    with redirect_stdout(output):
                        exit_code = main()
        self.assertEqual(exit_code, 1)
        self.assertFalse(json.loads(output.getvalue())["capture_complete"])


if __name__ == "__main__":
    unittest.main()
