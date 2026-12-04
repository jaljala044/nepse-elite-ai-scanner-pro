"""T14 — correction impact research-replay tests."""
import csv
import hashlib
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import correction_impact as ci  # noqa: E402

ROW = {"security_id": "1", "symbol": "AAA", "trade_date": "2026-01-05",
       "affected_field": "open", "original_value": "100",
       "proposed_value": "98", "price_basis": "raw",
       "chronology_status": "session_verified",
       "calendar_status": "VERIFIED_OPEN",
       "corporate_action_restrictions": "none_known",
       "lifecycle_eligibility": "in_scope_2015plus",
       "replacement_verified": "VERIFIED_BYTES",
       "value_binding": "PRIMARY_VALUE_MATCH",
       "population": "open_field_repair_archive",
       "admission_status":
           "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
       "correction_rationale": "test", "original_source_hash": "a",
       "replacement_source_hash": "b"}
REC = {"admission_status":
           "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
       "chronology_status": "session_verified",
       "calendar_status": "VERIFIED_OPEN",
       "lifecycle_eligibility": "in_scope_2015plus",
       "corporate_action_restrictions": "none_known",
       "price_basis": "raw",
       "value_binding": "PRIMARY_VALUE_MATCH",
       "replacement_verified": "VERIFIED_BYTES",
       "original_source_hash": "a" * 64,
       "replacement_source_hash": "b" * 64,
       "replay_eligible": True}


def _rec(**over):
    r = {"symbol": "AAA", "trade_date": "2026-01-05",
         "field": "open", "original_value": "100",
         "proposed_value": "98"}
    r.update(REC)
    r.update(over)
    return r


def _staged(**over):
    """Record stamped exactly as load_staged_corrections emits:
    staged_member flag + per-record membership row sha256."""
    r = _rec(**over)
    r["staged_member"] = True
    row = [r["symbol"], r["trade_date"], r["field"],
           str(Decimal(r["original_value"])),
           str(Decimal(r["proposed_value"]))]
    r["membership_row_sha256"] = hashlib.sha256(
        json.dumps(row, separators=(",", ":")).encode()).hexdigest()
    return r



class TestCorrectionImpact(unittest.TestCase):

    def _write(self, rows, suffix=".csv"):
        t = tempfile.NamedTemporaryFile(
            "w", suffix=suffix, delete=False, newline="")
        if suffix == ".csv":
            w = csv.DictWriter(t, fieldnames=list(ROW))
            w.writeheader()
            for r in rows:
                w.writerow(r)
        else:
            json.dump({"requests": rows}, t)
        t.close()
        return t.name

    def test_load_and_summary(self):
        path = self._write([ROW])
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["summary"]["accepted_proposals"], 1)
        self.assertEqual(out["summary"]["admitted_records"], 0)
        imp = ci.impact_summary(out["records"])
        self.assertEqual(imp["distinct_cells"], 1)
        d = imp["deltas"][0]
        self.assertEqual(d["original_value"], "100")
        self.assertEqual(d["proposed_value"], "98")
        # independent: |98-100|=2, pct=-2%
        self.assertEqual(d["abs_delta"], "2")
        self.assertEqual(d["pct_delta"], "-2")

    def test_non_proposed_status_rejected(self):
        bad = dict(ROW, admission_status="ADMITTED")
        path = self._write([bad])
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["records"], [])
        self.assertEqual(out["rejected"][0]["reason"],
                         "admission_status:ADMITTED")

    def test_unreadable_ledger_fails_closed(self):
        out = ci.load_correction_ledger("/nonexistent/x.csv")
        self.assertEqual(out["records"], [])
        self.assertIn("ledger_unreadable", out["rejected"][0]["reason"])

    def test_replay_corrections_research_only(self):
        bars = [{"symbol": "AAA", "date": "2026-01-05", "open": "100",
                 "close": "105"},
                {"symbol": "BBB", "date": "2026-01-05", "open": "50"}]
        rep = ci.replay_with_corrections(bars, [
            _rec(field="open", proposed_value="98")])
        self.assertEqual(rep["bars_corrected"], 1)
        # original untouched
        self.assertEqual(bars[0]["open"], "100")
        self.assertEqual(rep["bars"][0]["open"], "98")
        self.assertTrue(rep["bars"][0]["correction_applied"])
        self.assertEqual(rep["bars"][1]["open"], "50")
        self.assertEqual(rep["admitted_records"], 0)

    def test_conflicting_proposals_not_applied(self):
        recs = [_rec(field="open", proposed_value="98"),
                _rec(field="open", proposed_value="99")]
        rep = ci.replay_with_corrections(
            [{"symbol": "AAA", "date": "2026-01-05",
              "open": "100"}], recs)
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(len(rep["conflicting_cells_skipped"]), 1)
        self.assertEqual(rep["bars"][0]["open"], "100")

    def test_json_ledger_format(self):
        path = self._write([ROW], suffix=".json")
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["summary"]["accepted_proposals"], 1)


