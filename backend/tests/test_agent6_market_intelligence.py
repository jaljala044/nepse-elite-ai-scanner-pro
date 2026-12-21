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


NAME_MAP = {
    "agent6_breadth_intelligence_v3_2026-12-01.csv": "breadth",
    "agent6_market_regime_v3_2026-12-01.csv": "regime",
    "agent6_market_risk_dashboard_v3_2026-12-01.csv": "risk_dashboard",
    "agent6_market_exposure_rules_v3_2026-12-01.csv": "exposure_rules",
    "agent6_sector_rotation_intelligence_v3_2026-12-01.csv": "sector_rotation",
}


def _write_fixture(root: Path, mutate=None, with_manifest=True,
                   with_calendar=True):
    for filename, cols in FILES.items():
        rows = [dict(r) for r in GOOD_ROWS[filename]]
        if mutate:
            rows = mutate(filename, rows)
        with (root / filename).open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=cols)
            writer.writeheader()
            writer.writerows(rows)
    if with_calendar:
        with (root / "trading_calendar.csv").open("w", newline="") as h:
            w = csv.writer(h)
            w.writerow(["date", "status"])
            for d in ("2026-11-25", "2026-11-26", "2026-11-27",
                      "2026-11-30", "2026-12-01"):
                w.writerow([d, "verified_open"])
    if with_manifest:
        datasets = {}
        for filename in FILES:
            digest = hashlib.sha256((root / filename).read_bytes()).hexdigest()
            datasets[NAME_MAP[filename]] = {"path": filename,
                                            "sha256": digest}
        if with_calendar:
            datasets["trading_calendar"] = {
                "path": "trading_calendar.csv",
                "sha256": hashlib.sha256(
                    (root / "trading_calendar.csv").read_bytes()).hexdigest()}
        (root / "agent6_artifact_manifest.json").write_text(json.dumps(
            {"datasets": datasets}))


class StoreFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write_fixture(self.root)
        self.store = Agent6MarketIntelligenceStore(self.root)

    def _reload(self):
        return Agent6MarketIntelligenceStore(self.root)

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

    def test_malformed_manifest_root_and_datasets_are_withheld(self):
        manifest = self.root / "agent6_artifact_manifest.json"
        for malformed in ([], {"datasets": []}):
            manifest.write_text(json.dumps(malformed))
            store = self._reload()
            self.assertNotEqual(store.datasets["breadth"]["status"], "ok")
            self.assertIn("manifest_", store.datasets["breadth"]["reason"])

    def test_calendar_without_manifest_pin_is_unknown(self):
        manifest = self.root / "agent6_artifact_manifest.json"
        doc = json.loads(manifest.read_text())
        doc["datasets"].pop("trading_calendar")
        manifest.write_text(json.dumps(doc))
        snap = self._reload().snapshot()
        self.assertEqual(snap["freshness"]["status"], "UNKNOWN")

    def test_nonempty_nonfinite_breadth_numeric_is_rejected(self):
        path = self.root / "agent6_breadth_intelligence_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["pct_above50"] = "NaN"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=BREADTH_COLS)
            w.writeheader(); w.writerows(rows)
        _rewrite_manifest(self.root)
        store = self._reload()
        self.assertEqual(store.datasets["breadth"]["status"], "withheld")
        self.assertIn("pct_above50_malformed", store.datasets["breadth"]["reason"])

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
        # beyond latest certified session (2026-12-01) -> STALE
        self.assertEqual(snap["freshness"]["status"], "STALE")
        # requesting an earlier cutoff than latest producer date -> withheld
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


