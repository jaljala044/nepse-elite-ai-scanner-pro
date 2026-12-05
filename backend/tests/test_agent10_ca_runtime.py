#!/usr/bin/env python3
"""Agent 10 — CA runtime service tests (P0 T12/T13)."""
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app import ca_runtime as ca  # noqa: E402


def _ev(**kw):
    base = {
        "symbol": "AAA", "kind": "bonus_issue",
        "ex_date": "2026-03-01", "record_date": "2026-02-27",
        "effective_date": "2026-03-02",
        "announced_at": "2026-01-15T00:00:00+00:00",
        "available_at": "2026-01-15T00:00:00+00:00",
        "status": "confirmed",
        "approval_status": "AGM_APPROVED",
        "source_tier": "primary_nepse_notice",
        "evidence_id": "ev-1", "document_sha256": "ab" * 32,
        "factor": "1.5",
    }
    base.update(kw)
    return base


class NormalizeTests(unittest.TestCase):
    def test_bonus_maps_and_preserves_fields(self):
        ev = ca.normalize_event(_ev())
        self.assertEqual(ev["action_type"], "bonus")
        self.assertEqual(ev["symbol"], "AAA")
        self.assertEqual(ev["price_basis"], "RAW_UNADJUSTED")
        self.assertFalse(ev["adjustment_applied"])
        self.assertEqual(ev["admitted_records"], 0)

    def test_missing_ex_date_flagged(self):
        ev = ca.normalize_event(_ev(ex_date=None))
        self.assertEqual(ev["restriction"], "MISSING_REQUIRED_FIELDS")
        self.assertIn("ex_date", ev["missing_fields"])

    def test_malformed_event_quarantined(self):
        self.assertEqual(ca.normalize_event("junk")["status"],
                         "QUARANTINED")
        self.assertEqual(ca.normalize_event({})["action_type"], None)

    def test_kinds_map_to_policy_vocabulary(self):
        self.assertEqual(ca.normalize_event(_ev(kind="rights_issue"))
                         ["action_type"], "right")
        self.assertEqual(ca.normalize_event(_ev(kind="cash_dividend"))
                         ["action_type"], "cash_dividend")
        self.assertEqual(ca.normalize_event(_ev(kind="trading_suspension"))
                         ["action_type"], "other")


class EventHistoryTests(unittest.TestCase):
    def test_pit_excludes_future_available(self):
        evs = [_ev(available_at="2026-06-01T00:00:00+00:00"),
               _ev(evidence_id="ev-0",
                   available_at="2026-01-01T00:00:00+00:00")]
        h = ca.event_history("AAA", events=evs,
                             decision_time="2026-02-01T00:00:00Z")
        self.assertEqual(h["event_count"], 1)
        self.assertEqual(h["future_dated_excluded"], 1)
        self.assertEqual(h["price_basis"], "RAW_UNADJUSTED")

    def test_no_events_empty_history(self):
        h = ca.event_history("ZZZ", events=[], decision_time=None)
        self.assertEqual(h["event_count"], 0)
        self.assertFalse(h["has_confirmed_effective_event"])


class EligibilityTests(unittest.TestCase):
    def test_unverified_approval_blocks(self):
        r = ca.adjustment_eligibility(
            _ev(approval_status="DECLARED_UNATTESTED"),
            decision_time="2026-06-01T00:00:00Z",
            independently_reviewed=True)
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("approval_unverified", r["reason"])
        self.assertFalse(r["adjustment_applied"])
        self.assertFalse(r["raw_price_series_mutated"])

    def test_missing_effective_date_blocks(self):
        r = ca.adjustment_eligibility(
            _ev(effective_date=None),
            decision_time="2026-06-01T00:00:00Z",
            independently_reviewed=True)
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("effective_date_unknown", r["reason"])

    def test_incomplete_event_ineligible(self):
        r = ca.adjustment_eligibility(
            {"symbol": "AAA", "kind": "bonus"},
            decision_time="2026-06-01T00:00:00Z")
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertEqual(r["reason"], "incomplete_or_unverified_event")

    def test_full_evidence_still_requires_review(self):
        r = ca.adjustment_eligibility(
            _ev(), decision_time="2026-06-01T00:00:00Z",
            independently_reviewed=False)
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("independent_review_required", r["reason"])


class RestrictionReportTests(unittest.TestCase):
    def test_no_clearance_is_restricted(self):
        r = ca.restriction_report("AAA", events=[_ev()])
        self.assertTrue(r["ca_restricted"])
        self.assertEqual(r["clearance_status"], "NO_CLEARANCE_RECORD")
        self.assertEqual(r["price_basis"], "RAW_UNADJUSTED")

    def test_verified_clearance_lifts_restriction(self):
        r = ca.restriction_report(
            "AAA", events=[_ev()],
            clearance={"record_tier": "VERIFIED_DISTRIBUTION_EVENT"})
        self.assertFalse(r["ca_restricted"])
        self.assertEqual(r["restriction_reasons"], [])

    def test_partial_clearance_stays_restricted(self):
        r = ca.restriction_report(
            "AAA", events=[_ev()],
            clearance={"record_tier": "PARTIALLY_CORROBORATED_EVENT"})
        self.assertTrue(r["ca_restricted"])


class CorrectionImpactTests(unittest.TestCase):
    def test_no_corrections_not_computable(self):
        r = ca.correction_impact(events=[_ev()])
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["price_basis"], "RAW_UNADJUSTED")

    def test_unresolved_events_block(self):
        r = ca.correction_impact(
            corrections=[{"id": "c1"}],
            events=[_ev(status="provisional", effective_date=None)])
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["reason"], "unresolved_ca_events_present")

    def test_verified_inputs_research_only(self):
        r = ca.correction_impact(
            corrections=[{"id": "c1"}], events=[_ev()], symbol="aaa")
        self.assertEqual(r["status"], "RESEARCH_ONLY")
        self.assertFalse(r["adjustment_applied"])
        self.assertEqual(r["symbol"], "AAA")


class ServiceContractTests(unittest.TestCase):
    def test_status_contract(self):
        s = ca.service_status()
        self.assertEqual(s["price_basis_default"], "RAW_UNADJUSTED")
        self.assertEqual(s["admitted_records"], 0)
        self.assertTrue(s["research_only"])
        self.assertFalse(s["production_recommendations_enabled"])
        for fn in ("event_history", "approval_status",
                   "adjustment_eligibility", "restriction_report",
                   "correction_impact"):
            self.assertIn(fn, s["contracts"])


if __name__ == "__main__":
    unittest.main()
