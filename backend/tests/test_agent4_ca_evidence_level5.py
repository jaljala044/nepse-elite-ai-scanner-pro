"""Agent-4 CA evidence adapter tests — fail-closed consumption."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import agent4_ca_evidence as a4  # noqa: E402

ENTRY = {"security": "AAA", "event_kinds": ["bonus_issue"],
         "verification_status": "VERIFIED_PRIMARY",
         "capture_id": "cap1", "document_sha256": "d" * 64,
         "ex_date": "2026-02-01", "record_date": "2026-01-30",
         "entitlement_ratio": "1.5", "knowledge_date":
         "2026-01-20T00:00:00+05:45",
         "announcement_date": "2026-01-15", "source_authority": "test"}


def _write(doc):
    t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                    delete=False)
    json.dump(doc, t)
    t.close()
    return t.name


class TestAgent4CAAdapter(unittest.TestCase):

    def test_verified_bonus_maps_to_event(self):
        p = _write({"entries": [ENTRY]})
        out = a4.load_agent4_ca_evidence(p)
        self.assertEqual(out["summary"]["usable_events"], 1)
        ev = out["events"][0]
        self.assertEqual(ev["action_type"], "bonus")
        self.assertEqual(ev["status"], "confirmed")
        self.assertEqual(ev["ex_date"], "2026-02-01")
        self.assertEqual(ev["record_date"], "2026-01-30")
        self.assertEqual(ev["symbol"], "AAA")

    def test_unverified_ocr_never_promoted(self):
        # real Agent-4 @e1c55a9a state: all UNVERIFIED_OCR_REVIEW
        e = dict(ENTRY, verification_status="UNVERIFIED_OCR_REVIEW")
        p = _write({"entries": [e]})
        out = a4.load_agent4_ca_evidence(p)
        self.assertEqual(out["events"], [])
        self.assertEqual(out["summary"]["usable_events"], 0)
        self.assertEqual(out["excluded"][0]["reason"],
                         "verification_status:UNVERIFIED_OCR_REVIEW")

    def test_missing_dates_excluded_even_when_verified(self):
        e = dict(ENTRY, ex_date=None, record_date=None)
        p = _write({"entries": [e]})
        out = a4.load_agent4_ca_evidence(p)
        self.assertEqual(out["events"], [])
        self.assertTrue(any("missing_dates" in x["reason"]
                            for x in out["excluded"]))

    def test_suspension_requires_window(self):
        e = {"security": "BBB", "kind": "trading_suspension",
             "verification_status": "VERIFIED",
             "suspension_start": "2026-03-01",
             "resumption_date": "2026-03-10",
             "knowledge_date": "2026-02-20T00:00:00+05:45"}
        p = _write({"entries": [e]})
        out = a4.load_agent4_ca_evidence(p)
        self.assertEqual(len(out["events"]), 1)
        ev = out["events"][0]
        self.assertEqual(ev["action_type"], "trading_suspension")
        self.assertEqual(ev["start_date"], "2026-03-01")
        self.assertEqual(ev["end_date"], "2026-03-10")
        # unknown interval (null resumption) must NOT become an event
        e2 = dict(e, resumption_date=None)
        p2 = _write({"entries": [e2]})
        out2 = a4.load_agent4_ca_evidence(p2)
        self.assertEqual(out2["events"], [])

    def test_suspension_ledger_shape_supported(self):
        doc = {"ledger": {"BBC": {"events": [
            {"security": "BBC", "kind": "trading_suspension",
             "verification_status": "VERIFIED",
             "suspension_start": "2026-01-05",
             "resumption_date": "2026-01-12",
             "knowledge_date": "2026-01-01T00:00:00+05:45"}]}}}
        out = a4.load_agent4_ca_evidence(_write(doc))
        self.assertEqual(out["summary"]["usable_events"], 1)

    def test_malformed_root_and_sibling_sections_are_reported(self):
        out = a4.load_agent4_ca_evidence(_write([]))
        self.assertEqual(out["summary"]["error"], "malformed_root")
        doc = {"ledger": {"BROKEN": None, "GOOD": {"events": [
            {"security": "BBB", "kind": "trading_suspension",
             "verification_status": "VERIFIED",
             "suspension_start": "2026-03-01",
             "resumption_date": "2026-03-10"}]}}}
        out = a4.load_agent4_ca_evidence(_write(doc))
        self.assertEqual(out["summary"]["usable_events"], 1)
        self.assertTrue(any(x["reason"] == "section_malformed"
                            for x in out["excluded"]))

    def test_invalid_suspension_dates_and_numeric_event_kinds_excluded(self):
        bad_date = {"security": "BBB", "kind": "trading_suspension",
                    "verification_status": "VERIFIED",
                    "suspension_start": "unknown",
                    "resumption_date": "2026-03-10"}
        reversed_window = dict(bad_date, suspension_start="2026-03-11")
        numeric_kinds = dict(ENTRY, event_kinds=42)
        out = a4.load_agent4_ca_evidence(_write(
            {"entries": [bad_date, reversed_window, numeric_kinds]}))
        self.assertEqual(out["events"], [])
        reasons = [x["reason"] for x in out["excluded"]]
        self.assertTrue(any(x.startswith("missing_dates") for x in reasons))
        self.assertIn("invalid_dates:suspension_window_order", reasons)
        self.assertIn("event_kinds_malformed", reasons)

    def test_dividend_and_rights_terms_forwarded(self):
        dividend = dict(ENTRY, event_kinds=["cash_dividend"],
                        cash_per_share="5", ex_date="2026-02-01")
        rights = dict(ENTRY, event_kinds=["rights_issue"],
                      subscription_price="100", ex_date="2026-02-01")
        out = a4.load_agent4_ca_evidence(_write(
            {"entries": [dividend, rights]}))
        self.assertEqual(out["events"][0]["cash_per_share"], "5")
        self.assertEqual(out["events"][1]["subscription_price"], "100")

    def test_missing_event_kind_is_explicitly_excluded(self):
        out = a4.load_agent4_ca_evidence(_write(
            {"entries": [dict(ENTRY, event_kinds=None, kind=None)]}))
        self.assertIn("missing_kind", [x["reason"] for x in out["excluded"]])

    def test_unreadable_fails_closed(self):
        out = a4.load_agent4_ca_evidence("/nonexistent/x.json")
        self.assertEqual(out["events"], [])
        self.assertIn("error", out["summary"])

    def test_entitlement_ratio_not_fabricated(self):
        e = dict(ENTRY, entitlement_ratio=None)
        p = _write({"entries": [e]})
        out = a4.load_agent4_ca_evidence(p)
        self.assertNotIn("factor", out["events"][0])

    def test_real_agent4_artifact_yields_zero_events(self):
        # path injected via env for the real checkout; skipped if absent
        import os
        p = os.environ.get("AGENT4_CA_LEDGER")
        if not p or not Path(p).exists():
            self.skipTest("agent4 artifact not present")
        out = a4.load_agent4_ca_evidence(p)
        self.assertEqual(out["summary"]["usable_events"], 0)
        self.assertGreater(out["summary"]["excluded"], 0)


if __name__ == "__main__":
    unittest.main()
