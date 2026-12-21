#!/usr/bin/env python3
"""Agent 10 — CA runtime service tests (P0 T12–T19)."""
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app import ca_runtime as ca  # noqa: E402

CUT = "2026-06-01T00:00:00Z"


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
        self.assertEqual(ev["evidence_class"], "caller_attested")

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

    def test_bs_ex_date_never_treated_as_gregorian(self):
        ev = ca.normalize_event(_ev(ex_date=None,
                                    ex_date_bs="2080-04-09"))
        self.assertIsNone(ev["ex_date"])
        self.assertEqual(ev["ex_date_bs"], "2080-04-09")
        self.assertEqual(ev["ex_date_status"], "BS_UNCONVERTED")

    def test_verified_store_upgrades_evidence_class(self):
        ev = ca.normalize_event(_ev(), verified_store=["ev-1"])
        self.assertEqual(ev["evidence_class"], "verified_store")
        self.assertTrue(ev["approval_attested"])
        # caller-attested twin stays unverified even with approval label
        ev2 = ca.normalize_event(_ev())
        self.assertFalse(ev2["approval_attested"])
        self.assertEqual(ev2["approval_claim"], "AGM_APPROVED")

    def test_hash_presence_alone_not_authenticity(self):
        ev = ca.normalize_event(_ev(document_sha256="ff" * 32))
        self.assertEqual(ev["evidence_class"], "caller_attested")


class IdentityTests(unittest.TestCase):
    def test_symbol_security_id_conflict_quarantined_without_master(self):
        ev = ca.normalize_event(_ev(symbol="AAA", security_id="BBB"))
        self.assertEqual(ev["status"], "QUARANTINED")
        self.assertEqual(ev["reason"],
                         "identity_conflict_symbol_vs_security_id")

    def test_security_master_matching_pair_is_authoritative(self):
        ev = ca.normalize_event(
            _ev(symbol="AAA", security_id="SEC-001"),
            security_master={"AAA": "SEC-001"})
        self.assertEqual(ev["status"], "provisional")
        self.assertEqual(ev["security_id"], "SEC-001")
        self.assertIsNone(ev.get("reason"))

    def test_security_master_resolves_identity(self):
        ev = ca.normalize_event(_ev(security_id=None),
                                security_master={"AAA": "SEC-001"})
        self.assertEqual(ev["security_id"], "SEC-001")
        self.assertEqual(ev["symbol"], "AAA")

    def test_security_master_conflict_quarantined(self):
        ev = ca.normalize_event(
            _ev(security_id="SEC-999"),
            security_master={"AAA": "SEC-001"})
        self.assertEqual(ev["status"], "QUARANTINED")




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

    def test_missing_decision_time_rejected(self):
        h = ca.event_history("ZZZ", events=[], decision_time=None)
        self.assertEqual(h["status"], "INVALID")
        self.assertEqual(h["reason"], "decision_time_required")
        self.assertEqual(h["event_count"], 0)

    def test_naive_decision_time_rejected(self):
        h = ca.event_history("ZZZ", events=[],
                             decision_time="2026-06-01T00:00:00")
        self.assertEqual(h["status"], "INVALID")
        self.assertEqual(h["reason"],
                         "decision_time_invalid_or_naive")

    def test_unknown_availability_withheld(self):
        evs = [_ev(available_at=None, announced_at=None,
                   evidence_id="ev-x")]
        h = ca.event_history("AAA", events=evs, decision_time=CUT)
        self.assertEqual(h["event_count"], 0)
        self.assertEqual(h["unknown_availability_excluded"], 1)

    def test_symbol_query_resolves_to_security_id(self):
        evs = [_ev(symbol="AAA", security_id="SEC-001")]
        h = ca.event_history("AAA", events=evs,
                             security_master={"AAA": "SEC-001"},
                             decision_time=CUT)
        self.assertEqual(h["event_count"], 1)

    def test_future_quarantined_event_is_excluded_from_pit_history(self):
        h = ca.event_history(
            "AAA", events=[_ev(available_at="2026-07-01T00:00:00Z",
                               security_id="SEC-OTHER")],
            decision_time=CUT)
        self.assertEqual(h["event_count"], 0)
        self.assertEqual(h["future_dated_excluded"], 1)

    def test_announcement_does_not_substitute_for_availability(self):
        ev = ca.normalize_event(_ev(available_at=None))
        self.assertIsNone(ev["available_at"])
        h = ca.event_history("AAA", events=[_ev(available_at=None)],
                             decision_time=CUT)
        self.assertEqual(h["unknown_availability_excluded"], 1)

    def test_no_events_empty_history(self):
        h = ca.event_history("ZZZ", events=[], decision_time=CUT)
        self.assertEqual(h["event_count"], 0)
        self.assertFalse(h["has_confirmed_effective_event"])


