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
       "admission_status":
           "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
       "correction_rationale": "test", "original_source_hash": "a",
       "replacement_source_hash": "b", "value_binding": "PRIMARY"}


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
             "proposed_value": "98",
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
             "proposed_value": "98",
             "admission_status":
                 "PROPOSED_REPAIR_PENDING_RELEASE_GATE"},
            {"symbol": "AAA", "trade_date": "2026-01-05",
             "field": "open", "original_value": "100",
             "proposed_value": "99",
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

    def test_turnover_field_rejected_despite_proposed(self):
        # Agent-10 v5 ledger contains turnover-field proposals with
        # valid PROPOSED status — canonical schema carries no
        # turnover, so they must be rejected, not replayed
        row = dict(ROW, affected_field="turnover",
                   original_value="", proposed_value="758090")
        path = _write_rows([row])
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["records"], [])
        self.assertTrue(out["rejected"])

    def test_empty_original_value_rejected(self):
        row = dict(ROW, original_value="")
        path = _write_rows([row])
        out = ci.load_correction_ledger(path)
        self.assertEqual(out["records"], [])