if __name__ == "__main__":
    unittest.main()


def _write_rows(rows, suffix=".csv"):
    t = tempfile.NamedTemporaryFile("w", suffix=suffix,
                                    delete=False, newline="")
    if suffix == ".csv":
        w = csv.DictWriter(t, fieldnames=list(ROW))
        w.writeheader()
        for r in rows:
            w.writerow(r)
    else:
        json.dump({"requests": rows}, t)
    t.close()
    return t.name


class TestF01ReconciliationLevel5(unittest.TestCase):
    """F01 — PROPOSED status alone cannot bypass field validation."""

    def test_turnover_field_inventory_only_not_replayable(self):
        # turnover is not a canonical OHLCV field — a valid PROPOSED
        # turnover row stays inventory-visible but is never replayable
        row = dict(ROW, affected_field="turnover",
                   original_value="700000", proposed_value="758090")
        path = _write_rows([row])
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["summary"]["accepted_proposals"], 1)
        self.assertEqual(out["summary"]["replay_eligible"], 0)
        self.assertEqual(out["summary"]["inventory_only"], 1)
        self.assertFalse(out["records"][0]["replay_eligible"])
        self.assertTrue(any("field_not_replayable" in b
                            for b in out["records"][0]["blockers"]))

    def test_empty_original_value_rejected(self):
        row = dict(ROW, original_value="")
        path = _write_rows([row])
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["records"], [])


