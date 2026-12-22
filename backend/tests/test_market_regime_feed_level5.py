"""T13 — regime feed adapter tests: transitions, stale, missing."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import market_regime_feed as mrf  # noqa: E402

ROWS = [
    {"date": "2026-01-05", "regime_v2": "accumulation",
     "health_score_0_100": "72", "score_coverage_weight": "0.9",
     "mandatory_health_ok": "true"},
    {"date": "2026-01-06", "regime_v2": "markup",
     "health_score_0_100": "81", "score_coverage_weight": "0.9",
     "mandatory_health_ok": "true"},
    {"date": "2026-01-07", "regime_v2": "distribution",
     "health_score_0_100": "55", "score_coverage_weight": "0.8",
     "mandatory_health_ok": "true"},
    {"date": "2026-01-08", "regime_v2": "unmapped_label_xyz",
     "health_score_0_100": "50", "score_coverage_weight": "0.8",
     "mandatory_health_ok": "true"},
    {"date": "bad-date", "regime_v2": "bull"},
    {"date": "2026-01-09", "regime_v2": ""},
]


class TestRegimeFeedAdapter(unittest.TestCase):

    def test_lookup_maps_supported_labels(self):
        lk = mrf.build_regime_lookup(ROWS)
        self.assertEqual(lk["by_date"]["2026-01-05"], "accumulation")
        self.assertEqual(lk["by_date"]["2026-01-06"], "markup")
        self.assertEqual(lk["by_date"]["2026-01-07"], "distribution")
        # unmapped label -> unknown, never coerced
        self.assertEqual(lk["by_date"]["2026-01-08"], "unknown")
        # malformed rows rejected
        reasons = [r.get("reason") for r in lk["rejected"]]
        self.assertIn("date_invalid", reasons)
        self.assertIn("regime_label_missing", reasons)

    def test_regime_transitions(self):
        lk = mrf.build_regime_lookup(ROWS)
        seq = [mrf.regime_for_date(lk, d)["regime"]
               for d in ("2026-01-05", "2026-01-06", "2026-01-07")]
        self.assertEqual(seq, ["accumulation", "markup",
                               "distribution"])

    def test_missing_date_unknown(self):
        lk = mrf.build_regime_lookup(ROWS)
        r = mrf.regime_for_date(lk, "2026-01-20")
        self.assertEqual(r["regime"], "unknown")
        self.assertEqual(r["freshness"], "UNKNOWN")

    def test_stale_vs_current(self):
        lk = mrf.build_regime_lookup(ROWS)
        cur = mrf.regime_for_date(lk, "2026-01-07",
                                  latest_verified_date="2026-01-07")
        self.assertEqual(cur["freshness"], "CURRENT")
        stale = mrf.regime_for_date(lk, "2026-01-06",
                                    latest_verified_date="2026-01-07")
        self.assertEqual(stale["freshness"], "STALE")
        self.assertEqual(stale["regime"], "markup")

    def test_conflicting_rows_rejected(self):
        rows = [{"date": "2026-01-05", "regime_v2": "bull"},
                {"date": "2026-01-05", "regime_v2": "markdown"}]
        lk = mrf.build_regime_lookup(rows)
        # Conflicting labels quarantine the date independent of order.
        self.assertNotIn("2026-01-05", lk["by_date"])
        reversed_lk = mrf.build_regime_lookup(list(reversed(rows)))
        self.assertNotIn("2026-01-05", reversed_lk["by_date"])
        replayed = mrf.build_regime_lookup(rows + [rows[0]])
        self.assertNotIn("2026-01-05", replayed["by_date"])
        self.assertTrue(any(r.get("reason") ==
                            "conflicting_regime_rows"
                            for r in lk["rejected"]))

    def test_malformed_suffix_is_not_truncated_to_a_valid_date(self):
        lk = mrf.build_regime_lookup([
            {"date": "2026-01-05-invalid", "regime_v2": "bull"}
        ])
        self.assertEqual(lk["by_date"], {})
        self.assertIn("date_invalid", [r["reason"] for r in lk["rejected"]])

    def test_valid_timestamp_is_parsed_and_future_freshness_is_unknown(self):
        lk = mrf.build_regime_lookup([
            {"date": "2026-01-08T10:30:00+05:45", "regime_v2": "bull"}
        ])
        self.assertIn("2026-01-08", lk["by_date"])
        future = mrf.regime_for_date(
            lk, "2026-01-08", latest_verified_date="2026-01-07")
        self.assertEqual(future["freshness"], "UNKNOWN")

    def test_empty_feed_all_unknown(self):
        lk = mrf.build_regime_lookup([])
        self.assertEqual(lk["by_date"], {})
        r = mrf.regime_for_date(lk, "2026-01-05")
        self.assertEqual(r["regime"], "unknown")

    def test_dashboard_compatibility(self):
        # adapter output feeds by_regime bucketing via trade regime
        from app import backtest_dashboard_export as bde
        lk = mrf.build_regime_lookup(ROWS)
        trades = [{"symbol": "AAA", "side": "BUY",
                   "net_return_pct": 5, "exit_reason": "target",
                   "regime": mrf.regime_for_date(
                       lk, "2026-01-06")["regime"]}]
        p = bde.build_dashboard_payload(
            ledger={"equity_curve": [], "unsettled_proceeds": [],
                    "positions": {}, "settled_cash": "100000",
                    "final_equity": "100000"},
            trades=trades, result_label="SYNTHETIC_TEST_PASS")
        self.assertIn("markup", p["by_regime"])


if __name__ == "__main__":
    unittest.main()
