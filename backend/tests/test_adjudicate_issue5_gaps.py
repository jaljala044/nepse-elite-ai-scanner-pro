import csv
import tempfile
import unittest
from pathlib import Path

from adjudicate_issue5_gaps import adjudicate, write_outputs_exclusive

GAP_FIELDS = ["repository", "symbol", "trade_date", "gap_status"]
EVIDENCE_FIELDS = [
    "symbol", "trade_date", "evidence_kind", "authority", "source_id",
    "source_url", "evidence_sha256", "captured_at", "available_at",
    "effective_from", "effective_to", "rights_status", "security_id",
    "security_identity_source_id", "security_identity_source_url",
    "security_identity_evidence_sha256", "security_identity_rights_status",
    "security_valid_from", "security_valid_to", "observed_open", "observed_high",
    "observed_low", "observed_close", "observed_volume",
]
STATUS = "UNCLASSIFIED_NO_TRADE_OR_MISSING_OR_LIFECYCLE"
SMC = "jaljala044/nepse-smc-data"


class Issue5EvidenceAdjudicationTests(unittest.TestCase):
    def write(self, path, fields, rows):
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def gap(self, symbol="ABC", day="2026-01-02"):
        return {"repository": SMC, "symbol": symbol, "trade_date": day, "gap_status": STATUS}

    def evidence(self, kind="official_security_no_trade", **changes):
        row = {
            "symbol": "ABC", "trade_date": "2026-01-02",
            "evidence_kind": kind, "authority": "NEPSE",
            "source_id": "DOC-1", "source_url": "https://example.invalid/evidence",
            "evidence_sha256": "a" * 64,
            "captured_at": "2026-01-02T16:00:00+05:45",
            "available_at": "2026-01-02T16:05:00+05:45",
            "effective_from": "2026-01-02", "effective_to": "2026-01-02",
            "rights_status": "approved",
            "security_id": "", "security_identity_source_id": "",
            "security_identity_source_url": "", "security_identity_evidence_sha256": "",
            "security_identity_rights_status": "", "security_valid_from": "",
            "security_valid_to": "", "observed_open": "", "observed_high": "",
            "observed_low": "", "observed_close": "", "observed_volume": "",
        }
        row.update(changes)
        return row

    def run_case(self, evidence_rows, cutoff="2026-01-03T00:00:00+05:45"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [self.gap()])
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, evidence_rows)
            return adjudicate(gaps, evidence, decision_cutoff=cutoff)

    def test_duplicate_csv_headers_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = root / "gaps.csv"
            gaps.write_text(
                "repository,repository,symbol,trade_date,gap_status\n"
                f"{SMC},{SMC},ABC,2026-01-02,{STATUS}\n",
                encoding="utf-8",
            )
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            with self.assertRaisesRegex(ValueError, "duplicate CSV headers"):
                adjudicate(gaps, evidence)

    def test_extra_csv_columns_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = root / "gaps.csv"
            gaps.write_text(
                "repository,symbol,trade_date,gap_status\n"
                f"{SMC},ABC,2026-01-02,{STATUS},EXTRA\n",
                encoding="utf-8",
            )
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            with self.assertRaisesRegex(ValueError, "malformed CSV row"):
                adjudicate(gaps, evidence)

    def test_unknown_gap_repository_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [{
                "repository": "untrusted/mirror", "symbol": "ABC",
                "trade_date": "2026-01-02", "gap_status": STATUS,
            }])
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            with self.assertRaisesRegex(ValueError, "invalid gap identity"):
                adjudicate(gaps, evidence)

    def test_explicit_official_no_trade_is_narrowly_classified(self):
        report = self.run_case([self.evidence()])
        row = report["results"][0]
        self.assertEqual(row["disposition"], "verified_no_trade")
        self.assertTrue(row["point_in_time_eligible_at_cutoff"])
        self.assertFalse(row["canonical_promotion_allowed"])

    def test_legacy_input_does_not_enter_adjudication_totals_or_assign_no_trade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy_day = "2014-12-31"
            retained_day = "2015-01-01"
            legacy = self.evidence(
                trade_date=legacy_day, effective_from=legacy_day, effective_to=legacy_day,
            )
            gaps = self.write(root / "gaps.csv", GAP_FIELDS,
                              [self.gap(day=legacy_day), self.gap(day=retained_day)])
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [legacy])
            report = adjudicate(gaps, evidence)
            self.assertEqual(report["gap_source_rows"], 1)
            self.assertEqual(report["evidence_rows"], 0)
            self.assertEqual(report["unique_symbol_date_keys"], 1)
            self.assertEqual([row["trade_date"] for row in report["results"]], [retained_day])
            self.assertNotIn("verified_no_trade", report["disposition_counts"])
            self.assertEqual(report["legacy_audit_scope"], {
                "end_exclusive": retained_day, "gap_source_rows": 1,
                "unique_symbol_date_keys": 1, "evidence_rows": 1,
            })

    def test_official_suspension_and_not_listed_are_distinct(self):
        suspended = self.run_case([self.evidence("official_suspension")])
        not_listed = self.run_case([self.evidence("official_not_listed")])
        self.assertEqual(suspended["results"][0]["disposition"], "verified_suspended")
        self.assertEqual(not_listed["results"][0]["disposition"], "verified_not_listed")

    def test_empty_floorsheet_is_not_no_trade_but_positive_execution_is_conflict(self):
        report = self.run_case([self.evidence("floorsheet_execution")])
        self.assertEqual(report["results"][0]["disposition"], "execution_evidence_without_source_bar")
        self.assertNotEqual(report["results"][0]["disposition"], "verified_no_trade")

    def official_positive(self, **changes):
        row = self.evidence("official_positive_trade_observation")
        row.update({
            "security_id": "8108",
            "security_identity_source_id": "NEPSE_SECURITY_MASTER_SNAPSHOT",
            "security_identity_source_url": "https://nepalstock.com.np/api/nots/security?nonDelisted=true",
            "security_identity_evidence_sha256": "b" * 64,
            "security_identity_rights_status": "approved",
            "security_valid_from": "2025-01-01",
            "security_valid_to": "",
            "observed_open": "100", "observed_high": "105", "observed_low": "99",
            "observed_close": "104", "observed_volume": "1250",
        })
        row.update(changes)
        return row

    def test_official_positive_trade_confirms_verified_missing_without_promoting(self):
        report = self.run_case([self.official_positive()])
        row = report["results"][0]
        self.assertEqual(row["disposition"], "verified_missing")
        self.assertFalse(row["canonical_promotion_allowed"])
        self.assertFalse(row["training_promotion_allowed"])
        self.assertFalse(row["raw_source_modified"])
        self.assertEqual(report["disposition_counts"], {"verified_missing": 1})

    def test_official_positive_trade_requires_identity_rights_and_valid_bar(self):
        invalid = [
            ({"security_id": ""}, "lacks effective-dated security identity"),
            ({"security_identity_rights_status": "unknown"}, "identity rights not approved"),
            ({"security_identity_evidence_sha256": "bad"}, "identity evidence SHA-256"),
            ({"security_valid_from": "2026-01-03"}, "security identity effective range"),
            ({"observed_volume": "0"}, "OHLCV values must be positive"),
            ({"observed_volume": "1.5"}, "volume must be an integer"),
            ({"observed_high": "101"}, "OHLC geometry is invalid"),
            ({"authority": "SEBON"}, "requires NEPSE authority"),
        ]
        for changes, message in invalid:
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, message):
                    self.run_case([self.official_positive(**changes)])

    def test_official_positive_trade_conflicts_with_official_no_trade(self):
        report = self.run_case([
            self.official_positive(),
            self.evidence("official_security_no_trade", source_id="DOC-2", evidence_sha256="c" * 64),
        ])
        self.assertEqual(report["results"][0]["disposition"], "conflicting_evidence_quarantined")

    def test_official_positive_trade_and_counterpart_bar_remain_verified_missing(self):
        report = self.run_case([
            self.official_positive(),
            self.evidence("counterpart_valid_bar", source_id="COUNTERPART-1", evidence_sha256="d" * 64),
        ])
        self.assertEqual(report["results"][0]["disposition"], "verified_missing")

    def test_counterpart_bar_does_not_become_authoritative(self):
        report = self.run_case([self.evidence("counterpart_valid_bar")])
        self.assertEqual(report["results"][0]["disposition"], "counterpart_bar_present_not_authoritative")

    def test_contradictory_evidence_stays_quarantined(self):
        report = self.run_case([
            self.evidence("official_security_no_trade"),
            self.evidence("floorsheet_execution", source_id="DOC-2", evidence_sha256="b" * 64),
        ])
        self.assertEqual(report["results"][0]["disposition"], "conflicting_evidence_quarantined")

    def test_late_evidence_not_point_in_time_eligible(self):
        report = self.run_case([self.evidence(available_at="2026-01-04T09:00:00+05:45")])
        self.assertFalse(report["results"][0]["point_in_time_eligible_at_cutoff"])

    def test_wrong_authority_and_rights_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "requires NEPSE/SEBON"):
            self.run_case([self.evidence(authority="THIRD_PARTY")])
        with self.assertRaisesRegex(ValueError, "rights not approved"):
            self.run_case([self.evidence(rights_status="unknown")])

    def test_orphan_evidence_and_non_https_source_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [self.gap()])
            orphan = self.evidence(symbol="XYZ")
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [orphan])
            with self.assertRaisesRegex(ValueError, "orphan evidence"):
                adjudicate(gaps, evidence)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [self.gap()])
            bad = self.evidence(source_url="http://example.invalid/evidence")
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [bad])
            with self.assertRaisesRegex(ValueError, "absolute HTTPS URL"):
                adjudicate(gaps, evidence)


    def test_csv_hash_is_for_the_exact_bytes_parsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [self.gap()])
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            gap_bytes = gaps.read_bytes()
            evidence_bytes = evidence.read_bytes()
            report = adjudicate(gaps, evidence)
            import hashlib
            self.assertEqual(report["gap_csv_sha256"], hashlib.sha256(gap_bytes).hexdigest())
            self.assertEqual(report["evidence_csv_sha256"], hashlib.sha256(evidence_bytes).hexdigest())

    def test_malformed_csv_quoting_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = root / "gaps.csv"
            gaps.write_text(
                'repository,symbol,trade_date,gap_status\n'
                f'"{SMC},ABC,2026-01-02,{STATUS}\n',
                encoding="utf-8",
            )
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            with self.assertRaisesRegex(ValueError, "malformed CSV quoting"):
                adjudicate(gaps, evidence)

    def test_whitespace_padded_gap_date_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = root / "gaps.csv"
            gaps.write_text(
                'repository,symbol,trade_date,gap_status\n'
                f'{SMC},ABC," 2026-01-02 ",{STATUS}\n',
                encoding="utf-8",
            )
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            with self.assertRaisesRegex(ValueError, "whitespace-padded CSV field"):
                adjudicate(gaps, evidence)

    def test_https_url_with_userinfo_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "absolute HTTPS URL"):
            self.run_case([self.evidence(
                source_url="https://user:password@example.invalid/evidence")])

    def test_output_files_are_created_exclusively(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "new-output"
            report = self.run_case([self.evidence()])
            write_outputs_exclusive(output, report)
            self.assertTrue((output / "issue5_gap_adjudication.json").is_file())
            self.assertTrue((output / "issue5_gap_adjudication.csv").is_file())

    def test_existing_output_is_refused_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            existing = output / "issue5_gap_adjudication.json"
            existing.write_text("preserve-me", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_outputs_exclusive(output, self.run_case([self.evidence()]))
            self.assertEqual(existing.read_text(encoding="utf-8"), "preserve-me")
            self.assertFalse((output / "issue5_gap_adjudication.csv").exists())

    def test_symlink_output_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            target = output / "target.json"
            target.write_text("preserve-me", encoding="utf-8")
            link = output / "issue5_gap_adjudication.json"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable on this platform")
            with self.assertRaises(FileExistsError):
                write_outputs_exclusive(output, self.run_case([self.evidence()]))
            self.assertEqual(target.read_text(encoding="utf-8"), "preserve-me")
            self.assertFalse((output / "issue5_gap_adjudication.csv").exists())

    def test_symlink_output_directory_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            target.mkdir()
            link = root / "output-link"
            try:
                link.symlink_to(target, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("directory symlinks are unavailable on this platform")
            with self.assertRaisesRegex(FileExistsError, "output directory must not be a symlink"):
                write_outputs_exclusive(link, self.run_case([self.evidence()]))
            self.assertEqual(list(target.iterdir()), [])

    def test_effective_range_must_cover_trade_date(self):
        with self.assertRaisesRegex(ValueError, "does not cover"):
            self.run_case([self.evidence(effective_from="2026-01-03", effective_to="2026-01-04")])

    def test_duplicate_gap_and_evidence_rows_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [self.gap(), self.gap()])
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [self.evidence()])
            with self.assertRaisesRegex(ValueError, "duplicate gap source key"):
                adjudicate(gaps, evidence)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gaps = self.write(root / "gaps.csv", GAP_FIELDS, [self.gap()])
            ev = self.evidence()
            evidence = self.write(root / "evidence.csv", EVIDENCE_FIELDS, [ev, ev])
            with self.assertRaisesRegex(ValueError, "duplicate evidence identity"):
                adjudicate(gaps, evidence)


if __name__ == "__main__":
    unittest.main()