class TestAcceptanceDefectsLevel5(unittest.TestCase):
    """Acceptance-defect patch: restrictions, provenance, matching,
    geometry."""

    def _load(self, **over):
        row = dict(ROW, **over)
        return ci.load_correction_ledger(_write_rows([row]))

    # item 3 — disposition / scope / binding / basis restrictions
    def test_pre_2015_scope_inventory_only(self):
        out = self._load(lifecycle_eligibility="pre_2015_reference",
                         chronology_status="pre_2015_reference")
        self.assertEqual(out["summary"]["replay_eligible"], 0)
        self.assertEqual(out["summary"]["inventory_only"], 1)

    def test_ca_restriction_blocks_replay(self):
        out = self._load(corporate_action_restrictions="window_conflict")
        self.assertEqual(out["summary"]["replay_eligible"], 0)

    def test_rebind_value_binding_inventory_only(self):
        out = self._load(value_binding="REBIND_SINGLE_SOURCE")
        self.assertEqual(out["summary"]["replay_eligible"], 0)
        self.assertEqual(out["summary"]["inventory_only"], 1)

    def test_unverified_replacement_inventory_only(self):
        out = self._load(replacement_verified="UNVERIFIED")
        self.assertEqual(out["summary"]["replay_eligible"], 0)

    def test_unknown_price_basis_inventory_only(self):
        out = self._load(price_basis="adjusted_unknown")
        self.assertEqual(out["summary"]["replay_eligible"], 0)

    def test_unverified_calendar_inventory_only(self):
        out = self._load(calendar_status="UNVERIFIED_OPEN")
        self.assertEqual(out["summary"]["replay_eligible"], 0)

    # item 6 — invalid dates, missing provenance, bad values
    def test_invalid_date_rejected(self):
        for bad in ("2026-13-40", "not-a-date", "2026-1-5x"):
            out = self._load(trade_date=bad)
            self.assertEqual(out["records"], [], bad)
            self.assertTrue(out["rejected"], bad)

    def test_missing_source_hash_rejected(self):
        out = self._load(original_source_hash="")
        self.assertEqual(out["records"], [])
        self.assertEqual(out["rejected"][0]["reason"],
                         "missing_provenance")
        out = self._load(replacement_source_hash=None)
        self.assertEqual(out["records"], [])

    def test_negative_proposed_price_rejected(self):
        out = self._load(proposed_value="-5")
        self.assertEqual(out["records"], [])
        self.assertEqual(out["rejected"][0]["reason"],
                         "incompatible_proposed_value")

    def test_negative_proposed_volume_rejected(self):
        out = self._load(affected_field="volume",
                         original_value="1000",
                         proposed_value="-1")
        self.assertEqual(out["records"], [])

    # item 4 — existing bar value must match original_value
    def test_bar_value_mismatch_not_replaced(self):
        rec = _rec(field="open", proposed_value="98")
        rep = ci.replay_with_corrections(
            [{"symbol": "AAA", "date": "2026-01-05",
              "open": "105"}], [rec])
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "105")
        self.assertEqual(rep["value_mismatches"],
                         ["AAA|2026-01-05|open"])

    # item 5 — resulting OHLC geometry / volume validation
    def test_geometry_violation_reverts_all_fields(self):
        # close proposed below low -> geometry violation -> revert
        recs = [_rec(field="close", original_value="250",
                     proposed_value="50"),
                _rec(field="open", original_value="100",
                     proposed_value="110")]
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100",
               "high": "300", "low": "90", "close": "250"}
        rep = ci.replay_with_corrections([bar], recs)
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")
        self.assertEqual(rep["bars"][0]["close"], "250")
        self.assertNotIn("correction_applied", rep["bars"][0])
        self.assertTrue(rep["bars_rejected_invalid_geometry"])

    def test_negative_volume_correction_rejected_at_replay(self):
        # negative proposed volume fails replay-boundary
        # revalidation (incompatible value) before any bar mutation
        rec = _rec(field="volume", original_value="1000",
                   proposed_value="-5")
        rep = ci.replay_with_corrections(
            [{"symbol": "AAA", "date": "2026-01-05",
              "volume": "1000"}], [rec])
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["volume"], "1000")
        self.assertNotIn("correction_applied", rep["bars"][0])

    # inventory-only records must never reach replay even if forced
    def test_inventory_only_record_not_applied(self):
        rec = _rec(field="open", proposed_value="98",
                   replay_eligible=False)
        rep = ci.replay_with_corrections(
            [{"symbol": "AAA", "date": "2026-01-05",
              "open": "100"}], [rec])
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")

    def test_json_root_array_supported(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as t:
            json.dump([ROW], t)
            path = t.name
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["summary"]["total_rows"], 1)
        self.assertEqual(out["summary"]["accepted_proposals"], 1)

    def test_date_with_valid_prefix_and_suffix_rejected(self):
        out = self._load(trade_date="2026-01-05garbage")
        self.assertEqual(out["records"], [])
        self.assertEqual(out["rejected"][0]["reason"], "identity_or_field")
    def test_compact_date_rejected(self):
        out = self._load(trade_date="20260105")
        self.assertEqual(out["records"], [])
        self.assertEqual(out["rejected"][0]["reason"], "identity_or_field")

    def test_replay_does_not_truncate_malformed_bar_date(self):
        rec = _rec(field="close", proposed_value="98")
        bar = {"symbol": "AAA", "date": "2026-01-05garbage",
               "open": "100", "high": "110", "low": "90",
               "close": "100", "volume": "10"}
        rep = ci.replay_with_corrections([bar], [rec])
        self.assertEqual(rep["bars"][0]["close"], "100")
        self.assertNotIn("correction_applied", rep["bars"][0])

