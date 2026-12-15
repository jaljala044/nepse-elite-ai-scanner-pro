import hashlib
import unittest
from app.feature_pipeline import build_feature_snapshot


DIGEST = "d" * 64

def calendar_manifest(days, available_at=None):
    return {
        "manifest_id": "calendar-manifest-v1", "status": "verified_complete",
        "source_id": "nepse-primary-calendar-manifest", "source_payload_sha256": DIGEST,
        "evidence_tier": "primary_exchange", "reviewed": True,
        "expected_session_count": len(days), "session_dates_sha256": hashlib.sha256("\n".join(days).encode("utf-8")).hexdigest(),
        "first_session_date": days[0],
        "last_session_date": days[-1], "available_at": available_at or days[-1] + "T16:00:00Z",
    }


def calendar_evidence(days, available_at=None):
    return [{
        "date": day, "status": "verified", "session_status": "confirmed_open",
        "evidence_id": "session-" + day, "source_id": "nepse-primary-calendar",
        "source_payload_sha256": DIGEST, "evidence_tier": "primary_exchange",
        "reviewed": True, "available_at": available_at or day + "T16:00:00Z",
    } for day in days]


class FeaturePipelineTests(unittest.TestCase):
    def test_runtime_quarantine_withholds_entire_symbol_history(self):
        from unittest.mock import patch
        rows = []
        for symbol in ("AAA", "BBB"):
            for day in ("2026-11-26", "2026-11-28"):
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol,
                    "session_date": day, "available_at": day + "T16:00:00Z",
                    "open": 10, "high": 11, "low": 9, "close": 10,
                    "previous_close": 9, "volume": 100,
                })
        with patch("app.feature_pipeline.runtime_quarantine_keys",
                   return_value=frozenset({("AAA", "2026-11-27")})):
            result = build_feature_snapshot(rows, "2026-11-29T12:00:00Z", ["AAA", "BBB"])
        self.assertEqual(result["quarantined_input_count"], 2)
        self.assertNotIn("AAA", result["security_features"])
        self.assertIn("BBB", result["security_features"])
        self.assertTrue(result["quarantine_checked"])

    def test_future_rows_are_excluded_before_feature_calculation(self):
        rows = [
            {"record_type":"ohlcv","symbol":"AAA","session_date":"2026-11-23",
             "available_at":"2026-11-23T16:00:00Z","close":11,"previous_close":10,"volume":100},
            {"record_type":"ohlcv","symbol":"AAA","session_date":"2026-11-24",
             "available_at":"2026-11-25T16:00:00Z","close":99,"previous_close":11,"volume":9999},
            {"record_type":"broker","available_at":"2026-11-23T16:00:00Z",
             "identity_status":"unmapped","amount":500,"side":"buy"},
        ]
        result = build_feature_snapshot(rows, "2026-11-24T12:00:00Z", ["AAA","BBB"])
        self.assertEqual(result["excluded_input_count"], 1)
        self.assertEqual(result["security_features"]["AAA"]["close"], 11)
        self.assertEqual(result["market_breadth"]["observed_symbols"], 1)
        self.assertTrue(result["point_in_time_eligible"])
        self.assertEqual(result["interpretation"], "descriptive_only_not_a_trading_signal")



    def test_verified_broker_party_rows_feed_point_in_time_footprint_and_component(self):
        from datetime import date, timedelta
        start = date(2026, 11, 16)
        rows = []
        digest = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
        for i in range(5):
            day = start + timedelta(days=i)
            session = day.isoformat()
            available = session + "T16:00:00Z"
            rows.append({
                "record_type": "ohlcv", "symbol": "AAA", "session_date": session,
                "available_at": available, "open": 100, "high": 102, "low": 99,
                "close": 101, "previous_close": 100, "volume": 1000,
                "source_validation_status": "verified", "source_id": "ohlcv-test",
                "source_payload_sha256": digest, "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear",
            })
            for buyer, seller, amount in (("B1", "B2", "100"), ("B2", "B1", "20")):
                rows.extend([
                    {"record_type": "broker", "available_at": available,
                     "trade_date": session, "symbol": "AAA", "side": "buy",
                     "amount": amount, "quantity": "1", "identity_status": "verified",
                     "broker_entity_id": buyer, "source_broker_code": buyer,
                     "session_calendar_status": "confirmed_open", "floorsheet_coverage_status": "verified_complete",
                     "source_validation_status": "verified", "source_id": "floorsheet-test",
                     "source_payload_sha256": digest},
                    {"record_type": "broker", "available_at": available,
                     "trade_date": session, "symbol": "AAA", "side": "sell",
                     "amount": amount, "quantity": "1", "identity_status": "verified",
                     "broker_entity_id": seller, "source_broker_code": seller,
                     "session_calendar_status": "confirmed_open", "floorsheet_coverage_status": "verified_complete",
                     "source_validation_status": "verified", "source_id": "floorsheet-test",
                     "source_payload_sha256": digest},
                ])
        result = build_feature_snapshot(rows, "2026-11-21T12:00:00Z", ["AAA"],
                                         session_dates=[(start + timedelta(days=i)).isoformat() for i in range(5)],
                                         session_calendar_evidence=calendar_evidence([(start + timedelta(days=i)).isoformat() for i in range(5)]),
                                         session_calendar_manifest=calendar_manifest([(start + timedelta(days=i)).isoformat() for i in range(5)]))
        footprint = result["broker_footprint"]["security_features"]["AAA"]["1W"]
        self.assertEqual(footprint["status"], "observed")
        self.assertEqual(footprint["top_net_buyers"][0]["broker_entity_id"], "B1")
        self.assertIsNotNone(result["component_candidates"]["AAA"]["broker"])
        self.assertEqual(result["broker_footprint"]["as_of_trade_date"], "2026-11-20")

    def test_point_in_time_snapshot_includes_minervini_template(self):
        from datetime import date, timedelta
        start = date(2025, 1, 1)
        rows = []
        for i in range(260):
            session = start + timedelta(days=i)
            close = 100.0 + i
            rows.append({
                "record_type": "ohlcv", "symbol": "AAA",
                "session_date": session.isoformat(),
                "available_at": session.isoformat() + "T16:00:00Z",
                "open": close, "high": close + 2, "low": close - 2,
                "close": close, "previous_close": close - 1,
                "volume": 1000, "source_validation_status": "verified", "source_id": "ohlcv-test",
                "source_payload_sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd", "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear",
            })
        result = build_feature_snapshot(
            rows, (start + timedelta(days=260)).isoformat() + "T12:00:00Z", ["AAA"],
            session_dates=[(start + timedelta(days=i)).isoformat() for i in range(260)],
            session_calendar_evidence=calendar_evidence([(start + timedelta(days=i)).isoformat() for i in range(260)]),
            session_calendar_manifest=calendar_manifest([(start + timedelta(days=i)).isoformat() for i in range(260)])
        )
        trend = result["trend_features"]["AAA"]
        self.assertEqual(trend["status"], "observed")
        self.assertEqual(trend["score"], 100)
        self.assertEqual(trend["history_sessions"], 260)
        volume = result["volume_features"]["AAA"]
        self.assertEqual(volume["status"], "observed")
        self.assertEqual(volume["relative_volume"], 1.0)
        wyckoff = result["wyckoff_features"]["AAA"]
        self.assertEqual(wyckoff["status"], "observed")
        self.assertEqual(wyckoff["history_sessions"], 260)
        smc = result["smc_features"]["AAA"]
        self.assertEqual(smc["status"], "observed")
        self.assertEqual(smc["timeframes"]["daily"]["status"], "observed")
        candidates = result["component_candidates"]["AAA"]
        self.assertIsNotNone(candidates["wyckoff"])
        self.assertIsNotNone(candidates["trend"])
        self.assertIsNotNone(candidates["volume"])
        self.assertIsNone(candidates["smc"])
        self.assertIsNone(candidates["relative_strength"])
        self.assertIsNone(candidates["broker"])
        aggregate = result["aggregate_scores"]["AAA"]
        self.assertEqual(aggregate["coverage_pct"], 60.0)
        self.assertEqual(aggregate["stage1_quality"], "UNKNOWN")
        self.assertEqual(aggregate["action"], "NO_TRADE")
        self.assertIn("relative_strength", aggregate["missing_components"])
        self.assertIn("liquidity", aggregate["missing_components"])
        self.assertIn("sector", aggregate["missing_components"])
        self.assertEqual(aggregate["decision_status"], "research_only_fail_closed_stage2_preview")

        bundle = result["component_feature_bundles"]["AAA"]
        self.assertEqual(bundle["wyckoff"]["status"], "observed")
        self.assertEqual(bundle["trend"]["status"], "observed")
        self.assertEqual(bundle["smc"]["status"], "experimental_only")
        self.assertIsNone(bundle["smc"]["score"])
        self.assertEqual(aggregate["component_evidence_status"]["smc"], "experimental_only")
        self.assertIn("smc", aggregate["missing_components"])
        self.assertEqual(aggregate["scoring_source"], "observed_upstream_feature_outputs_only")




    def test_verified_nepse_benchmark_feeds_relative_strength_component(self):
        from datetime import date, timedelta
        start = date(2025, 1, 1)
        rows = []
        digest = "d" * 64
        for i in range(260):
            session = (start + timedelta(days=i)).isoformat()
            available = session + "T16:00:00Z"
            for symbol, rate in (("AAA", 0.8), ("BBB", 0.05)):
                close = 100 + i * rate
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol, "session_date": session,
                    "available_at": available, "open": close, "high": close + 2,
                    "low": close - 2, "close": close, "previous_close": close - rate,
                    "volume": 1000, "source_validation_status": "verified",
                    "source_id": "daily-equity-archive-v1", "source_payload_sha256": digest,
                    "price_basis_status": "verified_unadjusted_no_actions",
                    "corporate_action_status": "clear",
                })
            rows.append({
                "record_type": "index_ohlcv", "index_code": "NEPSE",
                "session_date": session, "available_at": available,
                "close": 100 + i * 0.2, "source_validation_status": "verified",
                "finality_status": "final", "source_id": "nepse-index-final-v1",
                "source_payload_sha256": digest,
            })
        decision_time = (start + timedelta(days=260)).isoformat() + "T12:00:00Z"
        calendar = [(start + timedelta(days=i)).isoformat() for i in range(260)]
        result = build_feature_snapshot(rows, decision_time, ["AAA", "BBB"],
                                         session_dates=calendar,
                                         session_calendar_evidence=calendar_evidence(calendar),
                                         session_calendar_manifest=calendar_manifest(calendar))
        self.assertEqual(result["relative_strength"]["status"], "observed")
        self.assertEqual(result["relative_strength"]["eligible_symbols"], 2)
        self.assertGreater(
            result["component_candidates"]["AAA"]["relative_strength"],
            result["component_candidates"]["BBB"]["relative_strength"],
        )
        self.assertEqual(result["aggregate_scores"]["AAA"]["coverage_pct"], 75.0)
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")


    def test_unverified_input_contracts_withhold_weighted_scores(self):
        rows = [
            {"record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
             "available_at": "2026-11-23T16:00:00Z", "open": 10, "high": 11,
             "low": 9, "close": 10, "previous_close": 9, "volume": 100,
             "source_validation_status": "verified", "source_id": "ohlcv-test",
             "source_payload_sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
             "price_basis_status": "verified_unadjusted_no_actions", "corporate_action_status": "clear"},
            {"record_type": "ohlcv", "symbol": "BBB", "session_date": "2026-11-23",
             "available_at": "2026-11-23T16:00:00Z", "open": 10, "high": 11,
             "low": 9, "close": 10, "previous_close": 9, "volume": 100},
        ]
        result = build_feature_snapshot(rows, "2026-11-24T12:00:00Z", ["AAA", "BBB"],
                                         session_dates=["2026-11-23"],
                                         session_calendar_evidence=calendar_evidence(["2026-11-23"]),
                                         session_calendar_manifest=calendar_manifest(["2026-11-23"]))
        self.assertEqual(result["input_contracts"]["canonical_session_calendar"], "verified")
        self.assertTrue(result["input_contracts"]["canonical_session_calendar_evidence"]["available_as_of_decision_time"])
        self.assertFalse(result["input_contracts"]["ohlcv"]["score_eligible"])
        self.assertNotEqual(result["component_feature_bundles"]["AAA"]["trend"]["status"], "input_contract_unverified")
        self.assertEqual(result["component_feature_bundles"]["BBB"]["trend"]["status"], "input_contract_unverified")
        self.assertIsNone(result["component_candidates"]["BBB"]["trend"])
        self.assertFalse(result["input_contracts"]["broker_floorsheet"]["score_eligible"])
        self.assertFalse(result["input_contracts"]["sector_membership"]["score_eligible"])


    def test_unprovenanced_or_future_session_calendar_cannot_admit_scores(self):
        rows = [{
            "record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
            "available_at": "2026-11-23T16:00:00Z", "open": 10, "high": 11,
            "low": 9, "close": 10, "previous_close": 9, "volume": 100,
            "source_validation_status": "verified", "source_id": "ohlcv-test",
            "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
            "corporate_action_status": "clear",
        }]
        dates = ["2026-11-23"]
        missing = build_feature_snapshot(rows, "2026-11-24T12:00:00Z", ["AAA"], session_dates=dates)
        self.assertEqual(missing["input_contracts"]["canonical_session_calendar"], "unavailable_or_invalid")
        self.assertFalse(missing["input_contracts"]["ohlcv"]["score_eligible"])
        self.assertEqual(missing["component_feature_bundles"]["AAA"]["trend"]["status"], "input_contract_unverified")

        future_evidence = calendar_evidence(dates, available_at="2026-11-24T13:00:00Z")
        future = build_feature_snapshot(rows, "2026-11-24T12:00:00Z", ["AAA"],
                                        session_dates=dates, session_calendar_evidence=future_evidence,
                                        session_calendar_manifest=calendar_manifest(dates))
        self.assertEqual(future["input_contracts"]["canonical_session_calendar"], "unavailable_or_invalid")
        self.assertEqual(future["input_contracts"]["canonical_session_calendar_evidence"]["reason"],
                         "session_evidence_0_not_available_as_of_cutoff")
        self.assertFalse(future["input_contracts"]["ohlcv"]["score_eligible"])

    def test_date_evidence_without_complete_calendar_manifest_is_rejected(self):
        rows = [{
            "record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
            "available_at": "2026-11-23T16:00:00Z", "open": 10, "high": 11,
            "low": 9, "close": 10, "previous_close": 9, "volume": 100,
            "source_validation_status": "verified", "source_id": "ohlcv-test",
            "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
            "corporate_action_status": "clear",
        }]
        dates = ["2026-11-23"]
        result = build_feature_snapshot(
            rows, "2026-11-24T12:00:00Z", ["AAA"], session_dates=dates,
            session_calendar_evidence=calendar_evidence(dates)
        )
        self.assertEqual(result["input_contracts"]["canonical_session_calendar"], "unavailable_or_invalid")
        self.assertEqual(result["input_contracts"]["canonical_session_calendar_evidence"]["reason"],
                         "complete_session_calendar_manifest_missing")
        self.assertFalse(result["input_contracts"]["ohlcv"]["score_eligible"])

    def test_calendar_manifest_date_hash_mismatch_is_rejected(self):
        dates = ["2026-11-23"]
        manifest = calendar_manifest(dates)
        manifest["session_dates_sha256"] = "0" * 64
        result = build_feature_snapshot(
            [], "2026-11-24T12:00:00Z", ["AAA"], session_dates=dates,
            session_calendar_evidence=calendar_evidence(dates), session_calendar_manifest=manifest
        )
        self.assertEqual(result["input_contracts"]["canonical_session_calendar"], "unavailable_or_invalid")

    def test_independently_corroborated_secondary_calendar_evidence_is_accepted(self):
        rows = [{
            "record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
            "available_at": "2026-11-23T16:00:00Z", "open": 10, "high": 11,
            "low": 9, "close": 10, "previous_close": 9, "volume": 100,
            "source_validation_status": "verified", "source_id": "ohlcv-test",
            "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
            "corporate_action_status": "clear",
        }]
        dates = ["2026-11-23"]
        evidence = calendar_evidence(dates)
        evidence[0].update({
            "evidence_tier": "independent_secondary",
            "independent_lineage_ids": ["lineage-a", "lineage-b"],
            "corroborating_source_ids": ["sharesansar", "arthabazar"],
            "corroborating_payload_sha256s": ["a" * 64, "b" * 64],
        })
        manifest = calendar_manifest(dates)
        manifest.update({
            "evidence_tier": "independent_secondary",
            "independent_lineage_ids": ["lineage-a", "lineage-b"],
            "corroborating_source_ids": ["sharesansar", "arthabazar"],
            "corroborating_payload_sha256s": ["a" * 64, "b" * 64],
        })
        result = build_feature_snapshot(
            rows, "2026-11-24T12:00:00Z", ["AAA"], session_dates=dates,
            session_calendar_evidence=evidence, session_calendar_manifest=manifest
        )
        self.assertEqual(result["input_contracts"]["canonical_session_calendar"], "verified")
        self.assertEqual(result["input_contracts"]["canonical_session_calendar_evidence"]["evidence_tier"],
                         "independent_secondary")

        evidence[0]["independent_lineage_ids"] = ["lineage-a"]
        rejected = build_feature_snapshot(
            rows, "2026-11-24T12:00:00Z", ["AAA"], session_dates=dates,
            session_calendar_evidence=evidence, session_calendar_manifest=manifest
        )
        self.assertEqual(rejected["input_contracts"]["canonical_session_calendar"], "unavailable_or_invalid")

    def test_future_dated_price_is_excluded_even_if_available_timestamp_is_early(self):
        rows = [
            {"record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
             "available_at": "2026-11-23T16:00:00Z", "open": 10, "high": 11,
             "low": 9, "close": 10, "previous_close": 9, "volume": 100,
             "source_validation_status": "verified", "source_id": "ohlcv-test",
             "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
             "corporate_action_status": "clear"},
            {"record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-25",
             "available_at": "2026-11-23T17:00:00Z", "open": 900, "high": 999,
             "low": 800, "close": 950, "previous_close": 10, "volume": 99999,
             "source_validation_status": "verified", "source_id": "ohlcv-test",
             "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
             "corporate_action_status": "clear"},
        ]
        result = build_feature_snapshot(
            rows, "2026-11-24T12:00:00Z", ["AAA"], session_dates=["2026-11-23"],
            session_calendar_evidence=calendar_evidence(["2026-11-23"]),
            session_calendar_manifest=calendar_manifest(["2026-11-23"])
        )
        self.assertEqual(result["security_features"]["AAA"]["close"], 10)
        self.assertFalse(result["input_contracts"]["ohlcv"]["score_eligible"])
        self.assertEqual(result["input_contracts"]["ohlcv"]["exclusions"][0]["reason"],
                         "future_session_after_decision_cutoff")

    def test_quarantine_marker_withholds_broker_rows_and_ohlcv_for_symbol(self):
        from unittest.mock import patch
        rows = [
            {"record_type":"ohlcv","symbol":"AAA","session_date":"2026-11-26",
             "available_at":"2026-11-26T16:00:00Z","open":10,"high":11,"low":9,
             "close":10,"previous_close":9,"volume":100,"row_status":"quarantined"},
            {"record_type":"ohlcv","symbol":"AAA","session_date":"2026-11-28",
             "available_at":"2026-11-28T16:00:00Z","open":10,"high":11,"low":9,
             "close":10,"previous_close":9,"volume":100},
            {"record_type":"ohlcv","symbol":"BBB","session_date":"2026-11-28",
             "available_at":"2026-11-28T16:00:00Z","open":10,"high":11,"low":9,
             "close":10,"previous_close":9,"volume":100},
            {"record_type":"broker","symbol":"AAA","trade_date":"2026-11-28",
             "available_at":"2026-11-28T16:00:00Z","side":"buy","amount":100,
             "quantity":1,"identity_status":"verified","broker_entity_id":"B1",
             "session_calendar_status":"confirmed_open",
             "floorsheet_coverage_status":"verified_complete",
             "source_validation_status":"verified","source_id":"test",
             "source_payload_sha256":"d"*64},
        ]
        with patch("app.feature_pipeline.runtime_quarantine_keys", return_value=None):
            result = build_feature_snapshot(rows, "2026-11-29T12:00:00Z", ["AAA","BBB"])
        self.assertNotIn("AAA", result["security_features"])
        self.assertIn("BBB", result["security_features"])
        self.assertEqual(result["quarantined_input_count"], 3)


    def test_invalid_symbol_feature_input_does_not_abort_other_symbol_diagnostics(self):
        from unittest.mock import patch

        rows = [
            {
                "record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
                "available_at": "2026-11-23T16:00:00Z",
                "close": True, "high": 11, "low": 9, "previous_close": 9, "volume": 100,
                # Deliberately missing open: the invalid boolean close must be
                # contained for AAA without aborting the complete snapshot.
            },
            {
                "record_type": "ohlcv", "symbol": "BBB", "session_date": "2026-11-23",
                "available_at": "2026-11-23T16:00:00Z",
                "open": 10, "high": 11, "low": 9, "close": 10,
                "previous_close": 9, "volume": 100,
            },
        ]
        with patch("app.feature_pipeline.runtime_quarantine_keys", return_value=None):
            result = build_feature_snapshot(
                rows, "2026-11-24T12:00:00Z", ["AAA", "BBB"]
            )

        self.assertIn("AAA", result["security_features"])
        self.assertIn("BBB", result["security_features"])
        self.assertEqual(result["security_features"]["AAA"]["status"], "insufficient_evidence")
        self.assertEqual(result["security_features"]["AAA"]["reason"], "invalid_input")
        self.assertEqual(
            result["feature_input_failures"]["AAA"][0]["error_type"],
            "boolean_numeric_value",
        )
        self.assertNotIn("BBB", result["feature_input_failures"])
        self.assertEqual(result["market_breadth"]["observed_symbols"], 1)
        self.assertEqual(result["market_breadth"]["eligible_symbols"], 2)
        self.assertEqual(result["market_breadth"]["status"], "insufficient_coverage")
        self.assertIsNone(result["component_candidates"]["AAA"]["trend"])
        self.assertEqual(
            result["component_feature_bundles"]["AAA"]["trend"]["status"],
            "insufficient_evidence",
        )
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")


    def test_boolean_volume_is_contained_to_affected_symbol(self):
        from unittest.mock import patch

        rows = [
            {
                "record_type": "ohlcv", "symbol": "AAA", "session_date": "2026-11-23",
                "available_at": "2026-11-23T16:00:00Z",
                "open": 10, "high": 11, "low": 9, "close": 10,
                "previous_close": 9, "volume": True,
            },
            {
                "record_type": "ohlcv", "symbol": "BBB", "session_date": "2026-11-23",
                "available_at": "2026-11-23T16:00:00Z",
                "open": 10, "high": 11, "low": 9, "close": 10,
                "previous_close": 9, "volume": 100,
            },
        ]
        with patch("app.feature_pipeline.runtime_quarantine_keys", return_value=None):
            result = build_feature_snapshot(
                rows, "2026-11-24T12:00:00Z", ["AAA", "BBB"]
            )

        self.assertEqual(
            result["feature_input_failures"]["AAA"][0]["fields"], ["volume"]
        )
        self.assertNotIn("BBB", result["feature_input_failures"])
        self.assertEqual(result["security_features"]["AAA"]["reason"], "invalid_input")
        self.assertIn("BBB", result["security_features"])
        self.assertEqual(result["market_breadth"]["observed_symbols"], 1)
        self.assertEqual(result["market_breadth"]["status"], "insufficient_coverage")
        self.assertIsNone(result["component_candidates"]["AAA"]["volume"])
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")



    def test_late_producer_failure_clears_diagnostics_and_peer_inputs(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        dates = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(260)]
        rows = []
        for day in dates:
            for symbol in (" AAA ", "BBB"):
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                    "available_at": day + "T16:00:00Z",
                    "open": 100, "high": 102, "low": 98, "close": 100,
                    "previous_close": 100, "volume": 1000,
                    "source_validation_status": "verified", "source_id": "test",
                    "source_payload_sha256": DIGEST,
                    "price_basis_status": "verified_unadjusted_no_actions",
                    "corporate_action_status": "clear",
                })
        rows[-2]["open"] = -1
        from app import feature_pipeline as pipeline
        with patch.object(pipeline, "runtime_quarantine_keys", return_value=None), \
             patch.object(pipeline, "relative_strength_universe", wraps=pipeline.relative_strength_universe) as rs, \
             patch.object(pipeline, "sector_strength_features", return_value={"sectors": {}}) as sector, \
             patch.object(pipeline, "liquidity_tradability_features", return_value={"symbols": {}}) as liquidity:
            result = build_feature_snapshot(
                rows, "2026-01-01T12:00:00Z", ["AAA", "BBB"],
                sector_membership={}, expected_sector_members={"X": ["AAA", "BBB"]},
                session_dates=dates, session_calendar_evidence=calendar_evidence(dates),
                session_calendar_manifest=calendar_manifest(dates))
        self.assertIn("AAA", result["feature_input_failures"])
        self.assertNotIn(" AAA ", result["feature_input_failures"])
        self.assertNotIn("BBB", result["feature_input_failures"])
        self.assertFalse(result["input_contracts"]["ohlcv"]["symbols"]["AAA"]["score_eligible"])
        for feature in ("security_features", "trend_features", "volume_features", "wyckoff_features", "smc_features"):
            self.assertEqual(result[feature]["AAA"]["status"], "insufficient_evidence")
            self.assertIsNone(result[feature]["AAA"]["score"])
            self.assertIn("BBB", result[feature])
        self.assertEqual(set(rs.call_args.args[0]), {"BBB"})
        self.assertEqual(rs.call_args.kwargs["expected_symbols"], ["AAA", "BBB"])
        for call in (sector, liquidity):
            self.assertEqual({row["symbol"] for row in call.call_args.args[0]}, {"BBB"})
        self.assertEqual(liquidity.call_args.kwargs["expected_symbols"], ["AAA", "BBB"])
        self.assertEqual(sector.call_args.kwargs["expected_sector_members"], {"X": ["AAA", "BBB"]})
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")


    def test_sector_scores_isolate_unrelated_invalid_symbol_but_not_constituent(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        dates = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(130)]
        members = {"X": ["AAA"], "Y": ["BBB"]}
        membership = {
            symbol: {"sector_code": sector, "status": "verified", "as_of_status": "verified",
                     "effective_from": dates[0], "source_id": "test", "source_payload_sha256": DIGEST}
            for sector, symbols in members.items() for symbol in symbols
        }
        rows = []
        for i, day in enumerate(dates):
            for symbol, slope in (("AAA", 0.1), ("BBB", 0.2), ("CCC", 0.0)):
                close = 100 + i * slope
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                    "available_at": day + "T16:00:00Z", "open": close, "high": close + 1,
                    "low": close - 1, "close": close, "previous_close": close, "volume": 1000,
                    "source_validation_status": "verified", "source_id": "test",
                    "source_payload_sha256": DIGEST,
                    "price_basis_status": "verified_unadjusted_no_actions", "corporate_action_status": "clear",
                })
        def snapshot(data):
            with patch("app.feature_pipeline.runtime_quarantine_keys", return_value=None):
                return build_feature_snapshot(
                    data, "2026-01-01T12:00:00Z", ["AAA", "BBB", "CCC"],
                    sector_membership=membership, expected_sector_members=members,
                    session_dates=dates, session_calendar_evidence=calendar_evidence(dates),
                    session_calendar_manifest=calendar_manifest(dates))
        baseline = snapshot(rows)
        self.assertIsNotNone(baseline["component_candidates"]["AAA"]["sector"])
        for field, value in (("previous_close", True), ("source_validation_status", "unverified")):
            with self.subTest(field=field):
                unrelated = [dict(row) for row in rows]
                unrelated[-1][field] = value
                isolated = snapshot(unrelated)
                self.assertFalse(isolated["input_contracts"]["ohlcv"]["score_eligible"])
                for symbol in ("AAA", "BBB"):
                    self.assertEqual(isolated["component_candidates"][symbol]["sector"],
                                     baseline["component_candidates"][symbol]["sector"])
                self.assertIsNone(isolated["component_candidates"]["CCC"]["sector"])
                constituent = [dict(row) for row in rows]
                constituent[-2][field] = value
                blocked = snapshot(constituent)
                self.assertIsNone(blocked["component_candidates"]["AAA"]["sector"])
                self.assertIsNone(blocked["component_candidates"]["BBB"]["sector"])
                self.assertEqual(blocked["aggregate_scores"]["AAA"]["action"], "NO_TRADE")


if __name__ == "__main__":
    unittest.main()
