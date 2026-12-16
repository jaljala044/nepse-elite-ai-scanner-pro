import unittest
from app.p4_33_nepse_distributed_source_policy import classify_source_record
from app.p4_34_benh_history_reconciliation import reconcile_benh_first_trade


def provider_registry(shared_lineage=False):
    sharehub_lineage = "same-upstream" if shared_lineage else "sharehub-feed"
    chukul_lineage = "same-upstream" if shared_lineage else "chukul-feed"
    return {
        "sharehub": {"display_name":"ShareHub", "publisher_id":"sharehub-publisher",
            "canonical_hosts":["sharehub.example"], "product_modality":"daily_ohlcv_chart",
            "upstream_lineage":sharehub_lineage, "permitted_use":"research_only",
            "evidence_tier":"secondary_distribution", "enabled":True},
        "chukul": {"display_name":"Chukul", "publisher_id":"chukul-publisher",
            "canonical_hosts":["chukul.example"], "product_modality":"daily_ohlcv_chart",
            "upstream_lineage":chukul_lineage, "permitted_use":"research_only",
            "evidence_tier":"secondary_distribution", "enabled":True},
        "nepse_official": {"display_name":"NEPSE", "publisher_id":"nepse",
            "canonical_hosts":["nepalstock.com.np"], "product_modality":"official_notice",
            "upstream_lineage":"nepse-primary", "permitted_use":"research_only",
            "evidence_tier":"primary_official", "enabled":True},
    }


class DistributedSourcePolicyTests(unittest.TestCase):
    def base(self, provider="sharehub", url="https://sharehub.example/history", **extra):
        return classify_source_record(provider_id=provider,captured_at="2026-11-28T10:00:00+05:45",
            published_at="2026-11-28T09:00:00+05:45",raw_sha256="a"*64,symbol="BENH",
            session_date="2026-11-20",fields_present=["open","high","low","close","volume"],
            expected_fields=["open","high","low","close","volume"],source_url=url,**extra)

    def test_reviewed_provider_host_is_pending_crosscheck_not_auto_promoted(self):
        r=self.base(provider_registry=provider_registry())
        self.assertEqual(r["status"],"REGISTERED_DISTRIBUTION_PENDING_REVIEW")
        self.assertTrue(r["publisher_registry_match"])
        self.assertFalse(r["publisher_identity_verified"])
        self.assertTrue(r["eligible_for_research"])
        self.assertFalse(r["eligible_for_production_signal"])

    def test_unknown_provider_is_unverified_research_not_trusted(self):
        r=self.base(provider="unknown",url="https://unknown.example/history")
        self.assertEqual(r["status"],"UNVERIFIED_RESEARCH_ONLY")
        self.assertTrue(r["eligible_for_research"])
        self.assertFalse(r["publisher_identity_verified"])
        self.assertFalse(r["eligible_for_production_signal"])

    def test_default_provider_label_does_not_prove_canonical_host(self):
        r=self.base()
        self.assertEqual(r["status"],"UNVERIFIED_RESEARCH_ONLY")
        self.assertIsNone(r["matched_registry_host"])

    def test_independent_match_requires_two_distinct_reviewed_lineages(self):
        r=self.base(provider="sharehub",url="https://sharehub.example/history",
            provider_registry=provider_registry(),independent_check_status="match",
            independent_observations=[{"provider_id":"nepse_official",
             "source_url":"https://nepalstock.com.np/notice/1","raw_sha256":"b"*64,
             "evidence_ref":"capture:nepse:1"}])
        self.assertEqual(r["status"],"INDEPENDENT_MATCH_REVIEW_REQUIRED")
        self.assertEqual(r["candidate_lineage_count"],2)
        self.assertFalse(r["eligible_for_production_signal"])

    def test_aliases_sharing_upstream_lineage_do_not_corroborate(self):
        r=self.base(provider="sharehub",url="https://sharehub.example/history",
            provider_registry=provider_registry(shared_lineage=True),independent_check_status="match",
            independent_observations=[{"provider_id":"chukul",
             "source_url":"https://chukul.example/history","raw_sha256":"b"*64,
             "evidence_ref":"capture:chukul:1"}])
        self.assertEqual(r["status"],"REGISTERED_DISTRIBUTION_PENDING_REVIEW")
        self.assertEqual(r["candidate_lineage_count"],1)

    def test_unapproved_host_does_not_trust_registered_provider(self):
        r=self.base(url="https://evil.example/history",provider_registry=provider_registry())
        self.assertEqual(r["status"],"UNVERIFIED_RESEARCH_ONLY")
        self.assertFalse(r["publisher_identity_verified"])

    def test_missing_required_fields_quarantined(self):
        r=classify_source_record(provider_id="sharesansar",captured_at="x",published_at=None,
            raw_sha256="d"*64,symbol="BENH",session_date="2026-11-20",
            fields_present=["close"],expected_fields=["close","volume"])
        self.assertEqual(r["status"],"QUARANTINED")

    def test_malformed_urls_are_unverified_not_exceptions(self):
        for url in ("https://[broken/history", "https://sharehub.example:bad/history"):
            result = self.base(url=url, provider_registry=provider_registry())
            self.assertEqual(result["status"], "UNVERIFIED_RESEARCH_ONLY")
            self.assertFalse(result["publisher_registry_match"])
        result = self.base(provider_registry=provider_registry(),
            independent_check_status="match",
            independent_observations=[{"provider_id":"chukul",
                "source_url":"https://[broken/history", "raw_sha256":"b"*64,
                "evidence_ref":"capture:bad"}])
        self.assertEqual(result["status"], "REGISTERED_DISTRIBUTION_PENDING_REVIEW")
        self.assertEqual(result["candidate_lineage_count"], 1)

    def test_disabled_provider_withdraws_research_eligibility(self):
        registry = provider_registry()
        registry["sharehub"]["enabled"] = False
        result = self.base(provider_registry=registry, independent_check_status="conflict")
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("provider_disabled", result["errors"])
        self.assertFalse(result["eligible_for_research"])
        self.assertFalse(result["eligible_for_production_signal"])

    def test_verified_provider_conflict_is_not_research_eligible(self):
        result = self.base(
            provider_registry=provider_registry(),
            independent_check_status="conflict",
        )
        self.assertEqual(result["status"], "CONFLICT_REVIEW")
        self.assertFalse(result["eligible_for_research"])
        self.assertFalse(result["eligible_for_production_signal"])

    def test_unverified_provider_conflict_does_not_upgrade_disposition(self):
        for provider, url in (("unknown", "https://unknown.example/history"),
                              ("sharehub", "https://wrong.example/history")):
            result = self.base(provider=provider, url=url, independent_check_status="conflict")
            self.assertEqual(result["status"], "UNVERIFIED_RESEARCH_ONLY")
            self.assertTrue(result["eligible_for_research"])
            self.assertFalse(result["eligible_for_production_signal"])


