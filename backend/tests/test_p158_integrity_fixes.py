import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import build_p158_prior_fundamentals as priors
import extract_p158_financials as financials
import extract_p158_ocr as ocr
import merge_prior_sources as prior_merge
import quarantine_unverified_metrics as quarantine
import verify_p158_extractions as verifier


class P158IntegrityFixTests(unittest.TestCase):
    def test_statement_multiplier_does_not_scale_per_share_metrics(self):
        rec = {
            "status": "extracted", "bs_fiscal_year": "2082/2083",
            "reporting_quarter": 2, "unit_multiplier": 1_000_000,
            "unit_hint": "Rs. in millions",
            "canonical_metrics": {
                "net_profit": 100, "eps": 15,
                "book_value_per_share": 200},
            "metric_provenance": {},
        }
        result = priors.to_prior(rec)
        self.assertEqual(result["canonical_metrics"]["net_profit"], 100000)
        self.assertEqual(result["canonical_metrics"]["eps"], 15)
        self.assertEqual(result["canonical_metrics"]["book_value_per_share"], 200)

    def test_unresolved_period_or_unit_conflict_cannot_create_prior(self):
        base = {
            "status": "extracted", "bs_fiscal_year": "2082/2083",
            "reporting_quarter": 2, "unit_multiplier": 1000,
            "canonical_metrics": {"net_profit": 100},
        }
        self.assertIsNone(priors.to_prior({**base, "period_conflict": {
            "metadata_bs_fy": "2081/2082"}}))
        self.assertIsNone(priors.to_prior({**base, "unit_conflict": True}))

    def test_financial_amount_2000_is_not_discarded_as_a_year(self):
        found = financials.find_metric(
            "Profit after tax 2,000 3,000", [r"Profit after tax"])
        self.assertEqual([x["value"] for x in found["candidates"]],
                         [2000, 3000])
        self.assertEqual(financials.resolve_metric(found)["status"],
                         "quarantined")

    def test_equal_support_for_two_units_is_a_conflict(self):
        _, mult, conflict = financials.detect_unit(
            "Figures in thousands; statement values in millions")
        self.assertIsNone(mult)
        self.assertTrue(conflict)
        _, mult2, conflict2 = ocr.detect_unit(
            "Figures in thousands; statement values in millions")
        self.assertIsNone(mult2)
        self.assertTrue(conflict2)

    def test_ocr_current_period_keeps_first_value_and_no_interest_income_alias(self):
        candidates = ocr.first_value_candidates(
            "Profit after tax 2,000 3,000", [r"Profit after tax"],
            small_ok=False)
        self.assertEqual(candidates[0]["value"], 2000)
        self.assertEqual(candidates[0]["row_values"][:2], [2000, 3000])
        self.assertNotIn(r"net\s+interest\s+income",
                         ocr.OCR_EXTRA["total_operating_income"])

    def test_prior_merge_uses_canonical_units_and_advances_donor_availability(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base = {
                "symbol": "NABIL", "reporting_period": "1st Quarter 2082/2083",
                "figures_basis": "quarterly_cumulative_as_reported",
                "statement_basis": "standalone", "unit": "Rs. '000",
                "source": "nepse-p158-filing-pdf",
                "fetched_at": "2026-12-01T00:00:00Z",
                "canonical_metrics": {"net_profit": 100},
                "source_sha256": {"pdf": "base-hash"},
            }
            donor = {
                **base, "source": "p158-ocr",
                "unit_normalization_factor": 1000000,
                "fetched_at": "2026-12-03T00:00:00Z",
                "canonical_metrics": {"net_profit": 100,
                                      "total_operating_income": 20},
                "source_sha256": {"pdf": "donor-hash"},
                "metric_provenance": {"total_operating_income": {
                    "status": "extracted", "page": 2}},
                "payload_path": "donor/payload.pdf",
                "capture_id": "capture-donor",
            }
            base["unit_normalization_factor"] = 1000
            f1, f2 = root / "base.jsonl", root / "donor.jsonl"
            f1.write_text(json.dumps(base) + "\n")
            f2.write_text(json.dumps(donor) + "\n")
            out, conflicts, summary = (
                root / "merged.jsonl", root / "conflicts.jsonl",
                root / "summary.json")
            with patch("sys.argv", [
                "merge_prior_sources.py", "--inputs", str(f1), str(f2),
                "--out", str(out), "--conflicts", str(conflicts),
                "--summary", str(summary)]):
                self.assertEqual(prior_merge.main(), 0)
            merged = json.loads(out.read_text().splitlines()[0])
            self.assertEqual(
                merged["canonical_metrics"]["total_operating_income"], 20)
            self.assertEqual(merged["fetched_at"], "2026-12-03T00:00:00+00:00")
            self.assertEqual(
                merged["canonical_metrics_artifacts"]["total_operating_income"]
                ["source_sha256"], {"pdf": "donor-hash"})
            self.assertEqual(merged["canonical_metrics_artifacts"]
                             ["total_operating_income"]["capture_id"],
                             "capture-donor")
            self.assertEqual(
                merged["metric_provenance"]["total_operating_income"]
                ["available_at"], "2026-12-03T00:00:00+00:00")

    def test_exact_numeric_variants_never_round_reported_values(self):
        variants = verifier.num_variants(1.23456)
        self.assertIn("1.23456", variants)
        self.assertNotIn("1.23", variants)
        self.assertNotIn("1.2346", variants)
        tiny = verifier.num_variants(0.000001)
        self.assertIn("0.000001", tiny)
        self.assertNotIn("0", tiny)

    def test_positive_numeric_token_does_not_match_negative_amount(self):
        positive = verifier._token_re("500")
        for text in ("-500", "(500)", "500-"):
            with self.subTest(text=text):
                self.assertIsNone(positive.search(text))
        self.assertIsNotNone(positive.search("500"))
        self.assertIsNotNone(positive.search("+500"))
        negative = verifier.num_variants(-500)
        self.assertTrue(any(verifier._token_re(v).search("(500)")
                            for v in negative))

    def test_quarantine_binds_verdict_to_artifact_value_and_page(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            extraction = root / "extract.jsonl"
            verification = root / "verify.jsonl"
            out, summary = root / "out.jsonl", root / "summary.json"
            rec = {
                "capture_id": "capture-1", "sha256": "hash-A",
                "status": "extracted",
                "canonical_metrics": {"net_profit": 100},
                "metric_provenance": {"net_profit": {"page": 1}},
            }
            bad_page = {
                "capture_id": "capture-1", "sha256": "hash-A",
                "hash_ok": True,
                "metric_checks": {"net_profit": {
                    "reported": 100, "literal_present": True,
                    "page_evidence": "page_mismatch",
                    "literal_pages": [2], "claimed_pages": [1]}},
            }
            extraction.write_text(json.dumps(rec) + "\n")
            verification.write_text(json.dumps(bad_page) + "\n")
            with patch("sys.argv", [
                "quarantine_unverified_metrics.py",
                "--extractions", str(extraction),
                "--verification", str(verification),
                "--out", str(out), "--summary", str(summary)]):
                self.assertEqual(quarantine.main(), 0)
            result = json.loads(out.read_text().splitlines()[0])
            self.assertEqual(result["canonical_metrics"], {})
            self.assertEqual(
                result["verification_quarantined_metrics"]["net_profit"]
                ["reason"], "claimed_page_mismatch")

    def test_quarantine_rejects_verdict_from_different_pdf_digest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            extraction = root / "extract.jsonl"
            verification = root / "verify.jsonl"
            out, summary = root / "out.jsonl", root / "summary.json"
            rec = {"capture_id": "capture-2", "sha256": "pdf-A",
                   "status": "extracted",
                   "canonical_metrics": {"net_profit": 100}}
            verdict = {"capture_id": "capture-2", "sha256": "pdf-B",
                       "hash_ok": True,
                       "metric_checks": {"net_profit": {
                           "reported": 100, "literal_present": True,
                           "page_evidence": "page_confirmed"}}}
            extraction.write_text(json.dumps(rec) + "\n")
            verification.write_text(json.dumps(verdict) + "\n")
            with patch("sys.argv", [
                "quarantine_unverified_metrics.py",
                "--extractions", str(extraction),
                "--verification", str(verification),
                "--out", str(out), "--summary", str(summary)]):
                self.assertEqual(quarantine.main(), 0)
            result = json.loads(out.read_text().splitlines()[0])
            self.assertEqual(result["canonical_metrics"], {})
            self.assertEqual(
                result["verification_quarantined_metrics"]["net_profit"]
                ["reason"],
                "verification_artifact_missing_or_hash_mismatch")

    def test_ocr_cache_is_bound_to_source_pdf_digest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pdf = root / "filing.pdf"
            out = root / "capture"
            out.mkdir()
            pdf.write_bytes(b"pdf-A")
            digest_a = hashlib.sha256(b"pdf-A").hexdigest()
            (out / "page_1.txt").write_text("old document")
            (out / "ocr_result.json").write_text(json.dumps({
                "source_sha256": digest_a, "page_count": 1, "dpi": "200"}))
            pdf.write_bytes(b"pdf-B")
            digest_b = hashlib.sha256(b"pdf-B").hexdigest()

            def fake_ocr(command, **kwargs):
                (out / "page_1.txt").write_text("new document")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch.object(ocr.subprocess, "run", side_effect=fake_ocr) as run:
                error, count = ocr.run_ocr(pdf, out)
                self.assertIsNone(error)
                self.assertEqual(count, 1)
                run.assert_called_once()
            metadata = json.loads((out / "ocr_result.json").read_text())
            self.assertEqual(metadata["source_sha256"], digest_b)
            self.assertEqual((out / "page_1.txt").read_text(), "new document")

            with patch.object(ocr.subprocess, "run") as run:
                error, count = ocr.run_ocr(pdf, out)
                self.assertIsNone(error)
                self.assertEqual(count, 1)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
