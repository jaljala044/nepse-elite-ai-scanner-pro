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
        # FIXED @8c0bb3fb: exact enum {in_scope_2015plus} replaces prefix.
        for bad, expect in (("pre_2015_reference", 0), ("out_of_scope", 0),
                            ("UNKNOWN", 0), ("in_scope_evil_suffix_check", 0),
                            ("in_scope_2015plus", 1)):
            out = self._load([good_row(lifecycle_eligibility=bad)])
            self.assertEqual(len(out["replay_eligible"]), expect, bad)

    def test_invalid_calendar_prefix_blocked(self):
        # FIXED @8c0bb3fb: exact enum {VERIFIED_OPEN}.
        for bad, expect in (("UNVERIFIED", 0), ("verified_open_lowercase", 0),
                            ("HOLIDAY", 0), ("VERIFIED_OPEN", 1),
                            ("VERIFIED_OPEN_EXTRA", 0)):
            out = self._load([good_row(calendar_status=bad)])
            self.assertEqual(len(out["replay_eligible"]), expect, bad)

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
        # FIXED @8c0bb3fb (QA-A3-01 CLOSED): replay_with_corrections now
        # revalidates every restriction dimension at the boundary via
        # _record_replay_ok — the forged record must NOT apply.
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
        self.assertEqual(res["bars_corrected"], 0)
        self.assertEqual(res["bars"][0]["close"], "100")

    def _eligible_rec(self, **over):
        # loader-issued record shape (all restriction dims populated)
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "100",
               "proposed_value": "101", "replay_eligible": True,
               "chronology_status": "session_verified",
               "calendar_status": "VERIFIED_OPEN",
               "lifecycle_eligibility": "in_scope_2015plus",
               "corporate_action_restrictions": "none_known",
               "price_basis": "raw",
               "value_binding": "PRIMARY_VALUE_MATCH",
               "replacement_verified": "VERIFIED_BYTES",
               "admission_status": "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
               "original_source_hash": "a" * 64,
               "replacement_source_hash": "b" * 64}
        rec.update(over)
        return rec

    def test_missing_flag_treated_ineligible(self):
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "100",
               "proposed_value": "101"}  # no replay_eligible flag
        res = ci.replay_with_corrections(self._bars(), [rec])
        self.assertEqual(res["bars_corrected"], 0)

    def test_value_mismatch_never_overwritten(self):
        rec = self._eligible_rec(original_value="999")
        res = ci.replay_with_corrections(self._bars(), [rec])
        self.assertEqual(res["bars"][0]["close"], "100")
        self.assertIn("TEST|2024-01-02|close", res["value_mismatches"])

    def test_conflicting_proposals_skipped(self):
        recs = [self._eligible_rec(proposed_value="101"),
                self._eligible_rec(proposed_value="102")]
        res = ci.replay_with_corrections(self._bars(), recs)
        self.assertEqual(res["bars_corrected"], 0)
        self.assertEqual(len(res["conflicting_cells_skipped"]), 1)


class TestKeySetEquivalence(unittest.TestCase):
    ART = "/tmp/a10_excluded21_keys.json"

    def setUp(self):
        # materialize A10 excluded-21 artifact from producer branch if absent
        import subprocess, hashlib as hl
        if not Path(self.ART).exists():
            src = ("/Users/mac/Desktop/Nepse Elite V3.01/master-p322-wt")
            r = subprocess.run(
                ["git", "-C", src, "show",
                 "origin/agent10/l5-production-consumer-qualification:"
                 "evidence/agent10_l5_excluded_21_keys_2026-12-03.json"],
                capture_output=True)
            if r.returncode == 0:
                Path(self.ART).write_bytes(r.stdout)
        self.art_sha = (hl.sha256(Path(self.ART).read_bytes()).hexdigest()
                        if Path(self.ART).exists() else None)

    def test_staged_keys_eq_review_ready_minus_excluded21(self):
        LED = ("/Users/mac/Desktop/Nepse Elite V3.01/md-a10-qa-wt/"
               "evidence/agent10_correction_request_ledger_v5_"
               "2026-12-03.csv")
        if not Path(LED).exists() or not self.art_sha:
            self.skipTest("A10 artifacts not present")
        out = ci.load_staged_corrections(LED, self.ART)
        self.assertEqual(out["status"], "OK")
        ks = set(out["key_set"])
        self.assertEqual(len(ks), 1397)
        rows = list(csv.DictReader(open(LED)))
        rr = {(r["symbol"], r["trade_date"], r["affected_field"])
              for r in rows if r["evidence_completeness"] == "REVIEW_READY"}
        self.assertEqual(len(rr), 1418)
        self.assertTrue(ks < rr)                 # strict subset
        self.assertEqual(len(rr - ks), 21)       # exactly excluded-21

    def test_staged_mode_digest_binding_enforced(self):
        LED = ("/Users/mac/Desktop/Nepse Elite V3.01/md-a10-qa-wt/"
               "evidence/agent10_correction_request_ledger_v5_"
               "2026-12-03.csv")
        if not Path(LED).exists() or not self.art_sha:
            self.skipTest("A10 artifacts not present")
        # QA-A3-05 FIXED @203717ff: substitute digests are impossible —
        # the kwarg no longer exists (TypeError); canonical digest is
        # hard-coded. Forged artifacts fail the pinned sha.
        with self.assertRaises(TypeError):
            ci.load_staged_corrections(
                LED, self.ART, expected_excluded_sha256="0" * 64)
        # forged empty exclusion artifact -> pinned-sha mismatch
        import json as _json
        forged = self.tmp_forge = Path(tempfile.mkstemp(
            suffix=".json")[1])
        forged.write_text(_json.dumps({"count": 0, "keys": []}))
        bad = ci.load_staged_corrections(LED, str(forged))
        self.assertEqual(bad["status"], "BLOCKED")
        self.assertIn("sha256_mismatch", bad["reason"])
        missing = ci.load_staged_corrections(LED, "/nonexistent/keys.json")
        self.assertEqual(missing["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