class TestM89Acceptance(StoreFixture):
    """M89-M96 consumer acceptance cases A-J."""

    def test_a_manifest_absent_withholds_all(self):
        (self.root / "agent6_artifact_manifest.json").unlink()
        store = self._reload()
        for name, ds in store.datasets.items():
            self.assertEqual(ds["status"], "withheld", name)
            self.assertIn("manifest", ds["reason"])

    def test_b_manifest_hash_missing_withholds(self):
        mpath = self.root / "agent6_artifact_manifest.json"
        m = json.loads(mpath.read_text())
        del m["datasets"]["regime"]["sha256"]
        mpath.write_text(json.dumps(m))
        store = self._reload()
        self.assertEqual(store.datasets["regime"]["status"], "withheld")
        self.assertIn("manifest_hash_missing", store.datasets["regime"]["reason"])
        self.assertEqual(store.datasets["breadth"]["status"], "ok")

    def test_c_malformed_trading_date_rejected(self):
        path = self.root / "agent6_breadth_intelligence_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["trade_date"] = "2026-13-99"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=BREADTH_COLS)
            w.writeheader(); w.writerows(rows)
        # rewrite manifest hash so only the date defect triggers
        _rewrite_manifest(self.root)
        store = self._reload()
        self.assertEqual(store.datasets["breadth"]["status"], "withheld")
        self.assertIn("invalid_date", store.datasets["breadth"]["reason"])

    def test_d_nan_mandatory_numeric_rejected(self):
        path = self.root / "agent6_market_regime_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["health_score_0_100"] = "NaN"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=REGIME_COLS)
            w.writeheader(); w.writerows(rows)
        _rewrite_manifest(self.root)
        store = self._reload()
        self.assertEqual(store.datasets["regime"]["status"], "withheld")

    def test_e_cross_dataset_date_mismatch_withheld(self):
        # drop the latest risk row so risk latest=2026-11-26 while
        # regime/exposure stay at 2026-11-27
        path = self.root / "agent6_market_risk_dashboard_v3_2026-12-01.csv"
        rows = [r for r in csv.DictReader(path.open())
                if r["date"] != "2026-11-27"]
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=RISK_COLS)
            w.writeheader(); w.writerows(rows)
        _rewrite_manifest(self.root)
        store = self._reload()
        snap = store.snapshot(decision_date="2026-11-27")
        self.assertEqual(snap["status"], "withheld")
        self.assertIn("cross_dataset_decision_date_mismatch",
                      snap["withheld_reasons"][0])

    def test_f_future_decision_date_is_stale(self):
        snap = self.store.snapshot(decision_date="2026-12-03")
        # certified calendar ends 2026-12-01 -> requested beyond -> STALE
        self.assertEqual(snap["freshness"]["status"], "STALE")
        self.assertFalse(snap["freshness"]["production_eligible"])

    def test_producer_lag_is_stale_even_when_cutoff_is_latest_calendar_session(self):
        snap = self.store.snapshot(decision_date="2026-12-01")
        self.assertEqual(snap["freshness"]["expected_completed_session"],
                         "2026-12-01")
        self.assertEqual(snap["freshness"]["latest_producer_decision_date"],
                         "2026-11-27")
        self.assertEqual(snap["freshness"]["status"], "STALE")

    def test_g_historical_snapshot_labelled_historical(self):
        snap = self.store.snapshot(decision_date="2026-11-26")
        self.assertEqual(snap["freshness"]["status"], "HISTORICAL")
        self.assertEqual(snap["decision_date"], "2026-11-26")

    def test_h_calendar_unavailable_unknown(self):
        (self.root / "trading_calendar.csv").unlink()
        store = self._reload()
        snap = store.snapshot()
        self.assertEqual(snap["freshness"]["status"], "UNKNOWN")
        self.assertFalse(snap["freshness"]["production_eligible"])

    def test_i_exposure_contradicts_risk_withheld(self):
        path = self.root / "agent6_market_exposure_rules_v3_2026-12-01.csv"
        rows = list(csv.DictReader(path.open()))
        rows[0]["exposure_rule"] = "AGGRESSIVE_TRADING_RESEARCH_ONLY"
        # pair it with non-LOW risk on the same date
        rpath = self.root / "agent6_market_risk_dashboard_v3_2026-12-01.csv"
        rrows = list(csv.DictReader(rpath.open()))
        for r in rrows:
            if r["date"] == rows[0]["date"]:
                r["risk_level"] = "HIGH"
                r["components_available"] = "5"
        with path.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=EXPOSURE_COLS)
            w.writeheader(); w.writerows(rows)
        with rpath.open("w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=RISK_COLS)
            w.writeheader(); w.writerows(rrows)
        _rewrite_manifest(self.root)
        store = self._reload()
        snap = store.snapshot(decision_date=rows[0]["date"])
        self.assertEqual(snap["exposure_rules"]["status"], "withheld")
        self.assertIn("exposure_contradicts_risk_level",
                      snap.get("withheld_reasons", [""])[0] +
                      str(snap["exposure_rules"]))

    def test_j_post_cutoff_rows_excluded(self):
        snap = self.store.snapshot(decision_date="2026-11-26")
        blob = json.dumps(snap)
        self.assertNotIn("2026-11-27", blob.split('"decision_date"')[0])
        # regime row must be the 11-26 one
        self.assertEqual(snap["summary"]["regime"], "BULL")


def _rewrite_manifest(root: Path):
    mpath = root / "agent6_artifact_manifest.json"
    datasets = {}
    for filename in FILES:
        digest = hashlib.sha256((root / filename).read_bytes()).hexdigest()
        datasets[NAME_MAP[filename]] = {"path": filename, "sha256": digest}
    mpath.write_text(json.dumps({"datasets": datasets}))


if __name__ == "__main__":
    unittest.main()
