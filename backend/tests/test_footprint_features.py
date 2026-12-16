import unittest
from decimal import Decimal
from app.footprint_features import market_breadth, security_footprint, broker_participation_summary, broker_footprint_features


class FootprintFeatureTests(unittest.TestCase):
    def test_market_breadth_reports_denominator_and_coverage(self):
        rows = [
            {"symbol":"AAA","close":11,"previous_close":10},
            {"symbol":"BBB","close":9,"previous_close":10},
        ]
        result = market_breadth(rows, ["AAA","BBB","CCC"])
        self.assertEqual((result["advancing"], result["declining"]), (1,1))
        self.assertAlmostEqual(result["coverage_ratio"], 2/3)
        self.assertEqual(result["status"], "insufficient_coverage")

    def test_out_of_universe_symbols_do_not_inflate_market_breadth(self):
        rows = [
            {"symbol":"AAA","close":11,"previous_close":10},
            {"symbol":"DEBT1","close":20,"previous_close":10},
        ]
        result = market_breadth(rows, ["AAA"])
        self.assertEqual(result["observed_symbols"], 1)
        self.assertEqual(result["eligible_symbols"], 1)
        self.assertEqual(result["coverage_ratio"], 1.0)
        self.assertEqual(result["advancing"], 1)
        self.assertEqual(result["unexpected_symbols"], ["DEBT1"])

    def test_security_footprint_uses_prior_only_volume_baseline(self):
        rows = [{"session_date":f"2026-11-{i:02d}","close":100+i,"previous_close":99+i,"volume":100}
                for i in range(1,7)]
        rows[-1]["volume"] = 300
        result = security_footprint(rows, minimum_history=5)
        self.assertEqual(result["prior_volume_mean"], 100)
        self.assertEqual(result["volume_ratio"], 3)
        self.assertEqual(result["status"], "observed")

    def test_market_breadth_rejects_non_finite_prices(self):
        with self.assertRaisesRegex(ValueError, "finite and positive"):
            market_breadth([{"symbol":"AAA","close":float("nan"),"previous_close":10}])

    def test_market_breadth_rejects_duplicate_expected_symbols(self):
        with self.assertRaisesRegex(ValueError, "must be unique"):
            market_breadth([], ["AAA", "AAA"])

    def test_security_footprint_rejects_duplicate_sessions(self):
        rows = [
            {"session_date":"2026-11-23","close":10,"previous_close":9,"volume":100},
            {"session_date":"2026-11-23","close":11,"previous_close":10,"volume":120},
        ]
        with self.assertRaisesRegex(ValueError, "duplicate session dates"):
            security_footprint(rows)

    def test_security_footprint_rejects_non_finite_volume(self):
        rows = [{"session_date":"2026-11-23","close":10,"previous_close":9,"volume":float("inf")}]
        with self.assertRaisesRegex(ValueError, "finite non-negative"):
            security_footprint(rows)

    def test_broker_summary_does_not_assign_unverified_flow(self):
        rows = [
            {"identity_status":"verified","broker_entity_id":"B1","side":"buy","amount":100},
            {"identity_status":"ambiguous","broker_entity_id":None,"side":"buy","amount":900},
        ]
        result = broker_participation_summary(rows)
        self.assertEqual(Decimal(result["verified_net_amount"]), Decimal("100"))
        self.assertEqual(result["unmapped_or_unverified_rows"], 1)
        self.assertEqual(result["status"], "partial_identity_coverage")

    def test_broker_summary_uses_exact_decimal_amounts(self):
        rows = [
            {"identity_status":"verified","broker_entity_id":"B1","side":"buy","amount":"0.1"},
            {"identity_status":"verified","broker_entity_id":"B2","side":"buy","amount":"0.2"},
        ]
        result = broker_participation_summary(rows)
        self.assertEqual(result["verified_buy_amount"], "0.3")
        self.assertEqual(result["verified_net_amount"], "0.3")

    def test_broker_summary_rejects_unresolved_identity_with_entity_id(self):
        rows = [{"identity_status":"ambiguous","broker_entity_id":"B1","side":"buy","amount":"10"}]
        with self.assertRaisesRegex(ValueError, "unresolved identity"):
            broker_participation_summary(rows)

    def test_broker_summary_rejects_non_finite_amount(self):
        rows = [{"identity_status":"verified","broker_entity_id":"B1","side":"buy","amount":"NaN"}]
        with self.assertRaisesRegex(ValueError, "finite and non-negative"):
            broker_participation_summary(rows)


    def test_broker_footprint_ranks_verified_buyers_and_sellers_by_window(self):
        rows = []
        for day in range(1, 6):
            trade_date = f"2026-11-{day:02d}"
            for contract, buyer, seller, amount in (
                ("A", "BROKER-A", "BROKER-B", "100"),
                ("B", "BROKER-B", "BROKER-A", "20"),
            ):
                rows.extend([
                    {"trade_date": trade_date, "symbol": "NABIL", "side": "buy",
                     "amount": amount, "quantity": "1", "identity_status": "verified",
                     "broker_entity_id": buyer, "source_broker_code": buyer},
                    {"trade_date": trade_date, "symbol": "NABIL", "side": "sell",
                     "amount": amount, "quantity": "1", "identity_status": "verified",
                     "broker_entity_id": seller, "source_broker_code": seller},
                ])
        result = broker_footprint_features(rows)
        daily = result["security_features"]["NABIL"]["1D"]
        self.assertEqual(daily["status"], "observed")
        self.assertEqual(daily["top_net_buyers"][0]["broker_entity_id"], "BROKER-A")
        self.assertEqual(daily["top_net_sellers"][0]["broker_entity_id"], "BROKER-B")
        self.assertEqual(daily["verified_amount_coverage_pct"], 100)
        self.assertEqual(result["market_windows"]["1W"]["observed_sessions"], 5)

    def test_unresolved_broker_amount_remains_in_coverage_and_blocks_score(self):
        rows = [
            {"trade_date": "2026-11-24", "symbol": "NABIL", "side": "buy",
             "amount": "100", "quantity": "1", "identity_status": "verified",
             "broker_entity_id": "BROKER-A", "source_broker_code": "11"},
            {"trade_date": "2026-11-24", "symbol": "NABIL", "side": "sell",
             "amount": "900", "quantity": "9", "identity_status": "unmapped",
             "broker_entity_id": None, "source_broker_code": "99"},
        ]
        result = broker_footprint_features(rows)
        daily = result["security_features"]["NABIL"]["1D"]
        self.assertEqual(daily["verified_amount_coverage_pct"], 10)
        self.assertIsNone(daily["score"])
        self.assertEqual(daily["unresolved_party_observation_count"], 1)
        self.assertEqual(daily["status"], "insufficient_identity_coverage_or_history")


    def test_broker_persistence_requires_complete_1w_1m_3m_windows(self):
        from datetime import date, timedelta
        rows = []
        start = date(2026, 1, 1)
        for i in range(63):
            trade_date = (start + timedelta(days=i)).isoformat()
            for buyer, seller, amount in (("B1", "B2", "100"), ("B2", "B1", "20")):
                rows.extend([
                    {"trade_date": trade_date, "symbol": "NABIL", "side": "buy",
                     "amount": amount, "quantity": "1", "identity_status": "verified",
                     "broker_entity_id": buyer, "source_broker_code": buyer},
                    {"trade_date": trade_date, "symbol": "NABIL", "side": "sell",
                     "amount": amount, "quantity": "1", "identity_status": "verified",
                     "broker_entity_id": seller, "source_broker_code": seller},
                ])
        result = broker_footprint_features(rows)
        persistence = result["security_features"]["NABIL"]["persistent_broker_flow"]
        b1 = next(item for item in persistence if item["broker_entity_id"] == "B1")
        b2 = next(item for item in persistence if item["broker_entity_id"] == "B2")
        self.assertEqual(b1["classification"], "strong_accumulation")
        self.assertEqual(b2["classification"], "heavy_distribution")
        self.assertEqual(set(b1["observed_complete_windows"]), {"1W", "1M", "3M"})

    def test_partial_multi_month_history_does_not_claim_persistent_accumulation(self):
        rows = [
            {"trade_date": f"2026-11-{day:02d}", "symbol": "NABIL", "side": side,
             "amount": "100", "quantity": "1", "identity_status": "verified",
             "broker_entity_id": broker, "source_broker_code": broker}
            for day in range(1, 6)
            for side, broker in (("buy", "B1"), ("sell", "B2"))
        ]
        result = broker_footprint_features(rows)
        persistence = result["security_features"]["NABIL"]["persistent_broker_flow"]
        self.assertTrue(all(item["classification"] == "insufficient_history" for item in persistence))

    def test_broker_footprint_refuses_missing_party_schema(self):
        result = broker_footprint_features([{"side": "buy", "amount": "100"}])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["score"])

    def test_broker_footprint_rejects_unresolved_entity_assignment(self):
        rows = [{
            "trade_date": "2026-11-24", "symbol": "NABIL", "side": "buy",
            "amount": "100", "quantity": "1", "identity_status": "ambiguous",
            "broker_entity_id": "BROKER-A", "source_broker_code": "11",
        }]
        with self.assertRaisesRegex(ValueError, "unresolved identity"):
            broker_footprint_features(rows)

    def test_empty_broker_summary_is_insufficient(self):
        self.assertEqual(broker_participation_summary([])["status"], "insufficient_evidence")



    def test_broker_breadth_score_uses_net_broker_counts_not_zero_sum_amount(self):
        rows = []
        for broker, side, amount in (
            ("A", "buy", "100"), ("A", "sell", "10"),
            ("B", "buy", "10"), ("B", "sell", "100"),
        ):
            rows.append({
                "trade_date": "2026-11-24", "symbol": "NABIL", "side": side,
                "amount": amount, "quantity": "1", "identity_status": "verified",
                "broker_entity_id": broker, "source_broker_code": broker,
            })
        daily = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]["1D"]
        self.assertEqual(daily["verified_net_amount"], "0")
        self.assertEqual(daily["net_buyer_count"], 1)
        self.assertEqual(daily["net_seller_count"], 1)
        self.assertEqual(daily["score"], 50)

    def test_broker_breadth_score_is_withheld_when_identity_coverage_fails(self):
        rows = [
            {"trade_date": "2026-11-24", "symbol": "NABIL", "side": "buy",
             "amount": "100", "quantity": "1", "identity_status": "verified",
             "broker_entity_id": "A", "source_broker_code": "11"},
            {"trade_date": "2026-11-24", "symbol": "NABIL", "side": "sell",
             "amount": "900", "quantity": "9", "identity_status": "unmapped",
             "broker_entity_id": None, "source_broker_code": "99"},
        ]
        daily = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]["1D"]
        self.assertIsNone(daily["score"])
        self.assertEqual(daily["status"], "insufficient_identity_coverage_or_history")