class EligibilityTests(unittest.TestCase):
    def test_unverified_approval_blocks(self):
        r = ca.adjustment_eligibility(
            _ev(approval_status="DECLARED_UNATTESTED"),
            decision_time=CUT, independently_reviewed=True,
            verified_store=["ev-1"])
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("approval_unverified", r["reason"])
        self.assertFalse(r["adjustment_applied"])
        self.assertFalse(r["raw_price_series_mutated"])

    def test_caller_attested_evidence_blocks(self):
        r = ca.adjustment_eligibility(
            _ev(), decision_time=CUT, independently_reviewed=True)
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("evidence_caller_attested", r["reason"])

    def test_missing_effective_date_blocks(self):
        r = ca.adjustment_eligibility(
            _ev(effective_date=None),
            decision_time=CUT, independently_reviewed=True,
            verified_store=["ev-1"])
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("effective_date_unknown", r["reason"])

    def test_bs_only_date_blocks(self):
        r = ca.adjustment_eligibility(
            _ev(ex_date=None, ex_date_bs="2080-04-09"),
            decision_time=CUT, independently_reviewed=True,
            verified_store=["ev-1"])
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("incomplete_or_unverified_event", r["reason"])

    def test_invalid_decision_time_blocks(self):
        r = ca.adjustment_eligibility(_ev(), decision_time="not-a-date")
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertEqual(r["reason"], "decision_time_invalid_or_naive")

    def test_incomplete_event_ineligible(self):
        r = ca.adjustment_eligibility(
            {"symbol": "AAA", "kind": "bonus"}, decision_time=CUT)
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertEqual(r["reason"], "incomplete_or_unverified_event")

    def test_full_evidence_still_requires_review(self):
        r = ca.adjustment_eligibility(
            _ev(), decision_time=CUT, independently_reviewed=False,
            verified_store=["ev-1"])
        self.assertFalse(r["eligible_for_adjustment_review"])
        self.assertIn("independent_review_required", r["reason"])


class RestrictionReportTests(unittest.TestCase):
    def test_no_clearance_is_restricted(self):
        r = ca.restriction_report("AAA", events=[_ev()],
                                  decision_time=CUT)
        self.assertTrue(r["ca_restricted"])
        self.assertEqual(r["clearance_status"], "NO_CLEARANCE_RECORD")
        self.assertEqual(r["price_basis"], "RAW_UNADJUSTED")

    def test_caller_asserted_clearance_rejected(self):
        r = ca.restriction_report(
            "AAA", events=[_ev()], decision_time=CUT,
            clearance={"record_tier": "VERIFIED_DISTRIBUTION_EVENT"})
        self.assertTrue(r["ca_restricted"])
        self.assertEqual(r["clearance_status"],
                         "CLEARANCE_NOT_VERIFIED_STORE")
        self.assertIn("clearance_not_from_verified_store",
                      r["restriction_reasons"])

    def test_verified_store_clearance_lifts_restriction(self):
        r = ca.restriction_report(
            "AAA", events=[_ev()], decision_time=CUT,
            clearance={"record_tier": "VERIFIED_DISTRIBUTION_EVENT",
                       "evidence_class": "verified_store"})
        self.assertFalse(r["ca_restricted"])
        self.assertEqual(r["restriction_reasons"], [])

    def test_partial_clearance_stays_restricted(self):
        r = ca.restriction_report(
            "AAA", events=[_ev()], decision_time=CUT,
            clearance={"record_tier": "PARTIALLY_CORROBORATED_EVENT",
                       "evidence_class": "verified_store"})
        self.assertTrue(r["ca_restricted"])


