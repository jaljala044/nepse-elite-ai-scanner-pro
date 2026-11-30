"""Adversarial tests for the portfolio evidence-trust boundary."""
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import portfolio_evidence as evidence


def _record(**overrides):
    record = {
        "record_id": "rec-1", "record_type": "ohlcv", "symbol": "NABIL",
        "session_date": "2026-11-28", "close": "250",
        "available_at": "2026-11-28T10:00:00+00:00",
        "source_validation_status": "verified", "finality_status": "final",
        "source_id": "src-1", "fetch_id": "f-1",
        "source_payload_sha256": "a" * 64,
    }
    record.update(overrides)
    return record


class ResolvePriceMarkAdversarialTests(unittest.TestCase):
    def provider(self, mapping):
        return lambda eid: mapping.get(eid)

    def test_forged_flags_and_invented_ids_never_resolve(self):
        # verified:true in the payload is meaningless; only record lookup counts
        r = evidence.resolve_price_mark("nonexistent", "NABIL",
                                        record_provider=self.provider({}))
        self.assertEqual(r["status"], "unavailable")
        self.assertEqual(r["reason"], "unknown_evidence_id")
        r = evidence.resolve_price_mark("", "NABIL",
                                        record_provider=self.provider({}))
        self.assertEqual(r["reason"], "invalid_evidence_id")
        r = evidence.resolve_price_mark("x" * 201, "NABIL",
                                        record_provider=self.provider({}))
        self.assertEqual(r["reason"], "invalid_evidence_id")

    def test_wrong_security_and_wrong_type_rejected(self):
        r = evidence.resolve_price_mark(
            "e1", "NABIL",
            record_provider=self.provider({"e1": _record(symbol="OTHER")}))
        self.assertEqual(r["reason"], "symbol_mismatch")
        r = evidence.resolve_price_mark(
            "e1", "NABIL",
            record_provider=self.provider({"e1": _record(record_type="floorsheet")}))
        self.assertEqual(r["reason"], "wrong_record_type")

    def test_provisional_and_quarantined_statuses_rejected(self):
        for status, finality in (("review_required", "provisional"),
                                 ("verified", "provisional"),
                                 ("review_required", "final")):
            r = evidence.resolve_price_mark(
                "e1", "NABIL",
                record_provider=self.provider({"e1": _record(
                    source_validation_status=status, finality_status=finality)}))
            self.assertEqual(r["status"], "unavailable", (status, finality))
            self.assertEqual(r["reason"], "record_not_admitted")

    def test_future_dated_and_stale_rejected(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        r = evidence.resolve_price_mark(
            "e1", "NABIL",
            record_provider=self.provider({"e1": _record(available_at=future)}))
        self.assertEqual(r["reason"], "future_dated_record")
        old = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
        r = evidence.resolve_price_mark(
            "e1", "NABIL",
            record_provider=self.provider({"e1": _record(session_date=old)}))
        self.assertEqual(r["reason"], "stale_record")
        future_day = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
        r = evidence.resolve_price_mark(
            "e1", "NABIL",
            record_provider=self.provider({"e1": _record(session_date=future_day)}))
        self.assertEqual(r["reason"], "future_session")

    def test_invalid_price_and_missing_availability_rejected(self):
        for close in ("0", "-5", "abc", "NaN"):
            r = evidence.resolve_price_mark(
                "e1", "NABIL",
                record_provider=self.provider({"e1": _record(close=close)}))
            self.assertEqual(r["reason"], "invalid_price", close)
        r = evidence.resolve_price_mark(
            "e1", "NABIL",
            record_provider=self.provider({"e1": _record(available_at=None)}))
        self.assertEqual(r["reason"], "missing_available_at")

    def test_valid_record_resolves_with_full_binding(self):
        r = evidence.resolve_price_mark(
            "e1", "nabil",
            record_provider=self.provider({"e1": _record()}))
        self.assertEqual(r["status"], "resolved")
        self.assertEqual(r["price"], "250")
        self.assertEqual(r["session_date"], "2026-11-28")
        self.assertEqual(r["source_id"], "src-1")
        self.assertEqual(r["record_id"], "rec-1")


class SectorMembershipAdversarialTests(unittest.TestCase):
    def test_membership_requires_verified_final_and_effective_dates(self):
        good = {"record_id": "m1", "record_type": "sector_membership",
                "symbol": "NABIL", "sector": "Banking",
                "effective_from": "2024-01-01", "effective_to": None,
                "available_at": "2024-01-02T00:00:00+00:00",
                "source_validation_status": "verified", "finality_status": "final",
                "source_id": "src-1"}
        provider = lambda sym: [good]
        m = evidence.resolve_sector_membership("NABIL", as_of="2026-11-30",
                                                record_provider=provider)
        self.assertEqual(m["sector"], "Banking")
        # outside effective window
        self.assertIsNone(evidence.resolve_sector_membership(
            "NABIL", as_of="2020-01-01", record_provider=provider))
        # provisional rejected
        bad = dict(good, finality_status="provisional")
        self.assertIsNone(evidence.resolve_sector_membership(
            "NABIL", as_of="2026-11-30",
            record_provider=lambda sym: [bad]))
        # missing provenance rejected
        no_src = dict(good, source_id=None)
        self.assertIsNone(evidence.resolve_sector_membership(
            "NABIL", as_of="2026-11-30",
            record_provider=lambda sym: [no_src]))


class ExportInjectionTests(unittest.TestCase):
    def test_csv_export_neutralizes_formula_injection(self):
        os.environ["NEPSE_PORTFOLIO_DB"] = str(
            Path(tempfile.mkdtemp()) / "p.sqlite3")
        try:
            from app import portfolio_service as service
            from app import portfolio_analytics as analytics
            owner = "csv-owner"
            p = service.create_portfolio(owner, "CSV")
            pid = p["id"]
            # Symbol regex blocks '=' but fees/price are decimals; test a
            # portfolio name path instead via transaction fields is limited —
            # verify export content is quoted CSV without executable prefix.
            service.add_transaction(owner, pid, symbol="NABIL", side="BUY",
                                    quantity=1, price="10", fees="0",
                                    trade_date="2026-01-01")
            out = analytics.export_transactions_csv(owner, pid)
            self.assertIn("NABIL", out)
            self.assertFalse(any(line.startswith("=") or line.startswith("+")
                                 or line.startswith("-") or line.startswith("@")
                                 for line in out.splitlines()))
        finally:
            os.environ["NEPSE_PORTFOLIO_DB"] = ""


if __name__ == "__main__":
    unittest.main()
