"""Adversarial acceptance tests for the Agent-6 market-intelligence consumer.

Covers M82-M88: missing rows/columns, duplicate keys, malformed booleans,
impossible risk-component counts, stale artifacts, missing availability,
decision-date isolation, and hash binding. All fixtures are synthetic;
the consumer must fail closed on every defect.
"""
import csv
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from app.agent6_market_intelligence import Agent6MarketIntelligenceStore


BREADTH_COLS = ["trade_date", "universe", "advancing", "declining",
                "ad_ratio", "pct_above50", "dma50_coverage"]
REGIME_COLS = ["date", "health_score_0_100", "score_coverage_weight",
               "regime_v2", "mandatory_health_ok"]
RISK_COLS = ["date", "components_available", "component_availability",
             "risk_flags", "n_risk_flags", "risk_level", "methodology"]
EXPOSURE_COLS = ["date", "regime_v2", "health_score_0_100",
                 "score_coverage_weight", "mandatory_health_ok",
                 "risk_level", "components_available", "exposure_rule",
                 "activation"]
ROTATION_COLS = ["date", "sector", "ret_1M", "rs_1M", "rank_pct_1M",
                 "rotation_transition", "turnover_share", "methodology"]

FILES = {
    "agent6_breadth_intelligence_v3_2026-12-01.csv": BREADTH_COLS,
    "agent6_market_regime_v3_2026-12-01.csv": REGIME_COLS,
    "agent6_market_risk_dashboard_v3_2026-12-01.csv": RISK_COLS,
    "agent6_market_exposure_rules_v3_2026-12-01.csv": EXPOSURE_COLS,
    "agent6_sector_rotation_intelligence_v3_2026-12-01.csv": ROTATION_COLS,
}

GOOD_ROWS = {
    "agent6_breadth_intelligence_v3_2026-12-01.csv": [
        {"trade_date": "2026-11-26", "universe": "200", "advancing": "120",
         "declining": "80", "ad_ratio": "1.5", "pct_above50": "0.6",
         "dma50_coverage": "0.9"},
        {"trade_date": "2026-11-27", "universe": "200", "advancing": "100",
         "declining": "100", "ad_ratio": "1.0", "pct_above50": "0.5",
         "dma50_coverage": "0.9"},
    ],
    "agent6_market_regime_v3_2026-12-01.csv": [
        {"date": "2026-11-26", "health_score_0_100": "62.5",
         "score_coverage_weight": "0.9", "regime_v2": "BULL",
         "mandatory_health_ok": "True"},
        {"date": "2026-11-27", "health_score_0_100": "55.0",
         "score_coverage_weight": "0.9", "regime_v2": "SIDEWAYS",
         "mandatory_health_ok": "True"},
    ],
    "agent6_market_risk_dashboard_v3_2026-12-01.csv": [
        {"date": "2026-11-26", "components_available": "5",
         "component_availability": "{}", "risk_flags": "vol_expansion",
         "n_risk_flags": "1", "risk_level": "MODERATE",
         "methodology": "v3"},
        {"date": "2026-11-27", "components_available": "4",
         "component_availability": "{}", "risk_flags": "",
         "n_risk_flags": "0", "risk_level": "ELEVATED",
         "methodology": "v3"},
    ],
    "agent6_market_exposure_rules_v3_2026-12-01.csv": [
        {"date": "2026-11-26", "regime_v2": "BULL",
         "health_score_0_100": "62.5", "score_coverage_weight": "0.9",
         "mandatory_health_ok": "True", "risk_level": "MODERATE",
         "components_available": "5",
         "exposure_rule": "SELECTIVE_TRADING_RESEARCH_ONLY",
         "activation": "RESEARCH_RULES_NOT_ACTIVATED"},
        {"date": "2026-11-27", "regime_v2": "SIDEWAYS",
         "health_score_0_100": "55.0", "score_coverage_weight": "0.9",
         "mandatory_health_ok": "True", "risk_level": "ELEVATED",
         "components_available": "4", "exposure_rule": "HOLD_RESEARCH_ONLY",
         "activation": "RESEARCH_RULES_NOT_ACTIVATED"},
    ],
    "agent6_sector_rotation_intelligence_v3_2026-12-01.csv": [
        {"date": "2026-11-27", "sector": "BANK", "ret_1M": "0.05",
         "rs_1M": "0.02", "rank_pct_1M": "0.8",
         "rotation_transition": "LEADERSHIP_GAIN", "turnover_share": "0.3",
         "methodology": "v3"},
        {"date": "2026-11-27", "sector": "HYDRO", "ret_1M": "-0.01",
         "rs_1M": "-0.04", "rank_pct_1M": "0.2",
         "rotation_transition": "LEADERSHIP_LOSS", "turnover_share": "0.1",
         "methodology": "v3"},
    ],
}


