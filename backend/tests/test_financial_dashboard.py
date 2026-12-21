"""P03 — financial dashboard provider tests (Agent-2 contract).

Verifies the read-only provider returns actual store values,
research_only/production_eligible flags, unavailable-reason rendering,
quarantine counts and review classification — and never fabricates.
"""
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import financial_dashboard as fd  # noqa: E402


class FinancialDashboardTest(unittest.TestCase):
    def test_store_present_and_symbols(self):
        self.assertTrue(fd._store_available())
        d = fd.financial_symbols()
        self.assertEqual(d["schema"], "nepse-financial-symbols/1")
        self.assertTrue(d["research_only"])
        self.assertFalse(d["production_eligible"])
        self.assertGreater(d["symbol_count"], 200)
        ebl = [s for s in d["symbols"] if s["symbol"] == "EBL"]
        self.assertTrue(ebl)
        self.assertEqual(ebl[0]["review_status"], "review_candidate")

    def test_overview_ebl_real_values(self):
        d = fd.financial_overview("EBL")
        self.assertEqual(d["schema"], "nepse-financial-overview/1")
        self.assertTrue(d["research_only"])
        self.assertFalse(d["production_eligible"])
        self.assertEqual(d["action"], "RESEARCH_REVIEW_ONLY")
        f = d["fundamentals"]
        self.assertEqual(f["status"], "OK")
        self.assertTrue(f["metrics"])
        self.assertIn("published_dates", f)
        self.assertTrue(f["fetch_id"])
        v = d["valuation"]
        self.assertEqual(v["status"], "OK")
        self.assertIn("metrics", v)
        self.assertIn("unavailable", v)
        self.assertIn("metric_kind", v)
        self.assertEqual(v["inputs"]["price_evidence_tier"],
                         "research_lineage_unadmitted")
        # timestamps distinguish published vs acquired
        self.assertIn("published_at", v["timestamps"])
        self.assertIn("acquired_at", v["timestamps"])
        self.assertEqual(d["review"]["status"], "review_candidate")
        self.assertIn("quarantined_metrics", d["quarantine"])

    def test_unavailable_metrics_carry_reasons(self):
        # find a symbol whose valuation has unavailable metrics
        found = False
        for s in ("ACLBSL", "EBL", "NABIL", "ADBL", "CZBIL"):
            d = fd.financial_overview(s)
            un = (d.get("valuation") or {}).get("unavailable") or {}
            if un:
                found = True
                for reason in un.values():
                    self.assertIsInstance(reason, str)
                    self.assertTrue(reason)
                break
        self.assertTrue(found, "expected at least one symbol with "
                        "unavailable-metric reasons in fixture store")

    def test_unknown_symbol_is_unavailable_not_fabricated(self):
        d = fd.financial_overview("ZZZNOSUCH")
        self.assertEqual(d["fundamentals"]["status"], "UNAVAILABLE")
        self.assertEqual(d["valuation"]["status"], "UNAVAILABLE")
        self.assertEqual(d["review"]["status"], "UNAVAILABLE")
        self.assertFalse(d["production_eligible"])

    def test_non_object_manifest_root_withholds_artifact(self):
        with patch.object(fd.MANIFEST_JSON.__class__, "read_bytes",
                          return_value=b"[]"):
            result = fd._verified_artifact_bytes(
                "reviews.jsonl", Path("/does/not/need/to/be/read"))
        self.assertIsNone(result)

    def test_manifest_verification_present_and_verified(self):
        d = fd.financial_overview("EBL")
        mv = d["manifest_verification"]
        self.assertTrue(mv["all_consumed_verified"])
        self.assertEqual(mv["mismatched"], [])
        self.assertEqual(mv["missing"], [])
        self.assertIn("record_export", mv)
        self.assertEqual(len(mv["record_export"]["sha256"]), 64)

    def test_point_in_time_excludes_future_records(self):
        # All fixture evidence was acquired 2026-12; an as_of before
        # that must yield UNAVAILABLE, never future-dated values.
        d = fd.financial_overview("EBL", as_of="2020-01-01T00:00:00Z")
        self.assertEqual(d["fundamentals"]["status"], "UNAVAILABLE")
        self.assertEqual(d["valuation"]["status"], "UNAVAILABLE")
        self.assertEqual(d["as_of"], "2020-01-01T00:00:00Z")
        # And the unfiltered view still resolves real records.
        d2 = fd.financial_overview("EBL")
        self.assertEqual(d2["fundamentals"]["status"], "OK")

    def test_authoritative_availability_and_acquisition_are_distinct(self):
        available = "2026-12-03 01:00:00+00:00"
        embedded = "2026-12-02T00:00:00Z"
        acquired = "2026-12-02T12:00:00Z"
        record = {"available_at": embedded, "payload": {
            "valuation_detail": {"timestamps": {"acquired_at": acquired}}
        }}
        with patch("app.financial_data_service.FinancialDataService") as svc:
            svc.return_value.query.return_value = {"records": [
                {"record": record, "available_at": available}
            ]}
            row = next(fd._records("valuation", "2026-12-04T00:00:00Z"))
        self.assertEqual(row["available_at"], available)
        self.assertEqual(record["available_at"], embedded)
        ts = fd._valuation_view(row)["timestamps"]
        self.assertEqual(ts["available_at"], available)
        self.assertEqual(ts["acquired_at"], acquired)
        self.assertIsNone(fd._valuation_view({"available_at": available})
                          ["timestamps"]["acquired_at"])

    def test_overview_uses_one_cutoff_for_both_queries(self):
        with patch.object(fd, "_store_available", return_value=True), \
             patch.object(fd, "_records", return_value=[]) as records, \
             patch.object(fd, "_load_reviews", return_value={}), \
             patch.object(fd, "_quarantine_counts", return_value=({}, {}, {})), \
             patch.object(fd, "_manifest_verification", return_value={}):
            fd.financial_overview("EBL")
        self.assertEqual(records.call_count, 2)
        cutoffs = [call.args[1] for call in records.call_args_list]
        self.assertTrue(cutoffs[0])
        self.assertEqual(cutoffs[0], cutoffs[1])

    def test_review_artifact_requires_exact_manifest_digest(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        raw = json.dumps({
            "generated_at": "2026-12-02T10:30:00+00:00",
            "results": [{"symbol": "EBL", "status": "review_candidate"}]
        }).encode()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            review = root / "reviews.jsonl"
            manifest = root / "manifest.json"
            review.write_bytes(raw)
            manifest.write_text(json.dumps({"artifact_sha256": {
                "reviews.jsonl": "0" * 64
            }}))
            with patch.object(fd, "REVIEWS_JSON", review), \
                 patch.object(fd, "MANIFEST_JSON", manifest):
                self.assertEqual(fd._load_reviews("2026-12-03T00:00:00Z"), {})

    def test_review_snapshot_is_withheld_before_generated_at(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        doc = {"generated_at": "2026-12-02T10:30:00+00:00",
               "results": [{"symbol": "EBL", "status": "review_candidate"}]}
        raw = json.dumps(doc).encode()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            review = root / "reviews.jsonl"
            manifest = root / "manifest.json"
            review.write_bytes(raw)
            manifest.write_text(json.dumps({"artifact_sha256": {
                "reviews.jsonl": hashlib.sha256(raw).hexdigest()
            }}))
            with patch.object(fd, "REVIEWS_JSON", review), \
                 patch.object(fd, "MANIFEST_JSON", manifest):
                self.assertEqual(fd._load_reviews("2026-12-02T10:29:59Z"), {})
                self.assertEqual(
                    fd._load_reviews("2026-12-02T10:30:00Z")["EBL"]["status"],
                    "review_candidate")

    def test_review_snapshot_withholds_malformed_or_missing_timestamp(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        for generated_at in ("not-a-date", None):
            raw = json.dumps({"generated_at": generated_at,
                              "results": [{"symbol": "EBL"}]}).encode()
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                review = root / "reviews.jsonl"
                manifest = root / "manifest.json"
                review.write_bytes(raw)
                manifest.write_text(json.dumps({"artifact_sha256": {
                    "reviews.jsonl": hashlib.sha256(raw).hexdigest()
                }}))
                with patch.object(fd, "REVIEWS_JSON", review), \
                     patch.object(fd, "MANIFEST_JSON", manifest):
                    self.assertEqual(fd._load_reviews("2026-12-03T00:00:00Z"), {})

    def test_review_snapshot_requires_manifest_entry(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            review = root / "reviews.jsonl"
            manifest = root / "manifest.json"
            review.write_text(json.dumps({"generated_at": "2026-12-02T00:00:00Z",
                                          "results": [{"symbol": "EBL"}]}))
            manifest.write_text(json.dumps({"artifact_sha256": {}}))
            with patch.object(fd, "REVIEWS_JSON", review), \
                 patch.object(fd, "MANIFEST_JSON", manifest):
                self.assertEqual(fd._load_reviews("2026-12-03T00:00:00Z"), {})

    def test_source_declared_financial_unit_and_scale_are_bound_without_rescaling(self):
        payload = {
            "unit": "Rs. '000",
            "source_class": "official_regulatory_filing",
            "source_sha256": {"p158_pdf_sha256": "a" * 64},
            "unit_hint": "in nepali rupees lakhs",
            "unit_normalization_factor": 100,
            "figures_basis": "quarterly_cumulative_as_reported",
            "metrics": {"net_profit": 12345.0, "eps": 10.2},
        }
        view = fd._fundamentals_view({
            "payload": payload, "record_id": "record-123",
            "available_at": "2026-12-03T00:00:00Z"
        })
        self.assertIsNone(view["unit"])
        self.assertEqual(view["unit_status"], "normalization_mapping_unresolved")
        self.assertEqual(view["unit_normalization_factor"], 100)
        self.assertEqual(view["unit_normalization_status"],
                         "source_declared_factor_not_reapplied")
        self.assertEqual(view["figures_basis"],
                         "quarterly_cumulative_as_reported")
        self.assertEqual(view["metric_unit_status"], "not_provided_by_source")
        self.assertIsNone(view["metric_units"])
        self.assertFalse(view["dashboard_rescaled_metrics"])
        self.assertEqual(view["record_id"], "record-123")

    def test_normalized_prior_unit_is_not_exposed_as_source_unit(self):
        view = fd._financial_unit_view({
            "unit": "Rs. '000",
            "source_class": "official_regulatory_filing",
            "source_sha256": {"source_pdf_sha256": "d" * 64},
            "unit_hint": "millions",
            "unit_normalization_factor": 1000,
            "metrics": {"net_profit": 741},
        })
        self.assertIsNone(view["unit"])
        self.assertEqual(view["unit_status"], "normalization_mapping_unresolved")
        self.assertEqual(view["unit_normalization_factor"], 1000)
        self.assertEqual(view["unit_normalization_status"],
                         "source_declared_factor_not_reapplied")
        self.assertFalse(view["dashboard_rescaled_metrics"])

    def test_normalized_prior_unit_is_not_exposed_as_source_unit(self):
        view = fd._financial_unit_view({
            "unit": "Rs. '000",
            "source_class": "official_regulatory_filing",
            "source_sha256": {"source_pdf_sha256": "d" * 64},
            "unit_hint": "millions",
            "unit_normalization_factor": 1000,
            "metrics": {"net_profit": 741},
        })
        self.assertIsNone(view["unit"])
        self.assertEqual(view["unit_status"], "normalization_mapping_unresolved")
        self.assertEqual(view["unit_normalization_factor"], 1000)
        self.assertEqual(view["unit_normalization_status"],
                         "source_declared_factor_not_reapplied")
        self.assertFalse(view["dashboard_rescaled_metrics"])

    def test_financial_unit_is_withheld_without_source_class_and_hash(self):
        view = fd._fundamentals_view({"payload": {
            "unit": "Rs. '000", "metrics": {"net_profit": 1}
        }})
        self.assertIsNone(view["unit"])
        self.assertEqual(view["unit_status"],
                         "unverified_or_missing_source_unit")
        self.assertEqual(view["metric_unit_status"], "not_provided_by_source")

    def test_invalid_unit_normalization_factors_are_withheld(self):
        for factor in (True, 0, -1, "100", float("nan"), float("inf")):
            view = fd._financial_unit_view({
                "unit": "Rs. '000",
                "source_class": "official_regulatory_filing",
                "source_sha256": {"p158_pdf_sha256": "b" * 64},
                "unit_normalization_factor": factor,
            })
            self.assertIsNone(view["unit_normalization_factor"])
            self.assertIsNone(view["unit"])
            self.assertEqual(view["unit_status"], "normalization_mapping_unresolved")
            self.assertEqual(view["unit_normalization_status"],
                             "invalid_factor_withheld")

    def test_republisher_unit_is_bound_but_missing_factor_stays_unavailable(self):
        view = fd._financial_unit_view({
            "unit": "Rs. '000",
            "source_class": "third_party_republisher",
            "source_sha256": {"quarterly_report_sha256": "c" * 64},
        })
        self.assertIsNone(view["unit"])
        self.assertEqual(view["unit_status"], "normalization_mapping_unresolved")
        self.assertIsNone(view["unit_normalization_factor"])
        self.assertEqual(view["unit_normalization_status"], "no_factor_declared")

    def test_quarantine_counts_nonneg_and_labeled(self):
        q, c, summary = fd._quarantine_counts()
        self.assertGreaterEqual(summary["quarantined_metrics_total"], 0)
        self.assertGreaterEqual(summary["prior_conflicts_total"], 0)
        self.assertIn("never presented as verified", summary["note"])


if __name__ == "__main__":
    unittest.main()
