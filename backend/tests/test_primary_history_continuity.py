"""Regression coverage for the primary analytical scope, not source admission."""
import unittest
from unittest.mock import patch

from app import feature_pipeline


def row(day, kind="ohlcv", **extra):
    return {
        "record_type": kind, "symbol": "AAA", "session_date": day,
        "open": 10, "high": 12, "low": 9, "close": 11, "volume": 100,
        "available_at": "2016-01-01T00:00:00Z", **extra,
    }


class PrimaryHistoryContinuityTests(unittest.TestCase):
    def test_archive_and_excluded_inputs_never_reach_rolling_features(self):
        days = ["2010-12-30", "2013-01-02", "2015-01-02"]
        rows = [row(d) for d in days]
        rows += [row(d, "index_ohlcv", index_code="NEPSE") for d in days]
        rows += [row(d, "broker", trade_date=d) for d in days]
        snapshot = {
            "records": rows, "decision_time": "2016-01-02T00:00:00Z",
            "included_count": len(rows), "excluded_count": 0,
            "max_input_available_at": "2016-01-01T00:00:00Z",
            "point_in_time_eligible": False,
        }
        with patch.object(feature_pipeline, "build_as_of_snapshot", return_value=snapshot), \
             patch.object(feature_pipeline, "runtime_quarantine_keys", return_value=set()), \
             patch.object(feature_pipeline, "filter_quarantined_feature_rows", return_value=rows), \
             patch.object(feature_pipeline, "validate_verified_session_calendar",
                          return_value=(True, set(days), {})), \
             patch.object(feature_pipeline, "security_footprint", return_value={}) as footprint, \
             patch.object(feature_pipeline, "minervini_trend_template", return_value={}) as trend, \
             patch.object(feature_pipeline, "volume_vsa_features", return_value={}), \
             patch.object(feature_pipeline, "wyckoff_event_features", return_value={}), \
             patch.object(feature_pipeline, "smc_features", return_value={}), \
             patch.object(feature_pipeline, "market_breadth", return_value={}), \
             patch.object(feature_pipeline, "broker_participation_summary", return_value={}) as broker, \
             patch.object(feature_pipeline, "broker_footprint_features", return_value={}), \
             patch.object(feature_pipeline, "relative_strength_universe", return_value={}) as rs, \
             patch.object(feature_pipeline, "liquidity_tradability_features", return_value={}) as liquidity, \
             patch.object(feature_pipeline, "score_feature_bundle", return_value={}):
            result = feature_pipeline.build_feature_snapshot(
                rows, snapshot["decision_time"], expected_symbols=["AAA"],
                session_dates=days)
        for call in (footprint, trend):
            self.assertEqual([r["session_date"] for r in call.call_args.args[0]], [days[-1]])
        self.assertEqual([r["session_date"] for r in rs.call_args.args[1]], [days[-1]])
        self.assertEqual(liquidity.call_args.kwargs["session_dates"], [days[-1]])
        self.assertEqual([r["trade_date"] for r in broker.call_args.args[0]], [days[-1]])
        for name in ("ohlcv", "broker_floorsheet"):
            contract = result["input_contracts"][name]
            self.assertEqual(contract["archive_only_rows"], 1)
            self.assertEqual(contract["scope_excluded_rows"], 1)
            self.assertFalse(contract["score_eligible"])
            self.assertIn("pre_2011_archive_not_primary_history",
                          [item["reason"] for item in contract["exclusions"]])
        self.assertEqual(result["input_contracts"]["primary_analytical_start"], "2015-01-01")
        self.assertEqual(result["interpretation"], "descriptive_only_not_a_trading_signal")


if __name__ == "__main__":
    unittest.main()
