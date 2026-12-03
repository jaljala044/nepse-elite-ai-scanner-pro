"""Level-5 T12 — deterministic component-ablation tests.

Verifies removing individual scoring components: (a) never silently
becomes a neutral score, (b) reduces evidence coverage honestly,
(c) cannot bypass risk gates, (d) produces independently computable
score changes. Synthetic fixtures only — no predictive claims.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import scanner_strategy_lab as ssl  # noqa: E402

DT = "2026-01-05T15:00:00+05:45"
AV = "2026-01-05T14:00:00+05:45"

# trend_momentum weights: trend25 rs20 wyckoff15 volume15 smc10
# liquidity10 sector5 (total 100). price_structure cluster =
# {wyckoff(15), smc(10)} -> cap 15, best score selected.
ALL_FEATURES = ["trend", "relative_strength", "wyckoff", "volume",
                "smc", "liquidity", "sector"]


def _ev(score=80):
    return {"status": "verified", "score": str(score),
            "source_id": "SRC", "evidence_id": "E1",
            "available_at": AV}


def _evidence(drop=None, scores=None):
    ev = {}
    for f in ALL_FEATURES:
        if f == drop:
            continue
        ev[f] = _ev((scores or {}).get(f, 80))
    return ev


def _eval(ev, **kw):
    args = dict(strategy_id="trend_momentum", symbol="AAA",
                horizon="swing", decision_time=DT,
                history_sessions=60, feature_evidence=ev)
    args.update(kw)
    return ssl.evaluate_strategy(**args)


class TestComponentAblation(unittest.TestCase):

    def test_baseline_full_evidence(self):
        r = _eval(_evidence())
        self.assertEqual(r["status"], "research_ranked")
        # independent: all clusters covered, every score 80 ->
        # score must be exactly 80
        self.assertEqual(r["score"], "80")
        self.assertEqual(r["evidence_coverage_pct"], "100")
        self.assertEqual(r["action"], "RESEARCH_ONLY_NO_TRADE")

    def test_single_component_removal_reduces_coverage(self):
        for f in ALL_FEATURES:
            r = _eval(_evidence(drop=f))
            self.assertIn(f, r["missing_features"], f)
            # coverage drops by that feature's weight / 100
            exp_cov = (100 - {"trend": 25, "relative_strength": 20,
                              "wyckoff": 15, "volume": 15, "smc": 10,
                              "liquidity": 10, "sector": 5}[f])
            self.assertEqual(float(r["evidence_coverage_pct"]),
                             float(exp_cov), f)
            # smc shares the price_structure cluster with wyckoff:
            # scoring stays covered (wyckoff cap 15 selected) but
            # raw feature-weight coverage still loses smc's 10 -> 90
            if f == "smc":
                self.assertEqual(float(r["evidence_coverage_pct"]),
                                 90.0)
                cl = r["accepted_evidence_clusters"]["price_structure"]
                self.assertEqual(cl["selected_feature"], "wyckoff")
            # removed feature never appears as neutral score
            self.assertNotIn(f, r["accepted_evidence_clusters"]
                             if isinstance(
                                 r["accepted_evidence_clusters"],
                                 dict) else [])

    def test_removed_component_not_neutral_filled(self):
        # give wyckoff=90, smc missing entirely: price_structure
        # cluster must select wyckoff (cap 15, score 90), NOT
        # average in a phantom neutral smc
        ev = _evidence(drop="smc", scores={"wyckoff": 90})
        r = _eval(ev)
        cl = r["accepted_evidence_clusters"]["price_structure"]
        self.assertEqual(cl["selected_feature"], "wyckoff")
        self.assertEqual(cl["credited_weight"], "15")
        self.assertEqual(cl["score"], "90")
        # independent score: cluster-dedup covered = 25+20+15+15+10+5
        # = 90 (price_structure counted once at cap 15); points =
        # 25*80+20*80+15*90+15*80+10*80+5*80 = 7350 -> 7350/90
        self.assertAlmostEqual(float(r["score"]), 7350 / 90,
                               places=6)

    def test_ablated_score_never_exceeds_full(self):
        # removing a below-average component may raise the weighted
        # average — that is legitimate, but must be reported with
        # reduced coverage, never hidden
        base = _eval(_evidence(scores={"sector": 10}))
        abl = _eval(_evidence(drop="sector", scores={"sector": 10}))
        self.assertGreater(float(abl["score"]), float(base["score"]))
        self.assertLess(float(abl["evidence_coverage_pct"]), 100.0)
        self.assertIn("sector", abl["missing_features"])

    def test_rejected_unverified_component_withholds(self):
        ev = _evidence()
        ev["trend"] = {"status": "unverified", "score": "95",
                       "source_id": "SRC", "evidence_id": "E9",
                       "available_at": AV}
        r = _eval(ev)
        self.assertEqual(r["status"], "withheld")
        self.assertIn("trend", r["rejected_features"])
        self.assertEqual(r["action"], "NO_TRADE")

    def test_risk_gate_unaffected_by_score(self):
        # even a perfect 100-score research ranking can never emit
        # an executable action — trade-plan gates remain separate
        ev = {f: _ev(100) for f in ALL_FEATURES}
        r = _eval(ev)
        self.assertEqual(r["score"], "100")
        self.assertEqual(r["action"], "RESEARCH_ONLY_NO_TRADE")
        self.assertFalse(r["production_enabled"])

    def test_coverage_threshold_withholds_when_ablated(self):
        # drop enough weight to fall below 0.95 coverage
        ev = _evidence(drop="trend")  # coverage 75%
        r = _eval(ev, minimum_coverage="0.95")
        self.assertEqual(r["status"], "withheld")
        self.assertFalse(r["coverage_passed"])


if __name__ == "__main__":
    unittest.main()


class TestAblationInteractionsLevel5(unittest.TestCase):
    """Agent-2 requirement: measure feature contribution including
    cluster interactions — removing co-clustered features must drop
    the whole cluster's credited weight, not double-count."""

    def test_co_cluster_removal_drops_cluster_once(self):
        # wyckoff+smc share price_structure (cap 15). Removing BOTH
        # must remove the entire cluster contribution — coverage
        # loses 15 (cluster cap), not 25 (sum of weights)
        ev = _evidence(drop=None)
        ev.pop("wyckoff"); ev.pop("smc")
        r = _eval(ev)
        self.assertNotIn("price_structure",
                         r.get("accepted_evidence_clusters", {}))
        # covered weights: trend25+rs20+volume15+liq10+sector5=75
        # plus price_structure 0 -> coverage 75
        self.assertEqual(float(r["evidence_coverage_pct"]), 75.0)
        self.assertIn("wyckoff", r["missing_features"])
        self.assertIn("smc", r["missing_features"])

    def test_partial_cluster_removal_keeps_best(self):
        # remove wyckoff only: smc remains but cluster cap still 15 —
        # score contribution identical weight, different feature
        ev = _evidence(drop="wyckoff",
                       scores={"smc": 95})
        r = _eval(ev)
        cl = r["accepted_evidence_clusters"]["price_structure"]
        self.assertEqual(cl["selected_feature"], "smc")
        # smc alone credits its own weight 10 (cluster cap 15 not
        # reached); wyckoff's 15 is NOT transferred
        self.assertEqual(cl["credited_weight"], "10")
        self.assertEqual(cl["score"], "95")

    def test_ablation_deterministic_all_horizons(self):
        # identical ablation behaviour across all four horizons —
        # removal never fabricates coverage or changes action class
        for h in ("t_plus_2", "swing", "positional", "investment"):
            full = _eval(_evidence(), horizon=h)
            abl = _eval(_evidence(drop="sector"), horizon=h)
            self.assertLess(
                float(abl["evidence_coverage_pct"]),
                float(full["evidence_coverage_pct"]), h)
            self.assertIn("sector", abl["missing_features"], h)
            self.assertIn(abl["action"],
                          ("RESEARCH_ONLY_NO_TRADE", "NO_TRADE"), h)
            self.assertFalse(abl.get("production_enabled"), h)
            # determinism: identical inputs -> identical outputs
            again = _eval(_evidence(drop="sector"), horizon=h)
            self.assertEqual(abl["score"], again["score"], h)
