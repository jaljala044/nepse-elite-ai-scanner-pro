from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from capture_chukul_security_history import (
    _first_last_bar,
    _symbol_list,
    capture,
    urlparse_host_ok,
)


def _ts(iso: str) -> float:
    # Chukul daily bars are stamped ~18:15 UTC (NPT midnight next day).
    return datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp()


class ChukulFirstLastBarTests(unittest.TestCase):
    def test_extracts_npt_bar_dates(self):
        payload = {
            "t": [_ts("2012-01-01T18:15:00"), _ts("2012-01-02T18:15:00"),
                  _ts("2026-11-27T18:15:00")],
            "o": [1, 2, 3], "h": [1, 2, 3], "l": [1, 2, 3],
            "c": [1, 2, 3], "vol": [1, 2, 3], "amt": [],
        }
        first, last, count = _first_last_bar(payload)
        self.assertEqual(first, "2012-01-02")
        self.assertEqual(last, "2026-11-28")
        self.assertEqual(count, 3)

    def test_ignores_zero_volume_placeholder_bars(self):
        payload = {
            "t": [_ts("2012-01-01T18:15:00"), _ts("2012-01-02T18:15:00"),
                  _ts("2012-01-03T18:15:00")],
            "o": [1, 2, 3], "h": [1, 2, 3], "l": [1, 2, 3],
            "c": [1, 2, 3], "vol": [0, 5, 0], "amt": [0, 10, 0],
        }
        first, last, count = _first_last_bar(payload)
        self.assertEqual(first, "2012-01-03")
        self.assertEqual(last, "2012-01-03")
        self.assertEqual(count, 3)

    def test_empty_and_malformed_payloads(self):
        self.assertEqual(_first_last_bar(None), (None, None, 0))
        self.assertEqual(_first_last_bar({}), (None, None, 0))
        self.assertEqual(_first_last_bar({"t": []}), (None, None, 0))
        self.assertEqual(_first_last_bar({"t": ["bad"]}), (None, None, 0))

    def test_symbol_list_dedupes_and_sorts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cls.json"
            path.write_text(json.dumps([
                {"symbol": "BBB"}, {"symbol": "AAA"}, {"symbol": "BBB"}, {},
            ]))
            self.assertEqual(_symbol_list(path), ["AAA", "BBB"])

    def test_origin_verification(self):
        self.assertTrue(urlparse_host_ok("https://chukul.com/api/data/historydata/data/?symbol=X"))
        self.assertFalse(urlparse_host_ok("http://chukul.com/x"))
        self.assertFalse(urlparse_host_ok("https://evil.example.com/x"))


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body
        self.status = 200
        self.headers = {"content-type": "application/json", "date": "x"}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


class ChukulCaptureTests(unittest.TestCase):
    def test_capture_preserves_raw_bytes_and_summary(self):
        ts1 = _ts("2024-05-19T18:15:00")
        ts2 = _ts("2024-05-20T18:15:00")
        body = json.dumps({
            "t": [ts2, ts1], "o": [1, 1], "h": [1, 1],
            "l": [1, 1], "c": [1, 1], "vol": [1, 1], "amt": [],
        }).encode()

        import urllib.request
        calls = []

        def fake_urlopen(req, timeout=60, context=None):
            calls.append(req.full_url)
            return _FakeResponse(body)

        original = urllib.request.urlopen
        urllib.request.urlopen = fake_urlopen
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp)
                report = capture(["AAA", "BBB"], out_dir)
                self.assertEqual(report["symbols_with_bars"], 2)
                self.assertEqual(len(calls), 2)
                self.assertTrue(all("from=631152000" in u and "symbol=" in u for u in calls))
                out = out_dir / "symbols" / "AAA.json"
                self.assertEqual(out.read_bytes(), body)
                checksums = (out_dir / "SHA256SUMS").read_text().strip().splitlines()
                self.assertEqual(len(checksums), 2)
                summary = json.loads((out_dir / "parsed-history-summary.json").read_text())
                self.assertEqual(summary[0]["first_bar_date"], "2024-05-20")
                self.assertEqual(summary[0]["last_bar_date"], "2024-05-21")
                self.assertFalse(report["canonical_promotion_allowed"])
        finally:
            urllib.request.urlopen = original


if __name__ == "__main__":
    unittest.main()