class CorrectionImpactTests(unittest.TestCase):
    SRC = "ab" * 32

    def _corr(self, **kw):
        base = {"symbol": "AAA", "trade_date": "2026-03-01",
                "field": "close", "original_value": "100",
                "proposed_value": "101", "replay_eligible": True,
                "source_sha256": self.SRC, "content_sha256": "cd" * 32}
        base.update(kw)
        return base

    def test_no_corrections_not_computable(self):
        r = ca.correction_impact(events=[_ev()], decision_time=CUT)
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["price_basis"], "RAW_UNADJUSTED")

    def test_missing_decision_time_not_computable(self):
        r = ca.correction_impact(corrections=[self._corr()])
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["reason"], "decision_time_required")

    def test_untrusted_caller_correction_rejected(self):
        r = ca.correction_impact(
            corrections=[{"id": "c1", "symbol": "AAA"}],
            events=[_ev()], decision_time=CUT)
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["reason"],
                         "inline_corrections_unbound_to_verified_ledger")
        self.assertEqual(r["corrections_rejected"], 1)

    def test_inline_values_never_authorize_correction_delta(self):
        for correction in (self._corr(), self._corr(symbol="BBB"),
                           self._corr(trade_date="2026-03-02")):
            r = ca.correction_impact(
                corrections=[correction],
                trusted_source_sha256=[self.SRC],
                events=[_ev()], symbol="AAA", session_date="2026-03-01",
                decision_time=CUT)
            self.assertEqual(r["status"], "NOT_COMPUTABLE")
            self.assertEqual(r["reason"],
                             "inline_corrections_unbound_to_verified_ledger")
            self.assertEqual(r["corrections_accepted"], 0)
            self.assertEqual(r["corrections_rejected"], 1)

    def test_inline_correction_cannot_hide_unresolved_ca_event(self):
        r = ca.correction_impact(
            corrections=[self._corr()],
            trusted_source_sha256=[self.SRC],
            events=[_ev(status="provisional", effective_date=None)],
            decision_time=CUT)
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["reason"],
                         "inline_corrections_unbound_to_verified_ledger")

    def test_ledger_path_loads_engine_records(self, tmp=None):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ledger.json"
            p.write_text(json.dumps({"requests": [
                {"symbol": "AAA", "trade_date": "2026-03-01",
                 "affected_field": "close", "original_value": "100",
                 "proposed_value": "101", "status": "PROPOSED",
                 "source_sha256": self.SRC,
                 "chronology_status": "session_verified",
                 "lifecycle_scope": "in_scope_2015plus",
                 "calendar_status": "VERIFIED_OPEN",
                 "ca_restriction": "none",
                 "price_basis": "raw",
                 "value_binding": "PRIMARY_VALUE_MATCH",
                 "replacement_verified": "VERIFIED_BYTES"}]}))
            r = ca.correction_impact(
                ledger_path=str(p), events=[_ev()],
                symbol="AAA", decision_time=CUT)
        self.assertIn(r["status"],
                      ("RESEARCH_ONLY", "NOT_COMPUTABLE"))
        self.assertEqual(r["price_basis"], "RAW_UNADJUSTED")
        self.assertFalse(r["adjustment_applied"])


class OrderingTests(unittest.TestCase):
    def test_available_before_announced_flagged(self):
        ev = ca.normalize_event(
            _ev(available_at="2026-01-01T00:00:00+00:00",
                announced_at="2026-01-15T00:00:00+00:00"))
        self.assertEqual(ev["ordering_violation"],
                         "available_before_announced")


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
