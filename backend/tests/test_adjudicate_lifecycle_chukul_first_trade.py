from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import adjudicate_lifecycle_chukul_first_trade as adj


def _coverage_row(symbol="AAA", security_id="1", status="unverified"):
    return {
        "security_id": security_id, "symbol": symbol,
        "instrument_type": "equity", "valid_from": "",
        "valid_to": "", "target_in_scope": "true",
        "valid_from_evidence_status": status,
        "valid_from_evidence_uri": "", "valid_from_evidence_note": "",
    }


def _write_csv(path, rows, fields):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def _chukul_ts(npt_year, npt_month, npt_day):
    # Chukul stamps daily bars ~18:15 UTC, which is NPT midnight of the
    # *following* calendar day; subtract one day to land on the intended date.
    from datetime import datetime, timedelta, timezone
    day = datetime(npt_year, npt_month, npt_day, tzinfo=timezone.utc) - timedelta(days=1)
    return day.replace(hour=18, minute=15).timestamp()


def _write_chukul(chukul_dir, symbol, payload):
    sym_dir = chukul_dir / "symbols"
    sym_dir.mkdir(parents=True, exist_ok=True)
    (sym_dir / f"{symbol}.json").write_text(json.dumps(payload))


def _payload(first_date="2024-01-02", bars=3):
    times = [_chukul_ts(2024, 1, 2 + i) for i in range(bars)]
    return {"t": times, "o": [1] * bars, "h": [1] * bars, "l": [1] * bars,
            "c": [1] * bars, "vol": [10] * bars, "amt": [10] * bars}


def _classification(symbol="AAA", security_id=1, trading="2024-01-02",
                    listing="2024-01-01"):
    return [{"id": security_id, "symbol": symbol, "listingDate": listing,
             "tradingStartDate": f"{trading}T00:00:00"}]


class AdjudicateFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.coverage = self.root / "coverage.csv"
        self.classification = self.root / "classification.json"
        self.chukul_dir = self.root / "chukul-2024-01-01"
        self.events = self.root / "events.csv"
        _write_csv(self.coverage, [_coverage_row()],
                   adj.COVERAGE_FIELDS)
        self.classification.write_text(json.dumps(
            _classification()), encoding="utf-8")
        _write_chukul(self.chukul_dir, "AAA", _payload())
        _write_csv(self.events, [], adj.EVENT_FIELDS)

    def tearDown(self):
        self.tmp.cleanup()

    def adjudicate(self):
        return adj.adjudicate(self.coverage, self.classification, self.chukul_dir)


class SecurityIdMatchingTests(AdjudicateFixture):
    def test_matches_lifecycle_by_security_id_not_symbol(self):
        adjudicated, promotions = self.adjudicate()
        self.assertEqual(adjudicated[0]["adjudication"], "exact_match")
        self.assertEqual(len(promotions), 1)
        self.assertEqual(promotions[0]["security_id"], "1")

    def test_security_id_symbol_conflict_blocks_promotion(self):
        self.classification.write_text(json.dumps(
            _classification(symbol="BBB")), encoding="utf-8")
        adjudicated, promotions = self.adjudicate()
        self.assertEqual(adjudicated[0]["adjudication"],
                         "security_id_symbol_conflict")
        self.assertEqual(promotions, [])

    def test_symbol_reuse_does_not_leak_across_ids(self):
        rows = [_coverage_row("AAA", "1"), _coverage_row("AAA", "2")]
        _write_csv(self.coverage, rows, adj.COVERAGE_FIELDS)
        self.classification.write_text(json.dumps(
            _classification("AAA", 1) + _classification("AAA", 2,
                                                       trading="2024-01-03")),
            encoding="utf-8")
        adjudicated, _ = self.adjudicate()
        # Under symbol-keyed matching both rows would see the same
        # classification entry; security-id matching gives each row its own
        # official tradingStartDate.
        self.assertEqual(adjudicated[0]["adjudication"], "exact_match")
        self.assertEqual(adjudicated[0]["official_trading_start_date"],
                         "2024-01-02")
        self.assertEqual(adjudicated[1]["official_trading_start_date"],
                         "2024-01-03")


