import unittest
from datetime import date, timedelta

from research.ema_9_55_reference import (
    BLOCKED_RULES,
    ema,
    evaluate_candidate,
    net_return_after_costs,
    real_data_gate,
    validate_bars,
)


def synthetic_bars():
    closes = [100.0 - 0.2 * i for i in range(55)]
    closes += [closes[-1] + 0.8 * (i + 1) for i in range(30)]
    start = date(2025, 1, 1)
    rows = []
    for i, close in enumerate(closes):
        rows.append({
            "date": (start + timedelta(days=i)).isoformat(),
            "open": close - 0.1,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "volume": 15000.0,
            "completed": i != 66,
        })
    return rows


class IndependentEMA955ReferenceTests(unittest.TestCase):
    def test_ema_warmup_and_causal_prefix(self):
        values = [float(i) for i in range(1, 90)]
        result = ema(values, 9)
        self.assertTrue(all(v is None for v in result[:8]))
        self.assertEqual(result[8], 5.0)
        for end in range(9, len(values) + 1):
            self.assertEqual(ema(values[:end], 9), result[:end])

    def test_exact_cross_confirmation_and_next_session_reference(self):
        rows = synthetic_bars()
        result = evaluate_candidate(
            rows,
            support_level=96.0,
            sideways_market_confirmed=True,
            not_near_resistance=True,
            expected_sessions=[r["date"] for r in rows],
        )
        self.assertEqual(result["status"], "BLOCKED_INCOMPLETE_STRATEGY")
        self.assertEqual(result["core_rule_status"], "PASS")
        self.assertEqual(result["crossover_date"], rows[64]["date"])
        self.assertEqual(result["confirmation_date"], rows[65]["date"])
        self.assertEqual(result["entry_date"], rows[66]["date"])
        self.assertAlmostEqual(result["support_distance_pct"], 2.8125, places=6)
        self.assertEqual(result["decision"], "NO_TRADE_AUTHORIZATION")
        self.assertEqual(result["blocked_rules"], list(BLOCKED_RULES))
        self.assertNotIn("BUY", result.values())

    def test_unspecified_volume_rule_stays_blocked_even_with_low_volume(self):
        rows = synthetic_bars()
        rows[66]["volume"] = 1.0
        result = evaluate_candidate(rows, support_level=96.0, sideways_market_confirmed=True, not_near_resistance=True)
        self.assertEqual(result["status"], "BLOCKED_INCOMPLETE_STRATEGY")
        self.assertIn("volume_threshold_and_illiquidity_exclusions", result["blocked_rules"])

    def test_stale_bullish_cross_is_rejected_if_ema9_falls_below_ema55(self):
        closes = [100.0 - 0.2 * i for i in range(55)]
        closes += [closes[-1] + 0.8 * (i + 1) for i in range(10)]
        closes += [closes[-1] - 0.3 * i for i in range(1, 24)]
        closes.append(92.0)
        start = date(2025, 4, 1)
        rows = [{"date":(start+timedelta(days=i)).isoformat(),"open":v-0.1,"high":v+0.5,"low":v-0.5,"close":v,"volume":15000.0,"completed":True} for i,v in enumerate(closes)]
        result = evaluate_candidate(rows, support_level=90.0, sideways_market_confirmed=True, not_near_resistance=True)
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["reason"], "ema9_no_longer_above_ema55")

    def test_support_must_be_explicitly_marked(self):
        result = evaluate_candidate(synthetic_bars(), support_level=None, sideways_market_confirmed=True, not_near_resistance=True)
        self.assertEqual(result["status"], "BLOCKED_SUPPORT_UNCONFIRMED")

    def test_market_context_must_be_explicitly_confirmed(self):
        result = evaluate_candidate(synthetic_bars(), support_level=96.0, sideways_market_confirmed=None, not_near_resistance=True)
        self.assertEqual(result["status"], "BLOCKED_MARKET_CONTEXT")

    def test_support_distance_over_three_percent_is_not_chased(self):
        result = evaluate_candidate(synthetic_bars(), support_level=95.0, sideways_market_confirmed=True, not_near_resistance=True)
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["reason"], "next_session_open_outside_support_proximity")

    def test_incomplete_confirmation_candle_is_not_used(self):
        rows = synthetic_bars()
        rows[65]["completed"] = False
        result = evaluate_candidate(rows, support_level=96.0, sideways_market_confirmed=True, not_near_resistance=True)
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["reason"], "confirmation_must_follow_crossover")

    def test_next_session_missing_returns_pending_not_future_entry(self):
        rows = synthetic_bars()[:66]
        rows[-1]["completed"] = True
        result = evaluate_candidate(rows, support_level=96.0, sideways_market_confirmed=True, not_near_resistance=True)
        self.assertEqual(result["status"], "ENTRY_PENDING_NEXT_SESSION")

    def test_duplicate_and_missing_expected_sessions_fail_closed(self):
        rows = synthetic_bars()
        duplicate = [*rows]
        duplicate[10] = {**duplicate[10], "date": duplicate[9]["date"]}
        with self.assertRaisesRegex(ValueError, "duplicate_session_date"):
            validate_bars(duplicate)
        expected = [r["date"] for r in rows]
        with self.assertRaisesRegex(ValueError, "session_calendar_mismatch"):
            validate_bars(rows[:-1], expected)

    def test_boolean_ohlcv_is_not_numeric(self):
        rows = synthetic_bars()
        rows[60]["volume"] = True
        with self.assertRaisesRegex(ValueError, "volume_invalid"):
            validate_bars(rows)

    def test_cost_model_requires_explicit_assumptions(self):
        net = net_return_after_costs(100, 110, fee_bps_per_side=10, slippage_bps_per_side=5, sell_tax_bps=20)
        self.assertLess(net, 0.10)
        with self.assertRaisesRegex(ValueError, "cost_model_input_invalid"):
            net_return_after_costs(100, 110, fee_bps_per_side=-1, slippage_bps_per_side=0, sell_tax_bps=0)

    def test_real_data_gate_stays_blocked_without_admitted_records(self):
        result = real_data_gate({"source_certified": False, "reviewed_rows": 0, "admitted_symbols": 0})
        self.assertEqual(result["status"], "BLOCKED_REAL_DATA")


if __name__ == "__main__":
    unittest.main()