class TestExcluded21Separation(unittest.TestCase):
    """Agent-10 excluded invalid-geometry keys: 1,397 staged
    corrections stay separate from 21 invalid-geometry experiments."""

    def _excluded_fixture(self):
        doc = {"count": 2, "keys": [
            {"symbol": "AHPC", "trade_date": "2015-12-06",
             "affected_field": "close",
             "disposition": "REJECT_INVALID_GEOMETRY"},
            {"symbol": "MERO", "trade_date": "2017-04-27",
             "affected_field": "open",
             "disposition": "REJECT_INVALID_GEOMETRY"}]}
        return _write_rows([doc], suffix=".json") \
            if False else self._write_json(doc)

    def _write_json(self, doc):
        t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False)
        json.dump(doc, t)
        t.close()
        return t.name

    def test_excluded_cells_demoted_to_inventory(self):
        # QA-A3-05: exclusion artifacts are verified against the
        # canonical Agent-10 digest — fixture substitutes are
        # rejected, so demotion is verified against the REAL v5
        # ledger + excluded-21 artifact (env-gated; skipped absent).
        import os
        led = os.environ.get("AGENT10_LEDGER_V5")
        excl = os.environ.get("AGENT10_EXCLUDED21")
        if not (led and excl and Path(led).exists()
                and Path(excl).exists()):
            self.skipTest("agent10 artifacts not present")
        out = ci.load_correction_ledger(
            led, excluded_keys_path=excl)
        self.assertEqual(out["summary"]["replay_eligible"], 1397)
        self.assertEqual(out["summary"]["excluded_invalid_geometry"],
                         21)
        bad = [r for r in out["records"]
               if "agent10_excluded_invalid_geometry_experiment"
               in r["blockers"]]
        self.assertEqual(len(bad), 21)
        for r in bad:
            self.assertFalse(r["replay_eligible"])

    def test_unreadable_excluded_keys_surfaced(self):
        out = ci.load_correction_ledger(
            _write_rows([ROW]),
            excluded_keys_path="/nonexistent/keys.json")
        self.assertIsNotNone(out["excluded_keys_error"])
        # fail closed: unverifiable exclusion evidence makes every
        # record ineligible — the invalid-geometry population cannot
        # be silently separated
        self.assertEqual(out["summary"]["replay_eligible"], 0)
        self.assertTrue(all(
            "excluded_keys_unverified" in r["blockers"]
            for r in out["records"]))

    def test_explicit_ca_restriction_required(self):
        # missing corporate_action_restrictions -> blocker (explicit
        # CA restriction evidence is mandatory for replay)
        row = dict(ROW)
        row.pop("corporate_action_restrictions", None)
        out = ci.load_correction_ledger(_write_rows([row]))
        self.assertEqual(out["summary"]["replay_eligible"], 0)
        self.assertEqual(out["summary"]["inventory_only"], 1)