class ChukulArrayValidationTests(unittest.TestCase):
    def test_volume_length_mismatch_is_error(self):
        payload = _payload()
        payload["vol"] = payload["vol"][:-1]
        dates, vols, error = adj._chukul_bar_dates(payload)
        self.assertEqual(error, "volume_length_mismatch")
        self.assertEqual(dates, [])

    def test_nonfinite_timestamp_is_error(self):
        payload = _payload()
        payload["t"][0] = float("nan")
        _, _, error = adj._chukul_bar_dates(payload)
        self.assertTrue(error.startswith("invalid_timestamp_at_"))

    def test_negative_volume_is_error(self):
        payload = _payload()
        payload["vol"][0] = -5
        _, _, error = adj._chukul_bar_dates(payload)
        self.assertTrue(error.startswith("invalid_volume_at_"))

    def test_missing_volume_column_yields_zero_volumes(self):
        payload = _payload()
        del payload["vol"]
        dates, vols, error = adj._chukul_bar_dates(payload)
        self.assertIsNone(error)
        self.assertEqual(len(dates), 3)
        self.assertEqual(vols, [0.0, 0.0, 0.0])

    def test_phantom_dates_excluded_from_first_trade(self):
        # 2019-03-09 is an adjudicated Chukul phantom date (duplicates the
        # 2019-03-10 session); it must never become a first-trade date.
        payload = {"t": [_chukul_ts(2019, 3, 9), _chukul_ts(2019, 3, 10)],
                   "o": [1, 1], "h": [1, 1], "l": [1, 1], "c": [1, 1],
                   "vol": [50, 10], "amt": [1, 1]}
        with tempfile.TemporaryDirectory() as tmp:
            chukul_dir = Path(tmp) / "chukul"
            _write_chukul(chukul_dir, "AAA", payload)
            info = adj._load_chukul_first_dates(chukul_dir)["AAA"]
        self.assertEqual(info["first_positive_volume_date"], "2019-03-10")
        self.assertEqual(info["first_bar_date"], "2019-03-10")
        self.assertEqual(info["bar_count"], 1)

    def test_payload_error_propagates_to_adjudication_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            coverage = root / "coverage.csv"
            _write_csv(coverage, [_coverage_row()], adj.COVERAGE_FIELDS)
            classification = root / "cls.json"
            classification.write_text(json.dumps(_classification()),
                                      encoding="utf-8")
            chukul_dir = root / "chukul"
            _write_chukul(chukul_dir, "AAA", {"t": "not-a-list"})
            adjudicated, _ = adj.adjudicate(coverage, classification, chukul_dir)
        self.assertEqual(adjudicated[0]["chukul_error"], "missing_timestamps")
        self.assertEqual(adjudicated[0]["adjudication"], "insufficient_evidence")


class ApplyPromotionsTests(AdjudicateFixture):
    def test_apply_rolls_back_coverage_replace_failure(self):
        _, promotions = self.adjudicate()
        coverage_before = self.coverage.read_bytes()
        events_before = self.events.read_bytes()
        with patch.object(adj.os, "replace",
                          side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                adj.apply_promotions(
                    self.coverage, self.events, promotions,
                    self.classification, self.chukul_dir)
        self.assertEqual(self.coverage.read_bytes(), coverage_before)
        self.assertEqual(self.events.read_bytes(), events_before)
        self.assertEqual(list(self.coverage.parent.glob("*.tmp")), [])

    def test_apply_rolls_back_events_append_failure(self):
        _, promotions = self.adjudicate()
        coverage_before = self.coverage.read_bytes()
        events_before = self.events.read_bytes()
        original_open = Path.open
        events_path = self.events

        def flaky_open(path_self, mode="r", *args, **kwargs):
            if mode == "ab" and path_self == events_path:
                raise OSError("disk full")
            return original_open(path_self, mode, *args, **kwargs)

        with patch.object(Path, "open", flaky_open):
            with self.assertRaises(OSError):
                adj.apply_promotions(
                    self.coverage, self.events, promotions,
                    self.classification, self.chukul_dir)
        self.assertEqual(self.coverage.read_bytes(), coverage_before)
        self.assertEqual(self.events.read_bytes(), events_before)

    def test_apply_uses_security_id_and_records_evidence_paths(self):
        _, promotions = self.adjudicate()
        adj.apply_promotions(
            self.coverage, self.events, promotions,
            self.classification, self.chukul_dir)
        with self.coverage.open(newline="") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(row["valid_from"], "2024-01-02")
        self.assertEqual(row["valid_from_evidence_status"],
                         "verified_primary_notice")
        self.assertIn("raw capture", row["valid_from_evidence_note"])
        self.assertIn("symbols/AAA.json", row["valid_from_evidence_note"])
        with self.events.open(newline="") as stream:
            event_rows = list(csv.DictReader(stream))
        self.assertEqual(len(event_rows), 1)
        self.assertEqual(event_rows[0]["security_id"], "1")
        self.assertEqual(event_rows[0]["event_type"],
                         "exchange_reported_trading_start_reference")
        self.assertEqual(event_rows[0]["review_status"],
                         "primary_exchange_reference_verified")


if __name__ == "__main__":
    unittest.main()
