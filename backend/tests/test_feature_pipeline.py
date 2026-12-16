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
    def test_exact_symbol_footprints_remain_separate_after_normalization(self):
        rows = []
        for symbol, day, close in (("AAA", "2026-11-26", 10), (" AAA ", "2026-11-27", 12)):
            rows.append({
                "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                "available_at": day + "T16:00:00Z", "open": close, "high": close + 1,
                "low": close - 1, "close": close, "previous_close": close - 1,
                "volume": 100,
            })
        result = build_feature_snapshot(rows, "2026-11-28T12:00:00Z", ["AAA"])
        self.assertIn("AAA", result["security_features"])
        self.assertIn(" AAA ", result["security_features"])
        self.assertNotEqual(result["security_features"]["AAA"]["close"],
                            result["security_features"][" AAA "]["close"])

    def test_future_dated_raw_row_does_not_suppress_scoped_breakout_eligibility(self):
        from datetime import date, timedelta
        start = date(2026, 11, 16)
        days = [(start + timedelta(days=i)).isoformat() for i in range(5)]
        rows = []
        for day in days:
            rows.append({
                "record_type": "ohlcv", "symbol": "AAA", "session_date": day,
                "available_at": day + "T16:00:00Z", "open": 100, "high": 102,
                "low": 99, "close": 101, "previous_close": 100, "volume": 1000,
                "source_validation_status": "verified", "source_id": "ohlcv-test",
                "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear", "completed": True,
            })
        future = (start + timedelta(days=6)).isoformat()
        rows.append({
            **rows[-1], "session_date": future, "available_at": (start + timedelta(days=5)).isoformat() + "T10:00:00Z",
        })
        result = build_feature_snapshot(
            rows, (start + timedelta(days=5)).isoformat() + "T12:00:00Z", ["AAA"],
            session_dates=days, session_calendar_evidence=calendar_evidence(days),
            session_calendar_manifest=calendar_manifest(days),
        )
        breakout = result["failed_breakout_features"]["AAA"]
        self.assertNotEqual(breakout.get("reason"), "eligibility_unverified")

    def test_normalized_same_session_duplicates_reach_breakout_validation(self):
        day = "2026-11-23"
        rows = []
        for symbol in ("AAA", " AAA "):
            rows.append({
                "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                "available_at": day + "T16:00:00Z", "open": 100, "high": 102,
                "low": 99, "close": 101, "previous_close": 100, "volume": 1000,
                "source_validation_status": "verified", "source_id": "ohlcv-test",
                "source_payload_sha256": DIGEST, "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear", "completed": True,
            })
        result = build_feature_snapshot(
            rows, "2026-11-24T12:00:00Z", ["AAA"],
            session_dates=[day], session_calendar_evidence=calendar_evidence([day]),
            session_calendar_manifest=calendar_manifest([day]),
        )
        breakout = result["failed_breakout_features"]["AAA"]
        self.assertEqual(breakout.get("reason"), "invalid_input")
        self.assertIn("Duplicate session date", breakout.get("detail", ""))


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



