import unittest
from datetime import date, timedelta

from app.volume_vsa_features import volume_vsa_features


def rows(n, final_volume=1000, final_close=None):
    start = date(2025, 1, 1)
    result = []
    for i in range(n):
        close = 100 + i * 0.1
        result.append({
            "session_date": (start + timedelta(days=i)).isoformat(),
            "open": close - 0.5,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "volume": 1000,
        })
    if final_volume is not None:
        result[-1]["volume"] = final_volume
    if final_close is not None:
        result[-1]["close"] = final_close
        result[-1]["high"] = max(result[-1]["high"], final_close)
    return result


class VolumeVSATests(unittest.TestCase):
    def test_insufficient_history_returns_null_score(self):
        result = volume_vsa_features(rows(20))
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["score"])

    def test_volume_expansion_and_strong_close_detected(self):
        data = rows(21, final_volume=2500, final_close=105)
        result = volume_vsa_features(data)
        self.assertEqual(result["status"], "observed")
        self.assertTrue(result["checks"]["volume_expansion"])
        self.assertTrue(result["checks"]["close_near_high"])
        self.assertEqual(result["interpretation"], "demand_response_observed")

    def test_volume_dry_up_and_narrow_spread_reported(self):
        data = rows(21, final_volume=500)
        data[-1]["high"] = data[-1]["close"] + 0.1
        data[-1]["low"] = data[-1]["open"] - 0.1
        result = volume_vsa_features(data)
        self.assertTrue(result["checks"]["volume_dry_up"])
        self.assertTrue(result["checks"]["narrow_spread"])

    def test_missing_ohlc_is_unavailable_not_exception(self):
        data = rows(21)
        del data[-1]["high"]
        result = volume_vsa_features(data)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["score"])

    def test_duplicate_dates_rejected(self):
        data = rows(21)
        data.append(dict(data[-1]))
        with self.assertRaises(ValueError):
            volume_vsa_features(data)

    def test_non_finite_volume_rejected(self):
        data = rows(21)
        data[-1]["volume"] = float("nan")
        with self.assertRaises(ValueError):
            volume_vsa_features(data)


    def test_boolean_ohlcv_values_are_rejected(self):
        data = rows(21)
        data[-1]["volume"] = True
        with self.assertRaisesRegex(ValueError, "boolean OHLCV values are invalid"):
            volume_vsa_features(data)

    def test_volume_climax_candidate_uses_two_thresholds_without_score_promotion(self):
        exact = rows(21, final_volume=2000)
        exact[-1].update(open=102.0, high=104.0, low=101.0, close=103.4)
        below = rows(21, final_volume=1999)
        below[-1].update(open=102.0, high=104.0, low=101.0, close=103.4)
        exact_result = volume_vsa_features(exact)
        below_result = volume_vsa_features(below)
        self.assertTrue(exact_result["checks"]["volume_climax_candidate"])
        self.assertFalse(below_result["checks"]["volume_climax_candidate"])
        self.assertEqual(exact_result["score"], 70)
        self.assertEqual(exact_result["signal"], "not_a_standalone_buy_or_sell_signal")

    def test_stopping_volume_candidate_requires_prior_downtrend_and_close_off_lows(self):
        declining = rows(21, final_volume=2500)
        for i in range(20):
            close = 110 - i * 0.2
            declining[i].update(open=close + 0.2, high=close + 1.0,
                                low=close - 1.0, close=close)
        previous = declining[-2]["close"]
        declining[-1].update(open=previous - 0.2, high=previous + 2.8,
                             low=previous - 3.2, close=previous - 0.1)
        stopping = volume_vsa_features(declining)
        self.assertLess(stopping["prior_trend_change_pct"], 0)
        self.assertGreaterEqual(stopping["close_location_value"], 0.5)
        self.assertTrue(stopping["checks"]["stopping_volume_candidate"])

        rising = rows(21, final_volume=2500)
        rising[-1].update(open=102.0, high=103.8, low=99.8, close=101.9)
        non_stopping = volume_vsa_features(rising)
        self.assertGreater(non_stopping["prior_trend_change_pct"], 0)
        self.assertTrue(non_stopping["checks"]["volume_climax_candidate"])
        self.assertGreaterEqual(non_stopping["close_location_value"], 0.5)
        self.assertLessEqual(non_stopping["price_change_pct"], 0)
        self.assertFalse(non_stopping["checks"]["stopping_volume_candidate"])

    def test_missing_spread_is_unavailable_not_moderate_effort(self):
        data = rows(21, final_volume=2000)
        for row in data[:-1]:
            row.update(open=100, high=100, low=100, close=100)
        data[-1].update(open=100, high=102, low=98, close=101)
        result = volume_vsa_features(data)
        self.assertIsNone(result["relative_spread"])
        self.assertEqual(result["effort_vs_result"], "unavailable_spread_context")


    def test_missing_volume_baseline_is_unavailable_not_no_high_effort(self):
        data = rows(21, final_volume=2000)
        for row in data[:-1]:
            row["volume"] = 0
        result = volume_vsa_features(data)
        self.assertIsNone(result["relative_volume"])
        self.assertFalse(result["checks"]["volume_expansion"])
        self.assertEqual(result["effort_vs_result"], "unavailable_volume_context")
        self.assertEqual(result["score"], 50)

    def test_effort_vs_result_candidates_do_not_change_directional_score(self):
        narrow = rows(21, final_volume=2500)
        center = narrow[-1]["close"]
        narrow[-1].update(open=center, high=center + 0.25,
                          low=center - 0.25, close=center)
        wide = rows(21, final_volume=2500)
        center = wide[-1]["close"]
        wide[-1].update(open=center, high=center + 1.5,
                        low=center - 1.5, close=center)
        narrow_result = volume_vsa_features(narrow)
        wide_result = volume_vsa_features(wide)
        self.assertEqual(narrow_result["effort_vs_result"],
                         "high_effort_low_result_absorption_candidate")
        self.assertEqual(wide_result["effort_vs_result"], "high_effort_high_result")
        self.assertEqual(narrow_result["score"], 50)
        self.assertEqual(wide_result["score"], 50)


if __name__ == "__main__":
    unittest.main()