class TestStagedOnlyMode(unittest.TestCase):
    """Hash-bound exclusion artifact required for staged replay."""

    def _excl(self):
        doc = {"count": 1, "keys": [
            {"symbol": "AHPC", "trade_date": "2015-12-06",
             "affected_field": "close",
             "disposition": "REJECT_INVALID_GEOMETRY"}]}
        t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False)
        json.dump(doc, t)
        t.close()
        return t.name

    def _excl_json(self, doc):
        t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False)
        json.dump(doc, t)
        t.close()
        return t.name

    def test_missing_exclusion_artifact_blocks(self):
        out = ci.load_staged_corrections(
            _write_rows([ROW]), excluded_keys_path=None)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertEqual(out["records"], [])

    def test_malformed_exclusion_artifact_blocks(self):
        t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False)
        t.write("{bad json")
        t.close()
        out = ci.load_staged_corrections(
            _write_rows([ROW]), excluded_keys_path=t.name)
        self.assertEqual(out["status"], "BLOCKED")

    def test_substituted_exclusion_artifact_blocks(self):
        # QA-A3-05: canonical digest is hard-coded — ANY artifact
        # whose bytes are not the Agent-10 excluded-21 file is
        # rejected, regardless of what the caller might claim.
        p = self._excl()
        out = ci.load_staged_corrections(
            _write_rows([ROW]), excluded_keys_path=p)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("sha256_mismatch", out["reason"])

    def test_forged_empty_exclusions_blocked(self):
        # QA-A3-05 regression: an empty-but-wellformed exclusion
        # artifact must not satisfy staged mode.
        p = self._excl_json({"count": 0, "keys": []})
        out = ci.load_staged_corrections(
            _write_rows([ROW]), excluded_keys_path=p)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("sha256_mismatch", out["reason"])

    def test_caller_cannot_substitute_digest(self):
        # QA-A3-05: the digest parameter no longer exists — a caller
        # attempting to inject one gets TypeError, not a bypass.
        p = self._excl()
        with self.assertRaises(TypeError):
            ci.load_staged_corrections(
                _write_rows([ROW]), excluded_keys_path=p,
                expected_excluded_sha256="0" * 64)
        with self.assertRaises(TypeError):
            ci.load_correction_ledger(
                _write_rows([ROW]), excluded_keys_path=p,
                expected_excluded_sha256="0" * 64)

    def test_staged_key_set_equals_owner_package_1397(self):
        # exact equality with Agent-10's 1,397 staged keys — real
        # canonical artifacts via env (skipped when absent). Only
        # the real excluded-21 bytes (canonical sha256) can satisfy
        # staged mode; substitutes are blocked above.
        import os
        led = os.environ.get("AGENT10_LEDGER_V5")
        excl = os.environ.get("AGENT10_EXCLUDED21")
        pkg = os.environ.get("AGENT10_OWNER_PACKAGE")
        sha = os.environ.get(
            "AGENT10_EXCLUDED21_SHA256",
            "84375d9ecb4c41539d431e37d02fa804564b6a17fd91610d6d643"
            "fe919a2430a")
        if not all([led, excl, pkg]) or \
                not all(Path(x).exists() for x in (led, excl, pkg)):
            self.skipTest("agent10 artifacts not present")
        out = ci.load_staged_corrections(
            led, excluded_keys_path=excl)
        self.assertEqual(out["status"], "OK")
        staged = out["key_set"]
        pkg_keys = set()
        with open(pkg, newline="") as f:
            for r in csv.DictReader(f):
                pkg_keys.add((r["symbol"].strip().upper(),
                              r["trade_date"].strip()[:10],
                              r["affected_field"].strip().lower()))
        self.assertEqual(len(staged), 1397)
        self.assertEqual(len(pkg_keys), 1397)
        self.assertEqual(staged, pkg_keys)


class TestFinalTrustBoundary(unittest.TestCase):
    """Final trust-boundary closure: mandatory digest, strict
    exclusion schema, staged-population replay binding."""

    def _excl_json(self, doc):
        t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False)
        json.dump(doc, t)
        t.close()
        return t.name

    def _key(self, **over):
        k = {"symbol": "AHPC", "trade_date": "2015-12-06",
             "affected_field": "close",
             "disposition": "REJECT_INVALID_GEOMETRY"}
        k.update(over)
        return k

    def test_exclusion_count_mismatch_rejected(self):
        p = self._excl_json({"count": 5, "keys": [self._key()]})
        keys, err = ci.load_excluded_geometry_keys(p)
        self.assertEqual(keys, set())
        self.assertIn("count_mismatch", err)

    def test_exclusion_duplicate_keys_rejected(self):
        p = self._excl_json({"count": 2,
                             "keys": [self._key(), self._key()]})
        keys, err = ci.load_excluded_geometry_keys(p)
        self.assertEqual(keys, set())
        self.assertIn("duplicate", err)

    def test_exclusion_bad_disposition_rejected(self):
        p = self._excl_json({"count": 1, "keys": [
            self._key(disposition="MAYBE_BAD") ]})
        keys, err = ci.load_excluded_geometry_keys(p)
        self.assertEqual(keys, set())
        self.assertIn("malformed", err)

    def test_staged_mode_rejects_noncanonical_artifact(self):
        p = self._excl_json({"count": 1, "keys": [self._key()]})
        out = ci.load_staged_corrections(
            _write_rows([ROW]), excluded_keys_path=p)
        # canonical digest is mandatory and hard-coded; fixture
        # artifact sha mismatches -> BLOCKED
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("sha256_mismatch", out["reason"])

    def test_replay_outside_staged_population_skipped(self):
        # strict staged semantics: a staged_key_set bound to a
        # SUBSET of the canonical membership fails closed — staged
        # replay requires the complete verified 1,397-record set
        inside = _staged(symbol="AAA", trade_date="2026-01-05",
                         field="open")
        bars = [{"symbol": "AAA", "date": "2026-01-05",
                 "open": "100"}]
        staged = {("AAA", "2026-01-05", "open")}
        rep = ci.replay_with_corrections(bars, [inside],
                                         staged_key_set=staged)
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")

    def test_replay_without_staged_set_unrestricted_by_population(self):
        # staged_key_set=None preserves prior behaviour for
        # non-staged research replay (records still fully revalidated)
        rep = ci.replay_with_corrections(
            [{"symbol": "AAA", "date": "2026-01-05", "open": "100"}],
            [_rec()])
        self.assertEqual(rep["bars_corrected"], 1)


