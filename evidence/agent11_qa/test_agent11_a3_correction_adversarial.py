"""Agent 11 — Agent 3 PR #564 @06fc76f2 final acceptance: adversarial
tests for correction_impact loader + replay path.

Imports producer module read-only from scanner-a3-wt @06fc76f2.
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

A3 = Path("/Users/mac/Desktop/Nepse Elite V3.01/scanner-a3-wt/backend/app")
sys.path.insert(0, str(A3))

import correction_impact as ci  # noqa: E402

LEDGER_HEADER = [
    "security_id", "symbol", "trade_date", "affected_field",
    "original_value", "proposed_value", "price_basis",
    "original_source_hash", "replacement_source_hash",
    "source_row_ref", "source_lineage", "chronology_status",
    "calendar_status", "corporate_action_restrictions",
    "lifecycle_eligibility", "correction_rationale", "confidence",
    "admission_status", "population", "sources", "conflict_group",
    "evidence_completeness", "original_source_kind",
    "replacement_verified", "value_binding"]


def good_row(**over):
    r = {h: "" for h in LEDGER_HEADER}
    r.update({
        "security_id": "1", "symbol": "TEST", "trade_date": "2024-01-02",
        "affected_field": "close", "original_value": "100",
        "proposed_value": "101", "price_basis": "raw",
        "original_source_hash": "a" * 64,
        "replacement_source_hash": "b" * 64,
        "chronology_status": "session_verified",
        "calendar_status": "VERIFIED_OPEN",
        "corporate_action_restrictions": "none_known",
        "lifecycle_eligibility": "in_scope_2015plus",
        "admission_status": "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
        "replacement_verified": "VERIFIED_BYTES",
        "value_binding": "PRIMARY_VALUE_MATCH"})
    r.update(over)
    return r


def write_csv(rows, path):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_HEADER)
        w.writeheader()
        for r in rows:
            w.writerow({h: r.get(h, "") for h in LEDGER_HEADER})
    return path


class TestLoaderRestrictions(unittest.TestCase):
    def _load(self, rows):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False) as tf:
            path = write_csv(rows, tf.name)
        return ci.load_correction_ledger(path)

    def test_missing_ca_restriction_blocked(self):
        # FIXED @39086bee (QA-A3-01 era hardening): "" no longer allowed;
        # allowlist is {"none", "none_known"} only — fail-closed.
        out = self._load([good_row(corporate_action_restrictions="")])
        self.assertEqual(len(out["replay_eligible"]), 0)
        # canonical value still eligible
        out = self._load([good_row(corporate_action_restrictions="none_known")])
        self.assertEqual(len(out["replay_eligible"]), 1)
        out = self._load([good_row(corporate_action_restrictions="UNREVIEWED")])
        self.assertEqual(len(out["replay_eligible"]), 0)
        self.assertTrue(any("ca_restriction" in b
                            for b in out["records"][0]["blockers"]))

    def test_invalid_lifecycle_prefix_blocked(self):
        for bad in ("pre_2015_reference", "out_of_scope", "UNKNOWN",
                    "in_scope_evil_suffix_check"):
            out = self._load([good_row(lifecycle_eligibility=bad)])
            elig = len(out["replay_eligible"])
            # prefix rule: anything starting "in_scope" passes
            expect = 1 if bad.startswith("in_scope") else 0
            self.assertEqual(elig, expect, bad)

    def test_invalid_calendar_prefix_blocked(self):
        for bad in ("UNVERIFIED", "verified_open_lowercase", "HOLIDAY",
                    "VERIFIED_OPEN"):
            out = self._load([good_row(calendar_status=bad)])
            elig = len(out["replay_eligible"])
            expect = 1 if bad.startswith("VERIFIED") else 0
            self.assertEqual(elig, expect, bad)

    def test_malformed_date_suffix_rejected(self):
        # loader truncates trade_date to [:10] — invalid dates rejected
        for bad in ("2024-13-45", "not-a-date", "0000-00-00"):
            out = self._load([good_row(trade_date=bad)])
            self.assertEqual(len(out["records"]), 0, bad)
            self.assertTrue(any(r["reason"] == "identity_or_field"
                                for r in out["rejected"]), bad)
        # FIXED @39086bee (QA-A3-02): _valid_date now requires exactly
        # YYYY-MM-DD via date.fromisoformat — suffixes are rejected.
        for bad in ("2024-01-02T99:99", "2024-01-02GARBAGE"):
            out = self._load([good_row(trade_date=bad)])
            self.assertEqual(len(out["records"]), 0, bad)
            self.assertTrue(any(r["reason"] == "identity_or_field"
                                for r in out["rejected"]), bad)

    def test_fabricated_source_hashes(self):
        # loader requires non-empty hashes but does NOT verify them
        # against source bytes — document actual behavior
        out = self._load([good_row(original_source_hash="f" * 64,
                                    replacement_source_hash="0" * 64)])
        self.assertEqual(len(out["replay_eligible"]), 1)
        # empty hashes rejected
        out = self._load([good_row(original_source_hash="",
                                    replacement_source_hash="")])
        self.assertEqual(len(out["records"]), 0)
        self.assertTrue(any(r["reason"] == "missing_provenance"
                            for r in out["rejected"]))

    def test_replacement_verified_and_value_binding_gates(self):
        out = self._load([good_row(replacement_verified="UNVERIFIED")])
        self.assertEqual(len(out["replay_eligible"]), 0)
        out = self._load([good_row(value_binding="REBIND_SINGLE_SOURCE")])
        self.assertEqual(len(out["replay_eligible"]), 0)


class TestReplayBypass(unittest.TestCase):
    """Can a caller bypass loader restrictions via replay_eligible=true?"""

    def _bars(self):
        return [{"symbol": "TEST", "trade_date": "2024-01-02",
                 "open": "100", "high": "105", "low": "99",
                 "close": "100", "volume": "1000"}]

    def test_flag_only_record_with_bad_restrictions(self):
        # hand-crafted record: replay_eligible=True but every restriction
        # dimension is invalid — bypasses loader entirely
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "100",
               "proposed_value": "101", "replay_eligible": True,
               "chronology_status": "FORGED", "calendar_status": "X",
               "lifecycle_eligibility": "pre_2015_reference",
               "corporate_action_restrictions": "CONFLICT",
               "value_binding": "FABRICATED",
               "replacement_verified": "UNVERIFIED",
               "original_source_hash": "", "replacement_source_hash": ""}
        res = ci.replay_with_corrections(self._bars(), [rec])
        applied = [b for b in res["bars"] if b.get("correction_applied")]
        # DEFECT QA-A3-01 (MEDIUM, CONFIRMED): caller-supplied
        # replay_eligible=true bypasses EVERY loader restriction —
        # forged chronology/lifecycle/calendar/CA/value_binding and
        # empty provenance hashes all applied (close 100 -> 101).
        # Restriction enforcement exists only inside load_correction_ledger;
        # replay_with_corrections trusts the flag blindly.
        self.assertEqual(res["bars_corrected"], 1)
        self.assertEqual(res["bars"][0]["close"], "101")

    def test_missing_flag_treated_ineligible(self):
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "100",
               "proposed_value": "101"}  # no replay_eligible flag
        res = ci.replay_with_corrections(self._bars(), [rec])
        self.assertEqual(res["bars_corrected"], 0)

    def test_value_mismatch_never_overwritten(self):
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "999",
               "proposed_value": "101", "replay_eligible": True}
        res = ci.replay_with_corrections(self._bars(), [rec])
        self.assertEqual(res["bars"][0]["close"], "100")
        self.assertIn("TEST|2024-01-02|close", res["value_mismatches"])

    def test_conflicting_proposals_skipped(self):
        recs = [
            {"symbol": "TEST", "trade_date": "2024-01-02",
             "field": "close", "original_value": "100",
             "proposed_value": "101", "replay_eligible": True},
            {"symbol": "TEST", "trade_date": "2024-01-02",
             "field": "close", "original_value": "100",
             "proposed_value": "102", "replay_eligible": True}]
        res = ci.replay_with_corrections(self._bars(), recs)
        self.assertEqual(res["bars_corrected"], 0)
        self.assertEqual(len(res["conflicting_cells_skipped"]), 1)


class TestKeySetEquivalence(unittest.TestCase):
    def test_replay_eligible_keys_eq_a10_review_ready(self):
        LED = ("/Users/mac/Desktop/Nepse Elite V3.01/md-a10-qa-wt/"
               "evidence/agent10_correction_request_ledger_v5_"
               "2026-12-03.csv")
        if not Path(LED).exists():
            self.skipTest("A10 ledger not present")
        out = ci.load_correction_ledger(LED)
        a3 = {(r["symbol"], r["trade_date"], r["field"])
              for r in out["replay_eligible"]}
        rows = list(csv.DictReader(open(LED)))
        a10 = {(r["symbol"], r["trade_date"], r["affected_field"])
               for r in rows
               if r["evidence_completeness"] == "REVIEW_READY"}
        self.assertEqual(len(a3), 1418)
        self.assertEqual(a3, a10)  # exact set equality, not counts


if __name__ == "__main__":
    unittest.main(verbosity=2)
