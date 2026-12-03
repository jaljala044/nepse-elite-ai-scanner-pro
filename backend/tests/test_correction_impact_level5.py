"""T14 — correction impact research-replay tests."""
import csv
import json
import sys
import tempfile
import unittest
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
            {"symbol": "AAA", "trade_date": "2026-01-05",
             "field": "open", "original_value": "100",
             "proposed_value": "98", "replay_eligible": True,
             "admission_status":
                 "PROPOSED_REPAIR_PENDING_RELEASE_GATE"}])
        self.assertEqual(rep["bars_corrected"], 1)
        # original untouched
        self.assertEqual(bars[0]["open"], "100")
        self.assertEqual(rep["bars"][0]["open"], "98")
        self.assertTrue(rep["bars"][0]["correction_applied"])
        self.assertEqual(rep["bars"][1]["open"], "50")
        self.assertEqual(rep["admitted_records"], 0)

    def test_conflicting_proposals_not_applied(self):
        recs = [
            {"symbol": "AAA", "trade_date": "2026-01-05",
             "field": "open", "original_value": "100",
             "proposed_value": "98", "replay_eligible": True,
             "admission_status":
                 "PROPOSED_REPAIR_PENDING_RELEASE_GATE"},
            {"symbol": "AAA", "trade_date": "2026-01-05",
             "field": "open", "original_value": "100",
             "proposed_value": "99", "replay_eligible": True,
             "admission_status":
                 "PROPOSED_REPAIR_PENDING_RELEASE_GATE"}]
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
        rec = {"symbol": "AAA", "trade_date": "2026-01-05",
               "field": "open", "original_value": "100",
               "proposed_value": "98", "replay_eligible": True}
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
        recs = [
            {"symbol": "AAA", "trade_date": "2026-01-05",
             "field": "close", "original_value": "250",
             "proposed_value": "50", "replay_eligible": True},
            {"symbol": "AAA", "trade_date": "2026-01-05",
             "field": "open", "original_value": "100",
             "proposed_value": "110", "replay_eligible": True}]
        bar = {"symbol": "AAA", "date": "2026-01-05", "open": "100",
               "high": "300", "low": "90", "close": "250"}
        rep = ci.replay_with_corrections([bar], recs)
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertEqual(rep["bars"][0]["open"], "100")
        self.assertEqual(rep["bars"][0]["close"], "250")
        self.assertNotIn("correction_applied", rep["bars"][0])
        self.assertTrue(rep["bars_rejected_invalid_geometry"])

    def test_negative_volume_correction_rejected_at_replay(self):
        rec = {"symbol": "AAA", "trade_date": "2026-01-05",
               "field": "volume", "original_value": "1000",
               "proposed_value": "-5", "replay_eligible": True}
        rep = ci.replay_with_corrections(
            [{"symbol": "AAA", "date": "2026-01-05",
              "volume": "1000"}], [rec])
        self.assertEqual(rep["bars_corrected"], 0)
        self.assertTrue(rep["bars_rejected_invalid_geometry"])

    # inventory-only records must never reach replay even if forced
    def test_inventory_only_record_not_applied(self):
        rec = {"symbol": "AAA", "trade_date": "2026-01-05",
               "field": "open", "original_value": "100",
               "proposed_value": "98", "replay_eligible": False}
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
        rec = {"symbol": "AAA", "trade_date": "2026-01-05",
               "field": "close", "original_value": "100",
               "proposed_value": "98", "replay_eligible": True}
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
        rows = [dict(ROW, symbol="AHPC", trade_date="2015-12-06",
                     affected_field="close", original_value="270",
                     proposed_value="270"),
                dict(ROW)]
        out = ci.load_correction_ledger(
            _write_rows(rows),
            excluded_keys_path=self._excluded_fixture())
        self.assertEqual(out["summary"]["replay_eligible"], 1)
        self.assertEqual(out["summary"]["excluded_invalid_geometry"],
                         1)
        ahpc = [r for r in out["records"]
                if r["symbol"] == "AHPC"][0]
        self.assertFalse(ahpc["replay_eligible"])
        self.assertIn("agent10_excluded_invalid_geometry_experiment",
                      ahpc["blockers"])

    def test_unreadable_excluded_keys_surfaced(self):
        out = ci.load_correction_ledger(
            _write_rows([ROW]),
            excluded_keys_path="/nonexistent/keys.json")
        self.assertIsNotNone(out["excluded_keys_error"])

    def test_explicit_ca_restriction_required(self):
        # missing corporate_action_restrictions -> blocker (explicit
        # CA restriction evidence is mandatory for replay)
        row = dict(ROW)
        row.pop("corporate_action_restrictions", None)
        out = ci.load_correction_ledger(_write_rows([row]))
        self.assertEqual(out["summary"]["replay_eligible"], 0)
        self.assertEqual(out["summary"]["inventory_only"], 1)