class BrokerFootprintBoundaryTests(unittest.TestCase):
    @staticmethod
    def party(day, side, broker, amount, status="verified"):
        return {
            "trade_date": day, "symbol": "NABIL", "side": side,
            "amount": str(amount), "quantity": "1",
            "identity_status": status,
            "broker_entity_id": broker if status == "verified" else None,
            "source_broker_code": broker if status == "verified" else "UNRESOLVED",
        }

    def test_top_buyers_and_sellers_are_ordered_by_net_amount(self):
        rows = []
        for buyer, seller, amount in (
            ("A", "X", 100), ("B", "X", 60),
            ("Y", "C", 90), ("Y", "D", 30),
            # Two-sided flow reverses gross buy and gross sell rankings.
            ("C", "Y", 80), ("X", "A", 90),
        ):
            rows.extend([
                self.party("2026-12-01", "buy", buyer, amount),
                self.party("2026-12-01", "sell", seller, amount),
            ])
        daily = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]["1D"]
        self.assertEqual([x["broker_entity_id"] for x in daily["top_net_buyers"][:3]],
                         ["B", "Y", "A"])
        self.assertEqual([x["broker_entity_id"] for x in daily["top_net_sellers"][:3]],
                         ["X", "D", "C"])

    def test_top_three_gross_concentration_uses_verified_gross_amount(self):
        rows = []
        for broker, amount in (("A", 200), ("B", 150), ("C", 100), ("D", 50)):
            rows.extend([
                self.party("2026-12-01", "buy", broker, amount),
                self.party("2026-12-01", "sell", broker, amount),
            ])
        daily = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]["1D"]
        self.assertEqual(daily["gross_amount_verified"], "1000")
        self.assertEqual(daily["top3_gross_concentration_pct"], 90.0)

    def test_amount_observation_and_quantity_coverage_are_separate(self):
        rows = [
            self.party("2026-12-01", "buy", "A", 100),
            self.party("2026-12-01", "sell", None, 900, status="unmapped"),
        ]
        rows[1]["quantity"] = "3"
        daily = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]["1D"]
        self.assertEqual(daily["verified_amount_coverage_pct"], 10.0)
        self.assertEqual(daily["verified_observation_coverage_pct"], 50.0)
        self.assertEqual(daily["verified_quantity_coverage_pct"], 25.0)

    def test_exact_80_percent_amount_coverage_passes_but_79_9_fails(self):
        def make_rows(verified, unresolved):
            return [
                self.party("2026-12-01", "buy", "A", verified),
                self.party("2026-12-01", "sell", None, unresolved, status="unmapped"),
            ]
        passed = broker_footprint_features(make_rows(800, 200), minimum_sessions=1)
        failed = broker_footprint_features(make_rows(799, 201), minimum_sessions=1)
        passed_daily = passed["security_features"]["NABIL"]["1D"]
        failed_daily = failed["security_features"]["NABIL"]["1D"]
        self.assertEqual(passed_daily["verified_amount_coverage_pct"], 80.0)
        self.assertIsNotNone(passed_daily["score"])
        self.assertEqual(failed_daily["verified_amount_coverage_pct"], 79.9)
        self.assertIsNone(failed_daily["score"])

    def test_1d_and_1w_windows_use_exact_latest_observed_sessions(self):
        rows = []
        for day in range(1, 7):
            trade_date = f"2026-12-{day:02d}"
            rows.extend([
                self.party(trade_date, "buy", "A", day * 100),
                self.party(trade_date, "sell", "B", day * 100),
            ])
        result = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]
        self.assertEqual(result["1D"]["observed_sessions"], 1)
        self.assertEqual(result["1D"]["gross_amount_all_identities"], "1200")
        self.assertEqual(result["1W"]["observed_sessions"], 5)
        self.assertEqual(result["1W"]["gross_amount_all_identities"], "4000")

    def test_high_concentration_is_descriptive_not_a_manipulation_finding(self):
        rows = []
        for broker, amount in (("A", 200), ("B", 150), ("C", 100), ("D", 50)):
            rows.extend([
                self.party("2026-12-01", "buy", broker, amount),
                self.party("2026-12-01", "sell", broker, amount),
            ])
        daily = broker_footprint_features(rows, minimum_sessions=1)["security_features"]["NABIL"]["1D"]
        self.assertEqual(daily["top3_gross_concentration_pct"], 90.0)
        self.assertNotIn("manipulation", str(daily).lower())
        self.assertNotIn("circular_trading", daily)


if __name__ == "__main__":
    unittest.main()