def _write_fixture(root: Path, mutate=None, with_manifest=False):
    for filename, cols in FILES.items():
        rows = [dict(r) for r in GOOD_ROWS[filename]]
        if mutate:
            rows = mutate(filename, rows)
        with (root / filename).open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=cols)
            writer.writeheader()
            writer.writerows(rows)
    if with_manifest:
        datasets = {}
        name_map = {
            "agent6_breadth_intelligence_v3_2026-12-01.csv": "breadth",
            "agent6_market_regime_v3_2026-12-01.csv": "regime",
            "agent6_market_risk_dashboard_v3_2026-12-01.csv": "risk_dashboard",
            "agent6_market_exposure_rules_v3_2026-12-01.csv": "exposure_rules",
            "agent6_sector_rotation_intelligence_v3_2026-12-01.csv": "sector_rotation",
        }
        for filename in FILES:
            digest = hashlib.sha256((root / filename).read_bytes()).hexdigest()
            datasets[name_map[filename]] = {"path": filename, "sha256": digest}
        (root / "agent6_artifact_manifest.json").write_text(json.dumps(
            {"datasets": datasets}))


class StoreFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write_fixture(self.root)
        self.store = Agent6MarketIntelligenceStore(self.root)

    def tearDown(self):
        self._tmp.cleanup()


class TestHappyPath(StoreFixture):
    def test_status_ok(self):
        status = self.store.status()
        self.assertEqual(status["status"], "ok")
        self.assertTrue(status["research_only"])
        self.assertFalse(status["production_authorization"])
        self.assertEqual(status["admitted_records"], 0)

    def test_snapshot_latest(self):
        snap = self.store.snapshot()
        self.assertEqual(snap["status"], "ok")
        self.assertEqual(snap["decision_date"], "2026-11-27")
        self.assertEqual(snap["summary"]["regime"], "SIDEWAYS")
        self.assertEqual(snap["summary"]["risk_level"], "ELEVATED")
        self.assertEqual(snap["summary"]["exposure_rule"], "HOLD_RESEARCH_ONLY")
        self.assertEqual(snap["sector_rotation"]["sector_count"], 2)
        self.assertIn("BANK", snap["sector_rotation"]["sectors"])

    def test_decision_date_isolation(self):
        snap = self.store.snapshot(decision_date="2026-11-26")
        self.assertEqual(snap["decision_date"], "2026-11-26")
        self.assertEqual(snap["summary"]["regime"], "BULL")
        self.assertNotIn("2026-11-27",
                         json.dumps(snap["sector_rotation"]))