class TestStagedMembershipDigestBinding(unittest.TestCase):
    """Final handoff: staged membership bound to trusted digest;
    staged replay cannot omit its verified membership restriction."""

    def test_staged_records_carry_member_marker(self):
        import os
        led = os.environ.get("AGENT10_LEDGER_V5")
        excl = os.environ.get("AGENT10_EXCLUDED21")
        if not (led and excl and Path(led).exists()
                and Path(excl).exists()):
            self.skipTest("agent10 artifacts not present")
        out = ci.load_staged_corrections(led, excluded_keys_path=excl)
        self.assertEqual(out["status"], "OK")
        self.assertTrue(all(r.get("staged_member") is True
                            for r in out["records"]))

    def test_staged_member_cannot_replay_without_key_set(self):
        rec = _staged()
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100"}
        rep = ci.replay_with_corrections([bar], [rec])
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")

    def test_staged_member_outside_key_set_skipped(self):
        rec = _staged()
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100"}
        rep = ci.replay_with_corrections(
            [bar], [rec], staged_key_set={
                ("AAA", "2026-01-05", "close")})
        self.assertEqual(rep["bars_corrected"], 0)

    def test_staged_member_inside_key_set_applies(self):
        # full canonical membership required — verified end-to-end
        # against real Agent-10 artifacts (env-gated)
        import os
        led = os.environ.get("AGENT10_LEDGER_V5")
        excl = os.environ.get("AGENT10_EXCLUDED21")
        if not (led and excl and Path(led).exists()
                and Path(excl).exists()):
            self.skipTest("agent10 artifacts not present")
        out = ci.load_staged_corrections(led,
                                         excluded_keys_path=excl)
        self.assertEqual(out["status"], "OK")
        # fabricate a bar matching the first staged cell: existing
        # value must equal the ledger original_value
        r = out["records"][0]
        bar = {"symbol": r["symbol"], "date": r["trade_date"],
               r["field"]: r["original_value"]}
        rep = ci.replay_with_corrections(
            [bar], out["records"], staged_key_set=out["key_set"])
        self.assertEqual(rep["bars_corrected"], 1)
        self.assertEqual(rep["bars"][0][r["field"]],
                         r["proposed_value"])

    def test_nonmember_still_restricted_by_key_set(self):
        # unmarked records keep prior semantics: a provided key set
        # still bounds them; None leaves them unrestricted
        rec = _rec()
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100"}
        rep = ci.replay_with_corrections(
            [bar], [rec], staged_key_set=set())
        self.assertEqual(rep["bars_corrected"], 0)
        rep2 = ci.replay_with_corrections([bar], [rec])
        self.assertEqual(rep2["bars_corrected"], 1)