class BenhReconciliationTests(unittest.TestCase):
 def test_matching_dates_and_verified_coverage_corroborate_first_trade(self):
  chart=[{"symbol":"BENH","session_date":"2024-06-03"}]; floor=[{"symbol":"BENH","session_date":"2024-06-03","trade_count":5}]
  r=reconcile_benh_first_trade(chart_records=chart,floorsheet_records=floor,floorsheet_coverage_start="2024-06-01",floorsheet_coverage_end="2024-06-10",floorsheet_coverage_verified=True,official_listing_date="2024-06-01")
  self.assertEqual(r["status"],"FIRST_TRADE_CORROBORATED")
  self.assertFalse(r["listing_date_verified"])
 def test_mismatch_blocks_corroboration(self):
  r=reconcile_benh_first_trade(chart_records=[{"symbol":"BENH","session_date":"2024-06-03"}],floorsheet_records=[{"symbol":"BENH","session_date":"2024-06-04","trade_count":2}],floorsheet_coverage_start="2024-06-01",floorsheet_coverage_end="2024-06-10",floorsheet_coverage_verified=True)
  self.assertEqual(r["status"],"PARTIAL_EVIDENCE")
  self.assertFalse(r["first_trade_date_verified"])
 def test_bounds_without_verified_archive_completeness_are_not_enough(self):
  r=reconcile_benh_first_trade(chart_records=[{"symbol":"BENH","session_date":"2024-06-03"}],floorsheet_records=[{"symbol":"BENH","session_date":"2024-06-03","trade_count":1}],floorsheet_coverage_start="2024-06-01",floorsheet_coverage_end="2024-06-10")
  self.assertEqual(r["status"],"PARTIAL_EVIDENCE")
 def test_wrong_symbol_ignored(self):
  r=reconcile_benh_first_trade(chart_records=[{"symbol":"OTHER","session_date":"2024-01-01"}],floorsheet_records=[],floorsheet_coverage_start=None,floorsheet_coverage_end=None)
  self.assertEqual(r["status"],"NO_EVIDENCE")
if __name__=="__main__": unittest.main()