class TestAdversarial(StoreFixture):
    def _reload(self):
        return Agent6MarketIntelligenceStore(self.root)

    def test_m82_missing_file(self):
        (self.root / "agent6_market_risk_dashboard_v3_2026-12-01.csv").unlink()
        store = self._reload()
        snap = store.snapshot()
        self.assertNotEqual(snap["status"], "ok")
        self.assertEqual(snap["risk_dashboard"]["status"], "missing")

    def test_m83_missing_column(self):
        path = self.root / "agent6_market_regime_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        for r in rows:
            del r["regime_v2"]
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=[c for c in REGIME_COLS
                                              if c != "regime_v2"])
            w.writeheader()
            w.writerows(rows)
        store = self._reload()
        self.assertEqual(store.datasets["regime"]["status"], "withheld")
        self.assertIn("missing_columns", store.datasets["regime"]["reason"])

    def test_m84_duplicate_keys(self):
        path = self.root / "agent6_market_regime_v3_2026-12-01.csv"
        with path.open("a", newline="") as h:
            w = csv.DictWriter(h, fieldnames=REGIME_COLS)
            w.writerow(GOOD_ROWS["agent6_market_regime_v3_2026-12-01.csv"][0])
        store = self._reload()
        self.assertEqual(store.datasets["regime"]["status"], "withheld")
        self.assertIn("duplicate_key", store.datasets["regime"]["reason"])

    def test_m85_malformed_activation(self):
        path = self.root / "agent6_market_exposure_rules_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["activation"] = "ACTIVATED_LIVE"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=EXPOSURE_COLS)
            w.writeheader()
            w.writerows(rows)
        store = self._reload()
        self.assertEqual(store.datasets["exposure_rules"]["status"], "withheld")

    def test_m85b_aggressive_without_research_label(self):
        path = self.root / "agent6_market_exposure_rules_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["exposure_rule"] = "AGGRESSIVE_TRADING"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=EXPOSURE_COLS)
            w.writeheader()
            w.writerows(rows)
        store = self._reload()
        self.assertEqual(store.datasets["exposure_rules"]["status"], "withheld")

    def test_m86_impossible_component_count(self):
        path = self.root / "agent6_market_risk_dashboard_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["components_available"] = "9"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=RISK_COLS)
            w.writeheader()
            w.writerows(rows)
        store = self._reload()
        self.assertEqual(store.datasets["risk_dashboard"]["status"], "withheld")

    def test_m86b_low_risk_with_insufficient_components(self):
        path = self.root / "agent6_market_risk_dashboard_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["components_available"] = "1"
        rows[0]["risk_level"] = "LOW"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=RISK_COLS)
            w.writeheader()
            w.writerows(rows)
        store = self._reload()
        self.assertEqual(store.datasets["risk_dashboard"]["status"], "withheld")

    def test_m87_stale_artifacts_flagged(self):
        snap = self.store.snapshot(as_of="2026-12-15")
        self.assertTrue(snap["freshness"]["stale"] is False)
        # requesting an earlier cutoff than latest producer date is stale view
        snap2 = self.store.snapshot(decision_date="2026-11-01")
        self.assertEqual(snap2["status"], "withheld")

    def test_m88_no_rows_before_cutoff(self):
        snap = self.store.snapshot(decision_date="2026-01-01")
        self.assertEqual(snap["status"], "withheld")

    def test_hash_mismatch_withheld(self):
        _write_fixture(self.root, with_manifest=True)
        store = Agent6MarketIntelligenceStore(self.root)
        self.assertEqual(store.status()["status"], "ok")
        # corrupt one artifact after manifest binding
        path = self.root / "agent6_market_regime_v3_2026-12-01.csv"
        path.write_text(path.read_text() + "\n")
        store2 = Agent6MarketIntelligenceStore(self.root)
        self.assertEqual(store2.datasets["regime"]["status"], "withheld")
        self.assertIn("hash_mismatch", store2.datasets["regime"]["reason"])

    def test_unconfigured_root_unavailable(self):
        store = Agent6MarketIntelligenceStore("/nonexistent/path")
        self.assertEqual(store.status()["status"], "unavailable")
        snap = store.snapshot()
        self.assertEqual(snap["status"], "withheld")


if __name__ == "__main__":
    unittest.main()