class SectorMembershipPITTests(unittest.TestCase):
    def snapshot(self, *, changes=None, expected=None, extra=None,
                 session_count=127, effective_from_index=0):
        from datetime import date, timedelta
        from unittest.mock import patch
        day = "2026-11-23"
        cutoff = "2026-11-23T17:00:00Z"
        start = date.fromisoformat(day) - timedelta(days=session_count - 1)
        days = [(start + timedelta(days=i)).isoformat() for i in range(session_count)]
        record = {
            "status": "verified", "as_of_status": "verified",
            "sector_code": "BANK", "effective_from": days[effective_from_index],
            "effective_to": day, "available_at": cutoff,
            "source_id": "synthetic-sector", "source_payload_sha256": DIGEST,
        }
        record.update(changes or {})
        membership = {"AAA": record, **(extra or {})}
        rows = [{
            "record_type": "ohlcv", "symbol": "AAA", "session_date": session,
            "available_at": session + "T16:00:00Z", "open": 10, "high": 11,
            "low": 9, "close": 10, "previous_close": 9, "volume": 100,
            "source_validation_status": "verified", "source_id": "synthetic-price",
            "source_payload_sha256": DIGEST,
            "price_basis_status": "verified_unadjusted_no_actions",
            "corporate_action_status": "clear",
        } for session in days]
        with patch("app.feature_pipeline.sector_strength_features",
                   return_value={"status": "observed", "sectors": {"BANK": {
                       "score": 75, "score_status": "observed"}}}) as calc:
            result = build_feature_snapshot(
                rows, cutoff, ["AAA"], sector_membership=membership,
                expected_sector_members=expected if expected is not None else {"BANK": ["AAA"]},
                session_dates=days, session_calendar_evidence=calendar_evidence(days),
                session_calendar_manifest=calendar_manifest(days),
            )
        return result, calc

    def assert_withheld(self, **kwargs):
        result, calc = self.snapshot(**kwargs)
        self.assertFalse(result["input_contracts"]["sector_membership"]["score_eligible"])
        self.assertEqual(result["sector_strength"]["sectors"], {})
        self.assertIsNone(result["component_candidates"]["AAA"]["sector"])
        self.assertIsNone(result["component_feature_bundles"]["AAA"]["sector"]["sector_code"])
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")
        calc.assert_not_called()

    def test_missing_availability(self):
        self.assert_withheld(changes={"available_at": None})

    def test_invalid_availability(self):
        for value in ("", "invalid", "2026-11-23T16:00:00", 123):
            with self.subTest(value=value):
                self.assert_withheld(changes={"available_at": value})

    def test_future_availability(self):
        self.assert_withheld(changes={"available_at": "2026-11-23T17:00:00.000001Z"})

    def test_exact_cutoff_and_full_window_effective_boundaries(self):
        result, calc = self.snapshot()
        self.assertTrue(result["input_contracts"]["sector_membership"]["score_eligible"])
        self.assertEqual(result["component_candidates"]["AAA"]["sector"], 75)
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")
        calc.assert_called_once()

    def test_equivalent_timezone_offset(self):
        result, _ = self.snapshot(changes={"available_at": "2026-11-23T22:45:00+05:45"})
        self.assertTrue(result["input_contracts"]["sector_membership"]["score_eligible"])

    def test_effective_dates_outside_session(self):
        for changes in ({"effective_from": "2026-11-24"},
                        {"effective_to": "2026-11-22"}, {"effective_to": ""}):
            with self.subTest(changes=changes):
                self.assert_withheld(changes=changes)

    def test_membership_starting_inside_six_month_window_is_withheld(self):
        result, calc = self.snapshot(effective_from_index=1)
        self.assertFalse(result["input_contracts"]["sector_membership"]["score_eligible"])
        self.assertEqual(result["input_contracts"]["sector_membership"]["reason"],
                         "membership_not_valid_for_full_sector_window:AAA")
        self.assertEqual(result["sector_strength"]["status"], "insufficient_evidence")
        self.assertIsNone(result["component_candidates"]["AAA"]["sector"])
        calc.assert_not_called()

    def test_short_calendar_is_withheld(self):
        result, calc = self.snapshot(session_count=126)
        self.assertFalse(result["input_contracts"]["sector_membership"]["score_eligible"])
        self.assertEqual(result["input_contracts"]["sector_membership"]["reason"],
                         "canonical_session_calendar_too_short_for_sector_membership_window")
        calc.assert_not_called()

    def test_wrong_sector(self):
        self.assert_withheld(changes={"sector_code": "HYDRO"})

    def test_non_string_digest_cannot_pass_sector_membership_provenance(self):
        self.assert_withheld(changes={"source_payload_sha256": 10**63})

    def test_duplicate_cross_sector_member(self):
        self.assert_withheld(expected={"BANK": ["AAA"], "HYDRO": ["aaa"]})

    def test_malformed_expected_members(self):
        for expected in ({"BANK": "AAA"}, {"BANK": []}, {"BANK": [None]}):
            with self.subTest(expected=expected):
                self.assert_withheld(expected=expected)

    def test_unlisted_alias_cannot_override_admitted_mapping(self):
        result, calc = self.snapshot(extra={"aaa": {"sector_code": "HYDRO"}})
        self.assertTrue(result["input_contracts"]["sector_membership"]["score_eligible"])
        self.assertEqual(set(calc.call_args.kwargs["sector_membership"]), {"AAA"})



