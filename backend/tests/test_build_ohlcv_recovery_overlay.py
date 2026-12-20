import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from build_ohlcv_recovery_overlay import _matches_candidate_to_secondary, _matching_secondary_rows, _merge_secondary_with_open, _merge_raw_open_high_with_secondary, _valid_candidate_ohlcv, build_overlay, merge_floor_manifests, write_recovery_outputs


class RecoveryOverlayTests(unittest.TestCase):
    def test_duplicate_candidate_evidence_key_is_rejected(self):
        duplicate = {"symbol": "MERO", "trade_date": "2026-04-24"}
        with self.assertRaisesRegex(ValueError, "duplicate or invalid candidate evidence key"):
            build_overlay({}, {"candidates": [duplicate, duplicate]}, {"records": []})

    def test_duplicate_floorsheet_evidence_key_is_rejected(self):
        duplicate = {"symbol": "MERO", "date": "2026-04-24"}
        with self.assertRaisesRegex(ValueError, "duplicate or invalid floorsheet evidence key"):
            build_overlay({}, {"candidates": []}, {"records": [duplicate, duplicate]})

    def test_additional_floor_manifest_merges_pins_and_records(self):
        primary = {"source_repositories": {"smc": {"commit_sha": "a"}}, "records": [{"symbol": "MERO", "date": "2026-04-24"}]}
        additional = {"source_repositories": {"history": {"commit_sha": "b"}, "smc": {"commit_sha": "a"}}, "records": [{"symbol": "API", "date": "2016-09-12"}], "non_trading_sessions": [{"symbol": "API", "date": "2016-09-03"}]}
        merged = merge_floor_manifests(primary, [additional])
        self.assertEqual(merged["source_repositories"]["history"]["commit_sha"], "b")
        self.assertEqual(len(merged["records"]), 2)
        self.assertEqual(len(merged["non_trading_sessions"]), 1)

    def test_conflicting_additional_floor_manifest_pin_is_rejected(self):
        primary = {"source_repositories": {"history": {"commit_sha": "a"}}, "records": []}
        additional = {"source_repositories": {"history": {"commit_sha": "b"}}, "records": []}
        with self.assertRaisesRegex(ValueError, "conflicting source repository pin"):
            merge_floor_manifests(primary, [additional])

    def test_historical_record_cannot_fall_back_to_legacy_dual_archive_schema(self):
        smc = "ef9e217cd143f840ab22521b51293284d8e7a063"
        sarojrana = "244b9225ebf73bc84c043691f3ab9751e4415e69"
        socrateai = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
        samir = "c20b9980baab0ab92dbba8c269d24d302188bc3f"
        history = "c87b9d774fdd3ee46c3e96af9b72c810347ef47f"
        floor = {
            "symbol": "API", "date": "2016-11-13",
            "source_row": {"commit_sha": smc},
            "reconstructed_from_floorsheets": {
                "open": "10", "high": "11", "low": "9", "close": "10",
                "volume": 10, "trades": 1,
            },
            "verification": {
                "source_commit_sha": history,
                "source_path": "data/floorsheet/2016/2016-11-13.csv",
                "source_git_blob_sha": "a" * 40,
                "matched_trade_count": 1,
                "duplicate_transaction_ids": 0,
                "volume_sum": 10,
            },
        }
        with self.assertRaisesRegex(ValueError, "historical floorsheet repository identity missing"):
            build_overlay(
                {"source": {"smc_commit": smc, "commit_sha": sarojrana}, "rows": []},
                {"external_source": {"commit_sha": socrateai}, "candidates": []},
                {
                    "source_repositories": {
                        "socrateai": {"commit_sha": socrateai},
                        "samir": {"commit_sha": samir},
                        "history": {"commit_sha": history},
                    },
                    "records": [floor],
                },
                require_complete_inventory=False,
            )

    def test_candidate_requires_all_non_open_fields_and_open_in_range(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "10", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (True, True))

    def test_open_outside_secondary_range_is_not_accepted(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "7", "high": "10", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (True, False))

    def test_valid_candidate_with_missing_secondary_date_stays_quarantined(self):
        smc = "ef9e217cd143f840ab22521b51293284d8e7a063"
        sarojrana = "244b9225ebf73bc84c043691f3ab9751e4415e69"
        socrateai = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
        samir = "c20b9980baab0ab92dbba8c269d24d302188bc3f"
        candidate_values = {"open": "9", "high": "10", "low": "8", "close": "9", "volume": "100"}
        report = build_overlay(
            {"source": {"smc_commit": smc, "commit_sha": sarojrana}, "rows": [{
                "symbol": "AAA", "trade_date": "2019-01-02",
                "status": "secondary_date_row_missing",
                "secondary_values": {},
                "smc_source_commit": smc,
                "smc_source_path": "03_stock_charts_ohlcv/AAA_OHLCV.csv",
                "smc_source_file_sha256": "a" * 64,
                "smc_source_csv_line": 2,
                "smc_raw_ohlcv": {"Date": "2019-01-02", "Open": "8", "High": "10", "Low": "8", "Close": "9", "Volume": "100"},
                "secondary_source_repository": "sarojrana/nepse-data",
                "secondary_source_commit": sarojrana,
                "secondary_source_path": "data/AAA_2000-01-01_2021-12-31.csv",
            }]},
            {"external_source": {"commit_sha": socrateai}, "candidates": [{
                "symbol": "AAA", "trade_date": "2019-01-02",
                "candidate_evidence": {
                    "repository": "socrateai-official/nepse-open-data",
                    "commit_sha": socrateai,
                    "path": "ohlc_unadjusted_stock/unadj_2019-01-02.csv",
                    "file_sha256": "b" * 64,
                    "values": candidate_values,
                },
            }]},
            {"source_repositories": {"socrateai": {"commit_sha": socrateai},
                                     "samir": {"commit_sha": samir}}, "records": []},
            require_complete_inventory=False,
        )
        row = report["rows"][0]
        self.assertEqual(row["disposition"], "secondary_date_missing_candidate_quarantined")
        self.assertIsNone(row["research_candidate_ohlcv"])
        self.assertIsNone(row["selected_field_sources"])
        self.assertEqual(row["candidate_source"]["values"], candidate_values)
        self.assertEqual(report["summary"]["evidence_backed_candidate_rows"], 0)
        self.assertEqual(report["summary"]["unresolved_rows"], 1)

    def test_ambiguous_secondary_rows_can_be_disambiguated_by_candidate(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "10", "low": "8", "close": "9", "volume": "100",
        }}}
        rows = [
            {"high": "11", "low": "8", "close": "9", "volume": "100"},
            {"high": "10", "low": "8", "close": "9", "volume": "100"},
        ]
        self.assertEqual(_matching_secondary_rows(candidate, rows), [rows[1]])

    def test_ambiguous_duplicate_producer_rows_flow_through_builder(self):
        smc = "ef9e217cd143f840ab22521b51293284d8e7a063"
        sarojrana = "244b9225ebf73bc84c043691f3ab9751e4415e69"
        socrateai = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
        samir = "c20b9980baab0ab92dbba8c269d24d302188bc3f"
        candidate_values = {"open": "9", "high": "10", "low": "8", "close": "9", "volume": "100"}
        report = build_overlay(
            {"source": {"smc_commit": smc, "commit_sha": sarojrana}, "rows": [{
                "symbol": "AAA", "trade_date": "2019-01-02",
                "status": "secondary_date_duplicate_ambiguous",
                "secondary_values": {"high": "11", "low": "8", "close": "9", "volume": "100"},
                "secondary_rows": [
                    {"high": "11", "low": "8", "close": "9", "volume": "100"},
                    {"high": "10", "low": "8", "close": "9", "volume": "100"},
                ],
            }]},
            {"external_source": {"commit_sha": socrateai}, "candidates": [{
                "symbol": "AAA", "trade_date": "2019-01-02",
                "candidate_evidence": {"values": candidate_values},
            }]},
            {"source_repositories": {"socrateai": {"commit_sha": socrateai},
                                     "samir": {"commit_sha": samir}}, "records": []},
            require_complete_inventory=False,
        )
        self.assertEqual(report["rows"][0]["disposition"],
                         "secondary_duplicate_ambiguous_candidate_disambiguated")
        self.assertEqual(report["rows"][0]["research_candidate_ohlcv"], candidate_values)
        self.assertEqual(report["rows"][0]["secondary_source"]["values"], {
            "high": "10", "low": "8", "close": "9", "volume": "100",
        })
        self.assertEqual(report["rows"][0]["selected_field_sources"], {
            "open": "socrateai_candidate",
            "high": "socrateai_candidate_plus_unique_sarojrana_secondary_match",
            "low": "socrateai_candidate_plus_unique_sarojrana_secondary_match",
            "close": "socrateai_candidate_plus_unique_sarojrana_secondary_match",
            "volume": "socrateai_candidate_plus_unique_sarojrana_secondary_match",
        })

    def test_ambiguous_duplicate_without_complete_rows_cannot_be_promoted(self):
        smc = "ef9e217cd143f840ab22521b51293284d8e7a063"
        sarojrana = "244b9225ebf73bc84c043691f3ab9751e4415e69"
        socrateai = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
        samir = "c20b9980baab0ab92dbba8c269d24d302188bc3f"
        report = build_overlay(
            {"source": {"smc_commit": smc, "commit_sha": sarojrana}, "rows": [{
                "symbol": "AAA", "trade_date": "2019-01-02",
                "status": "secondary_date_duplicate_ambiguous",
                "secondary_values": {"high": "10", "low": "8", "close": "9", "volume": "100"},
            }]},
            {"external_source": {"commit_sha": socrateai}, "candidates": [{
                "symbol": "AAA", "trade_date": "2019-01-02",
                "candidate_evidence": {"values": {
                    "open": "9", "high": "10", "low": "8", "close": "9", "volume": "100",
                }},
            }]},
            {"source_repositories": {"socrateai": {"commit_sha": socrateai},
                                     "samir": {"commit_sha": samir}}, "records": []},
            require_complete_inventory=False,
        )
        self.assertEqual(report["rows"][0]["disposition"],
                         "secondary_date_duplicate_ambiguous_evidence_incomplete")
        self.assertIsNone(report["rows"][0]["research_candidate_ohlcv"])

    def test_secondary_archive_can_override_candidate_non_open_conflict(self):
        secondary = {"high": "480", "low": "474", "close": "474", "volume": "140"}
        merged = _merge_secondary_with_open("480", secondary)
        self.assertEqual(merged, {"open": "480", "high": "480", "low": "474", "close": "474", "volume": "140"})

    def test_raw_open_high_and_secondary_fields_can_resolve_conflict(self):
        raw = {"Open": "51", "High": "51", "Close": "50", "Volume": "100"}
        secondary = {"high": "50", "low": "50", "close": "50", "volume": "100"}
        merged = _merge_raw_open_high_with_secondary(raw, secondary)
        self.assertEqual(merged, {"open": "51", "high": "51", "low": "50", "close": "50", "volume": "100"})

    def test_historical_floor_reconstruction_normalizes_raw_source_ohlcv(self):
        smc = "ef9e217cd143f840ab22521b51293284d8e7a063"
        sarojrana = "244b9225ebf73bc84c043691f3ab9751e4415e69"
        socrateai = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
        samir = "c20b9980baab0ab92dbba8c269d24d302188bc3f"
        history = "c87b9d774fdd3ee46c3e96af9b72c810347ef47f"
        raw = {"Open": "303", "High": "302", "Low": "295", "Close": "301", "Volume": "7990"}
        floor = {
            "symbol": "AHPC", "date": "2016-11-13",
            "source_row": {
                "repository": "jaljala044/nepse-smc-data", "commit_sha": smc,
                "path": "03_stock_charts_ohlcv/AHPC_OHLCV.csv",
                "file_sha256": "a" * 64, "csv_line": 1491, "raw_ohlcv": raw,
            },
            "reconstructed_from_floorsheets": {
                "open": "297", "high": "302", "low": "295", "close": "301",
                "volume": 7990, "trades": 27,
            },
            "verification": {
                "source_repository": "rajeevpaudel/nepse-history",
                "source_commit_sha": history,
                "source_path": "data/floorsheet/2016/2016-11-13.csv",
                "source_git_blob_sha": "b" * 40,
                "matched_trade_count": 27, "duplicate_transaction_ids": 0,
                "volume_sum": 7990,
            },
        }
        report = build_overlay(
            {"source": {"smc_commit": smc, "commit_sha": sarojrana}, "rows": [{
                "symbol": "AHPC", "trade_date": "2016-11-13",
                "status": "secondary_date_row_missing", "secondary_values": {},
                "smc_source_commit": smc,
                "smc_source_path": "03_stock_charts_ohlcv/AHPC_OHLCV.csv",
                "smc_source_file_sha256": "a" * 64,
                "smc_source_csv_line": 1491, "smc_raw_ohlcv": raw,
            }]},
            {"external_source": {"commit_sha": socrateai}, "candidates": []},
            {"source_repositories": {
                "socrateai": {"commit_sha": socrateai},
                "samir": {"commit_sha": samir},
                "history": {"commit_sha": history},
            }, "records": [floor]},
            require_complete_inventory=False,
        )
        row = report["rows"][0]
        self.assertEqual(row["disposition"], "floor_transaction_reconstructed")
        self.assertEqual(row["raw_source"]["ohlcv"], raw)
        self.assertNotIn("raw_ohlcv", row["raw_source"])
        self.assertNotIn("Date", row["raw_source"]["ohlcv"])
        self.assertEqual(row["raw_source"]["audited_trade_date"], row["trade_date"])

    def test_floor_reconstruction_must_match_an_audited_source_occurrence(self):
        smc = "ef9e217cd143f840ab22521b51293284d8e7a063"
        sarojrana = "244b9225ebf73bc84c043691f3ab9751e4415e69"
        socrateai = "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69"
        samir = "c20b9980baab0ab92dbba8c269d24d302188bc3f"
        floor = {
            "symbol": "AAA", "date": "2026-04-24",
            "source_row": {
                "repository": "jaljala044/nepse-smc-data", "commit_sha": smc,
                "path": "03_stock_charts_ohlcv/AAA_OHLCV.csv",
                "file_sha256": "b" * 64, "csv_line": 12,
                "raw_ohlcv": {"Open": "7", "High": "6", "Low": "5", "Close": "5.5", "Volume": "100"},
            },
            "reconstructed_from_floorsheets": {
                "open": "6", "high": "6", "low": "5", "close": "5.5",
                "volume": 100, "trades": 2,
            },
            "verification": {
                "source_a": "SocrateAI floorsheet", "source_b": "SamirWagle floorsheet",
                "exact_contract_id_match": True, "missing_contract_ids": 0,
                "extra_contract_ids": 0, "field_mismatches": 0, "matched_trade_count": 2,
            },
        }
        with self.assertRaisesRegex(ValueError, "floorsheet source occurrence csv_line mismatch"):
            build_overlay(
                {"source": {"smc_commit": smc, "commit_sha": sarojrana}, "rows": [{
                    "symbol": "AAA", "trade_date": "2026-04-24",
                    "status": "secondary_date_row_missing", "secondary_values": {},
                    "smc_source_commit": smc,
                    "smc_source_path": "03_stock_charts_ohlcv/AAA_OHLCV.csv",
                    "smc_source_file_sha256": "b" * 64,
                    "smc_source_csv_line": 13,
                    "smc_raw_ohlcv": {"Open": "7", "High": "6", "Low": "5", "Close": "5.5", "Volume": "100"},
                }]},
                {"external_source": {"commit_sha": socrateai}, "candidates": []},
                {
                    "source_repositories": {"socrateai": {"commit_sha": socrateai}, "samir": {"commit_sha": samir}},
                    "floorsheet_files": [{
                        "date": "2026-04-24",
                        "socrateai": {"path": "floorsheet/floorsheet_2026-04-24.csv"},
                        "samir": {"path": "data/floorsheet/floorsheet_2026-04-24.csv"},
                    }],
                    "records": [floor],
                },
                require_complete_inventory=False,
            )

    def test_recovery_outputs_publish_complete_checksummed_pair_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "ohlcv-recovery-evidence-overlay.json"
            unresolved_path = output.with_name("ohlcv-recovery-unresolved.csv")
            manifest_path = output.with_name(output.stem + ".manifest.json")
            report = {"rows": [
                {"symbol": "AAA", "trade_date": "2026-04-24",
                 "disposition": "unresolved", "research_candidate_ohlcv": None},
                {"symbol": "BBB", "trade_date": "2026-04-27",
                 "disposition": "candidate", "research_candidate_ohlcv": {"open": "1"}},
            ]}
            write_recovery_outputs(report, output)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema"], "nepse_ohlcv_recovery_artifact_manifest.v1")
            self.assertIs(manifest["complete"], True)
            self.assertEqual(manifest["row_count"], 2)
            self.assertEqual(manifest["unresolved_row_count"], 1)
            for path in (output, unresolved_path):
                self.assertGreater(path.stat().st_size, 0)
                entry = manifest["files"][path.name]
                self.assertEqual(entry["size_bytes"], path.stat().st_size)
                self.assertEqual(entry["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            with unresolved_path.open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([(row["symbol"], row["trade_date"]) for row in rows],
                             [("AAA", "2026-04-24")])

    def test_recovery_csv_staging_failure_preserves_previous_verified_pair(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "ohlcv-recovery-evidence-overlay.json"
            csv_output = output.with_name("ohlcv-recovery-unresolved.csv")
            manifest_output = output.with_name(output.stem + ".manifest.json")
            previous_report = {"rows": [{
                "symbol": "OLD", "trade_date": "2026-04-23",
                "disposition": "unresolved", "research_candidate_ohlcv": None,
            }]}
            write_recovery_outputs(previous_report, output)
            previous_json = output.read_bytes()
            previous_csv = csv_output.read_bytes()
            previous_manifest = manifest_output.read_bytes()

            report = {"rows": [{
                "symbol": "NEW", "trade_date": "2026-04-24",
                "disposition": "unresolved", "research_candidate_ohlcv": None,
            }]}
            original_open = Path.open

            def fail_csv_temp(path, *args, **kwargs):
                if path.name == "ohlcv-recovery-unresolved.csv.tmp":
                    raise OSError("injected CSV staging failure")
                return original_open(path, *args, **kwargs)

            with patch.object(Path, "open", new=fail_csv_temp):
                with self.assertRaisesRegex(OSError, "injected CSV staging failure"):
                    write_recovery_outputs(report, output)

            # A failure before publication must not destroy the last verified pair.
            self.assertEqual(output.read_bytes(), previous_json)
            self.assertEqual(csv_output.read_bytes(), previous_csv)
            self.assertEqual(manifest_output.read_bytes(), previous_manifest)

    def test_non_open_conflict_is_not_accepted(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "11", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (False, True))


if __name__ == "__main__":
    unittest.main()