class FailedBreakoutPipelineTests(unittest.TestCase):
    def fixture(self):
        from datetime import date, timedelta
        values = [(100,101,99,100)] * 2 + [
            (100,110,99,100),(100,104,99,100),(100,103,99,100),
            (110,112,109,111),(112,113,111,112),(109,110,108,109),
        ]
        rows = []
        for i,(o,h,l,c) in enumerate(values):
            day = (date(2026,1,1)+timedelta(days=i)).isoformat()
            rows.append(dict(record_type="ohlcv",symbol="AAA",session_date=day,
                             open=o,high=h,low=l,close=c,previous_close=values[max(0,i-1)][3],
                             volume=10000,completed=True,available_at=day+"T16:00:00Z",
                             source_validation_status="verified",source_id="test",
                             source_payload_sha256=DIGEST,
                             price_basis_status="verified_unadjusted_no_actions",
                             corporate_action_status="clear"))
        return rows

    def scan(self, rows, days=None, verified=True):
        days = days or sorted({r["session_date"] for r in rows})
        return build_feature_snapshot(
            rows,days[-1]+"T17:00:00Z",["AAA"],
            session_dates=days,
            session_calendar_evidence=calendar_evidence(days) if verified else None,
            session_calendar_manifest=calendar_manifest(days) if verified else None,
        )

    def test_breakout_research_output_isolated_from_score(self):
        result = self.scan(self.fixture())
        output = result["failed_breakout_features"]["AAA"]
        self.assertEqual(output["status"],"research_only")
        self.assertEqual(output["candidates"][0]["state"],"failure_confirmed")
        self.assertIsNone(output["production_score"])
        self.assertFalse(output["recommendation_enabled"])
        self.assertNotIn("failed_breakout",result["component_candidates"]["AAA"])
        self.assertIsNone(result["component_candidates"]["AAA"]["smc"])
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"],"NO_TRADE")

    def test_padded_symbol_breakout_matches_normalized_eligibility(self):
        rows = self.fixture()
        expected = self.scan(rows)["failed_breakout_features"]["AAA"]
        rows[5]["symbol"] = " AAA "
        result = self.scan(rows)
        self.assertEqual(result["failed_breakout_features"], {"AAA": expected})
        self.assertEqual(expected["candidates"][0]["state"], "failure_confirmed")
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")

    def test_missing_completion_is_not_promoted_by_price_contract(self):
        rows = self.fixture()
        del rows[-1]["completed"]
        output = self.scan(rows)["failed_breakout_features"]["AAA"]
        self.assertEqual(output["status"],"unavailable")

    def test_unverified_price_and_calendar_block_breakout(self):
        rows = self.fixture()
        self.assertEqual(self.scan(rows,verified=False)["failed_breakout_features"]["AAA"]["reason"],
                         "eligibility_unverified")
        rows[-1]["source_validation_status"] = "unverified"
        self.assertEqual(self.scan(rows)["failed_breakout_features"]["AAA"]["reason"],
                         "eligibility_unverified")

    def test_missing_session_and_stale_last_candle_block_breakout(self):
        rows = self.fixture()
        days = [r["session_date"] for r in rows]
        self.assertEqual(self.scan(rows[:3]+rows[4:],days)["failed_breakout_features"]["AAA"]["reason"],
                         "calendar_coverage_mismatch")
        self.assertEqual(self.scan(rows[:-1],days)["failed_breakout_features"]["AAA"]["reason"],
                         "missing_current_session")

    def test_future_price_cannot_change_observable_breakout(self):
        rows = self.fixture()
        days = [r["session_date"] for r in rows]
        expected = self.scan(rows)["failed_breakout_features"]["AAA"]
        future = dict(rows[-1],session_date="2026-01-09",available_at="2026-01-09T16:00:00Z",
                      open=1000,high=1001,low=999,close=1000)
        self.assertEqual(self.scan(rows+[future],days)["failed_breakout_features"]["AAA"],expected)

    def test_quarantine_gap_blocks_entire_symbol(self):
        from unittest.mock import patch
        rows = self.fixture()
        with patch("app.feature_pipeline.runtime_quarantine_keys",
                   return_value=frozenset({("AAA",rows[3]["session_date"])})):
            result = self.scan(rows)
        self.assertNotIn("AAA",result["failed_breakout_features"])



    def test_liquidity_pipeline_uses_only_quote_records_not_ohlcv(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        start = date(2026, 11, 1)
        rows = []
        digest = "d" * 64
        for i in range(20):
            day = (start + timedelta(days=i)).isoformat()
            for symbol in ("AAA", "BBB"):
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                    "available_at": day + "T16:00:00Z", "open": 100, "high": 102,
                    "low": 99, "close": 101, "previous_close": 100, "volume": 1000,
                    "source_validation_status": "verified", "source_id": "ohlcv-test",
                    "source_payload_sha256": digest,
                    "price_basis_status": "verified_unadjusted_no_actions",
                    "corporate_action_status": "clear",
                })
        quote = {
            "record_type": "liquidity_quote", "symbol": "AAA",
            "session_date": "2026-11-20", "available_at": "2026-11-20T16:30:00Z",
            "observed_at": "2026-11-20T15:00:00Z", "turnover": 1000,
            "trade_count": 10, "best_bid": 99, "best_ask": 101,
            "bid_depth": 500, "ask_depth": 400,
            "source_validation_status": "verified", "source_id": "book-test",
            "source_payload_sha256": digest,
        }
        rows.append(quote)
        malformed_quote = dict(quote, symbol="BBB", available_at="not-a-timestamp")
        malformed_identity_quote = dict(quote, symbol="BBB", record_id="")
        rows.extend((malformed_quote, malformed_identity_quote))
        from app.liquidity_features import LiquidityQuoteValidationError
        with patch("app.feature_pipeline.validate_verified_session_calendar",
                   return_value=(True, set((start + timedelta(days=i)).isoformat() for i in range(20)),
                                 {"status": "verified"})), \
             patch("app.feature_pipeline.runtime_quarantine_keys", return_value=frozenset()), \
             patch("app.feature_pipeline.liquidity_tradability_features",
                   side_effect=LiquidityQuoteValidationError("crossed order book")) as liquidity:
            result = build_feature_snapshot(
                rows, "2026-11-20T17:00:00Z", ["AAA", "BBB"],
                session_dates=[(start + timedelta(days=i)).isoformat() for i in range(20)],
            )
        self.assertEqual(liquidity.call_args.args[0], [quote])
        self.assertEqual(liquidity.call_args.kwargs["decision_time"], "2026-11-20T17:00:00Z")
        self.assertEqual(liquidity.call_args.kwargs["eligible_symbols"], ["AAA", "BBB"])
        self.assertEqual(result["liquidity_tradability"]["reason"],
                         "authenticated_quote_source_adapter_not_connected")
        self.assertEqual(result["liquidity_tradability"]["diagnostic_calculation_reason"],
                         "quote_validation_failed")
        self.assertIn("AAA", result["security_features"])
        self.assertEqual(result["input_contracts"]["liquidity_quotes"]["input_rows"], 3)
        self.assertEqual(result["input_contracts"]["liquidity_quotes"]["as_of_rows"], 1)
        self.assertEqual(result["input_contracts"]["liquidity_quotes"]["excluded_rows"], 2)
        self.assertEqual(result["input_contracts"]["liquidity_quotes"]["pre_calculation_excluded_rows"], 2)
        self.assertEqual(result["input_contracts"]["liquidity_quotes"]["diagnostic_rejected_rows"], 0)
        self.assertEqual(result["excluded_input_count"], 2)
        self.assertEqual(
            {item["reason"] for item in result["input_contracts"]["liquidity_quotes"]["exclusions"]},
            {"invalid_quote_available_at", "invalid_quote_record_id"},
        )
        self.assertFalse(result["input_contracts"]["liquidity_quotes"]["score_eligible"])


    def test_extreme_quote_timezone_overflow_preserves_feature_snapshot(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        start = date(2026, 11, 1)
        days = [(start + timedelta(days=i)).isoformat() for i in range(20)]
        digest = "d" * 64
        rows = []
        for day in days:
            for symbol in ("AAA", "BBB"):
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                    "available_at": day + "T16:00:00Z", "open": 100, "high": 102,
                    "low": 99, "close": 101, "previous_close": 100, "volume": 1000,
                    "source_validation_status": "verified", "source_id": "ohlcv-test",
                    "source_payload_sha256": digest,
                    "price_basis_status": "verified_unadjusted_no_actions",
                    "corporate_action_status": "clear",
                })
        quote = {
            "record_type": "liquidity_quote", "symbol": "AAA",
            "session_date": days[-1], "available_at": days[-1] + "T16:30:00Z",
            "observed_at": days[-1] + "T15:00:00Z", "turnover": 1000,
            "trade_count": 10, "best_bid": 99, "best_ask": 101,
            "bid_depth": 500, "ask_depth": 400,
            "source_validation_status": "verified", "source_id": "book-test",
            "source_payload_sha256": digest,
        }
        overflow_quote = dict(
            quote, symbol="BBB",
            available_at="0001-01-01T00:00:00+23:59",
            observed_at=days[-1] + "T15:00:00Z",
        )
        rows.extend((quote, overflow_quote))
        with patch("app.feature_pipeline.validate_verified_session_calendar",
                   return_value=(True, set(days), {"status": "verified"})), \
             patch("app.feature_pipeline.runtime_quarantine_keys", return_value=frozenset()):
            result = build_feature_snapshot(
                rows, days[-1] + "T17:00:00Z", ["AAA", "BBB"], session_dates=days,
            )
        self.assertIn("AAA", result["security_features"])
        self.assertIn("BBB", result["security_features"])
        quote_contract = result["input_contracts"]["liquidity_quotes"]
        self.assertEqual(quote_contract["pre_calculation_excluded_rows"], 1)
        self.assertEqual(quote_contract["diagnostic_rejection_counts"], {})
        self.assertEqual(
            [item["reason"] for item in quote_contract["exclusions"]],
            ["unrepresentable_quote_available_at"],
        )
        self.assertEqual(result["excluded_input_count"], 1)
        self.assertFalse(quote_contract["score_eligible"])
        self.assertIsNone(result["component_candidates"]["AAA"]["liquidity"])
        self.assertIsNone(result["component_candidates"]["BBB"]["liquidity"])

    def test_quarantined_price_history_is_removed_from_liquidity_ranking_cohort(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        start = date(2026, 11, 1)
        days = [(start + timedelta(days=i)).isoformat() for i in range(20)]
        symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
        digest = "e" * 64
        rows = []
        for day in days:
            for symbol in symbols:
                rows.append({
                    "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                    "available_at": day + "T16:00:00Z", "open": 100, "high": 102,
                    "low": 99, "close": 101, "previous_close": 100, "volume": 1000,
                    "source_validation_status": "verified", "source_id": "ohlcv-test",
                    "source_payload_sha256": digest,
                    "price_basis_status": "verified_unadjusted_no_actions",
                    "corporate_action_status": "clear",
                })
                rows.append({
                    "record_type": "liquidity_quote", "symbol": symbol, "session_date": day,
                    "available_at": day + "T16:30:00Z", "observed_at": day + "T15:00:00Z",
                    "turnover": 1000, "trade_count": 10, "best_bid": 99, "best_ask": 101,
                    "bid_depth": 500, "ask_depth": 400,
                    "source_validation_status": "verified", "source_id": "book-test",
                    "source_payload_sha256": digest,
                })
        blocked_session = days[10]
        diagnostic_symbols = {
            symbol: {"status": "observed", "score_status": "observed",
                     "score": 90, "observed_sessions": 20, "required_sessions": 20}
            for symbol in symbols if symbol != "AAA"
        }
        with patch("app.feature_pipeline.validate_verified_session_calendar",
                   return_value=(True, set(days), {"status": "verified"})), \
             patch("app.feature_pipeline.runtime_quarantine_keys",
                   return_value=frozenset({("AAA", blocked_session)})), \
             patch("app.feature_pipeline.liquidity_tradability_features",
                   return_value={"status": "observed", "reason": None,
                                 "expected_symbols": 5, "observed_symbols": 4,
                                 "universe_coverage_pct": 80.0,
                                 "symbols": diagnostic_symbols}) as liquidity:
            result = build_feature_snapshot(
                rows, "2026-11-20T17:00:00Z", symbols, session_dates=days,
            )
        self.assertEqual(liquidity.call_args.kwargs["eligible_symbols"], ["BBB", "CCC", "DDD", "EEE"])
        self.assertEqual(liquidity.call_args.kwargs["expected_symbols"], symbols)
        self.assertEqual({row["symbol"] for row in liquidity.call_args.args[0]},
                         {"BBB", "CCC", "DDD", "EEE"})
        self.assertEqual(len(liquidity.call_args.args[0]), 80)
        contract = result["input_contracts"]["liquidity_quotes"]
        self.assertEqual(contract["ranking_cohort_symbols"], ["BBB", "CCC", "DDD", "EEE"])
        self.assertEqual(contract["excluded_price_unverified_symbols"], ["AAA"])
        self.assertEqual(contract["as_of_rows"], 80)
        self.assertEqual(contract["excluded_rows"], 20)
        self.assertFalse(contract["score_eligible"])
        self.assertEqual(contract["reason"], "authenticated_quote_source_adapter_not_connected")
        self.assertEqual(result["liquidity_tradability"]["diagnostic_calculation_status"], "observed")
        self.assertEqual(result["liquidity_tradability"]["reason"],
                         "authenticated_quote_source_adapter_not_connected")
        self.assertNotIn("AAA", result["security_features"])
        self.assertIsNone(result["component_candidates"]["BBB"]["liquidity"])
        self.assertEqual(result["component_feature_bundles"]["BBB"]["liquidity"]["reason"],
                         "authenticated_quote_source_adapter_not_connected")


class BooleanOHLCVIsolationTests(unittest.TestCase):
    def test_boolean_input_withholds_only_affected_symbol(self):
        day = "2026-11-23"
        cutoff = "2026-11-23T17:00:00Z"
        rows = []
        for symbol, open_value in (("AAA", True), ("BBB", 10)):
            rows.append({
                "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                "available_at": day + "T16:00:00Z", "open": open_value,
                "high": 11, "low": 9, "close": 10, "previous_close": 9,
                "volume": 100, "source_validation_status": "verified",
                "source_id": "synthetic-price", "source_payload_sha256": DIGEST,
                "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear",
            })
        result = build_feature_snapshot(
            rows, cutoff, ["AAA", "BBB"], session_dates=[day],
            session_calendar_evidence=calendar_evidence([day]),
            session_calendar_manifest=calendar_manifest([day]),
        )
        self.assertEqual(result["feature_input_failures"]["AAA"][0]["error_type"],
                         "boolean_numeric_value")
        self.assertFalse(result["input_contracts"]["ohlcv"]["symbols"]["AAA"]["score_eligible"])
        self.assertEqual(result["aggregate_scores"]["AAA"]["action"], "NO_TRADE")
        self.assertIn("BBB", result["component_candidates"])
        self.assertNotIn("AAA", result["market_breadth"]["symbols"] if "symbols" in result["market_breadth"] else [])
        self.assertEqual(result["input_contracts"]["ohlcv"]["score_eligible"], False)


class SectorIsolationWithInvalidPriceTests(unittest.TestCase):
    def test_one_invalid_symbol_does_not_suppress_other_sector_members(self):
        from datetime import date, timedelta

        session_count = 127
        start = date(2026, 1, 1)
        days = [(start + timedelta(days=i)).isoformat() for i in range(session_count)]
        cutoff = days[-1] + "T17:00:00Z"
        sectors = {
            "BANK": ["AAA", "AAB", "AAC", "AAD", "AAE"],
            "HYDRO": ["HYA", "HYB", "HYC", "HYD", "HYE"],
        }
        membership = {}
        rows = []
        for sector, symbols in sectors.items():
            for offset, symbol in enumerate(symbols):
                membership[symbol] = {
                    "status": "verified", "as_of_status": "verified",
                    "sector_code": sector, "effective_from": days[0],
                    "effective_to": days[-1], "available_at": cutoff,
                    "source_id": "synthetic-sector", "source_payload_sha256": DIGEST,
                }
                for i, day in enumerate(days):
                    close = 100 + offset + i * (1 if sector == "BANK" else 2)
                    rows.append({
                        "record_type": "ohlcv", "symbol": symbol, "session_date": day,
                        "available_at": day + "T16:00:00Z",
                        "open": True if symbol == "AAA" and i == len(days) - 1 else close,
                        "high": close + 1, "low": close - 1, "close": close,
                        "previous_close": close - 1, "volume": 1000,
                        "source_validation_status": "verified", "source_id": "synthetic-price",
                        "source_payload_sha256": DIGEST,
                        "price_basis_status": "verified_unadjusted_no_actions",
                        "corporate_action_status": "clear",
                    })

        result = build_feature_snapshot(
            rows, cutoff, [symbol for members in sectors.values() for symbol in members],
            sector_membership=membership, expected_sector_members=sectors,
            session_dates=days, session_calendar_evidence=calendar_evidence(days),
            session_calendar_manifest=calendar_manifest(days),
        )

        self.assertFalse(result["input_contracts"]["sector_membership"]["price_contract_eligible"])
        self.assertEqual(
            result["input_contracts"]["sector_membership"]["price_contract_excluded_symbols"],
            ["AAA"],
        )
        self.assertEqual(
            result["sector_strength"]["sectors"]["BANK"]["windows"]["1W"]["status"],
            "observed",
        )
        self.assertEqual(
            result["sector_strength"]["sectors"]["HYDRO"]["windows"]["1W"]["status"],
            "observed",
        )
        self.assertIsNotNone(result["component_candidates"]["AAB"]["sector"])
        self.assertIsNone(result["component_candidates"]["AAA"]["sector"])


if __name__ == "__main__":
    unittest.main()
