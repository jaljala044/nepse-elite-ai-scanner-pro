import unittest
from app.p4_36_benh_source_capture import (
 parse_sharehub_chart, parse_chukul_chart, parse_sharesansar_chart,
 aggregate_floorsheet, reconcile_history_sources, assess_predecessor_identity,
)

class Steps110119Tests(unittest.TestCase):
 def row(self, **kw):
  return {"date":"2024-06-03","open":99,"high":101,"low":98,"close":100,"volume":1200,**kw}
 def capture(self, parser, provider_row=None):
  return parser(symbol="BENH",rows=[provider_row or self.row()],raw_payload=b'{"raw":true}',
   raw_artifact_ref="test-artifacts/benh-chart.json",source_url="https://example.invalid/capture",
   captured_at="2026-11-28T08:00:00+00:00")
 def test_110_sharehub_chart_capture_hash_and_provenance(self):
  c=self.capture(parse_sharehub_chart)
  self.assertEqual(c["provider_id"],"sharehub"); self.assertEqual(len(c["raw_payload_sha256"]),64)
  self.assertEqual(c["records"][0]["symbol"],"BENH")
  self.assertEqual(c["records"][0]["raw_artifact_ref"],"test-artifacts/benh-chart.json")
  self.assertEqual(c["records"][0]["raw_payload_sha256"],c["raw_payload_sha256"])
  self.assertEqual(c["source_verification_status"],"UNVERIFIED_RESEARCH_ONLY")
 def test_exact_raw_bytes_and_reviewed_host_registry_bind_each_row(self):
  registry={"sharehub":{"publisher_id":"sharehub-publisher","canonical_hosts":["example.invalid"],
   "product_modality":"daily_ohlcv_chart","upstream_lineage":"sharehub-feed",
   "permitted_use":"research_only","evidence_tier":"secondary_distribution","enabled":True}}
  raw_bytes=bytes((255, 0)) + b"raw"
  c=parse_sharehub_chart(symbol="BENH",rows=[self.row()],raw_payload=raw_bytes,
   raw_artifact_ref="captures/benh.bin",source_url="https://example.invalid/capture",
   captured_at="2026-11-28T08:00:00+00:00",provider_registry=registry)
  import hashlib
  self.assertEqual(c["raw_payload_sha256"],hashlib.sha256(raw_bytes).hexdigest())
  self.assertTrue(c["records"][0]["publisher_registry_match"])
  self.assertFalse(c["records"][0]["publisher_identity_verified"])
  self.assertEqual(c["records"][0]["claimed_publisher_id"],"sharehub-publisher")
  self.assertEqual(c["source_verification_status"],"REGISTERED_HOST_PENDING_SIGNED_REVIEW")
  self.assertEqual(c["records"][0]["raw_artifact_ref"],"captures/benh.bin")

 def test_wrong_host_is_retained_only_as_unverified_research(self):
  registry={"sharehub":{"publisher_id":"sharehub-publisher","canonical_hosts":["approved.example"],
   "product_modality":"daily_ohlcv_chart","upstream_lineage":"sharehub-feed",
   "permitted_use":"research_only","evidence_tier":"secondary_distribution","enabled":True}}
  c=parse_sharehub_chart(symbol="BENH",rows=[self.row()],raw_payload=b"raw",
   raw_artifact_ref="captures/benh.bin",source_url="https://evil.example/capture",
   captured_at="2026-11-28T08:00:00+00:00",provider_registry=registry)
  self.assertEqual(c["source_verification_status"],"UNVERIFIED_RESEARCH_ONLY")
  self.assertIsNone(c["records"][0]["claimed_publisher_id"])
  self.assertFalse(c["records"][0]["publisher_identity_verified"])

 def test_111_chukul_adapter(self):
  c=self.capture(parse_chukul_chart,{"trading_date":"2024-06-03","openPrice":99,"highPrice":101,"lowPrice":98,"closePrice":100,"totalVolume":1200})
  self.assertEqual(c["records"][0]["provider_id"],"chukul")
 def test_112_sharesansar_adapter(self):
  c=self.capture(parse_sharesansar_chart,{"trade_date":"2024-06-03","open":99,"high":101,"low":98,"closing_price":100,"quantity":1200})
  self.assertEqual(c["records"][0]["close"],100)
 def test_113_invalid_chart_rows_quarantined(self):
  c=self.capture(parse_sharehub_chart,{"date":"bad","open":1,"high":2,"low":0.5,"close":1,"volume":10})
  self.assertEqual(c["status"],"NO_VALID_ROWS"); self.assertEqual(len(c["rejected"]),1)
 def test_non_finite_chart_values_are_rejected(self):
  for value in (float("nan"), float("inf"), float("-inf")):
   c=self.capture(parse_sharehub_chart,{"date":"2024-06-03","open":99,"high":101,"low":98,"close":100,"volume":value})
   self.assertEqual(c["status"],"NO_VALID_ROWS")
   self.assertEqual(c["rejected"][0]["reason"],"non_finite_ohlcv")
 def test_session_date_suffix_is_not_silently_truncated(self):
  c=self.capture(parse_sharehub_chart,{"date":"2024-06-03garbage","open":99,"high":101,"low":98,"close":100,"volume":1200})
  self.assertEqual(c["status"],"NO_VALID_ROWS")
 def test_chart_rows_bind_raw_payload_digest(self):
  c=self.capture(parse_sharehub_chart)
  self.assertEqual(c["records"][0]["raw_payload_sha256"],c["raw_payload_sha256"])
 def test_ltp_is_not_accepted_as_chart_close(self):
  for parser,row in [
   (parse_sharehub_chart,{"date":"2024-06-03","open":99,"high":101,"low":98,"ltp":100,"volume":1200}),
   (parse_chukul_chart,{"trading_date":"2024-06-03","openPrice":99,"highPrice":101,"lowPrice":98,"ltp":100,"totalVolume":1200}),
   (parse_sharesansar_chart,{"trade_date":"2024-06-03","open":99,"high":101,"low":98,"ltp":100,"quantity":1200}),
  ]:
   result=self.capture(parser,row)
   self.assertEqual(result["status"],"NO_VALID_ROWS")
   self.assertEqual(result["rejected"][0]["reason"],"missing_ohlcv_field")
 def test_114_floorsheet_daily_aggregation(self):
  f=aggregate_floorsheet(symbol="BENH",trades=[{"trade_date":"2024-06-03","quantity":10,"rate":100},{"trade_date":"2024-06-03","qty":5,"price":110}],
   raw_payload=b"trades",raw_artifact_ref="test-artifacts/benh-floorsheet.json",
   source_url="https://example.invalid/floorsheet",captured_at="2026-11-28T08:00:00+00:00")
  self.assertEqual(f["records"][0]["trade_count"],2); self.assertEqual(f["records"][0]["volume"],15)
  self.assertFalse(f["coverage_verified"])
 def test_115_earliest_date_mismatch_is_partial(self):
  c=self.capture(parse_sharehub_chart)
  f={"records":[{"session_date":"2024-06-04","trade_count":2}],"coverage_verified":True}
  self.assertEqual(reconcile_history_sources(chart_captures=[c],floorsheet=f)["status"],"PARTIAL_EVIDENCE")
 def test_116_cross_provider_field_conflict(self):
  a=self.capture(parse_sharehub_chart)
  brow={"trading_date":"2024-06-03","openPrice":99,"highPrice":106,"lowPrice":98,"closePrice":105,"totalVolume":1200}
  b=self.capture(parse_chukul_chart,brow)
  r=reconcile_history_sources(chart_captures=[a,b],floorsheet=None)
  self.assertEqual(r["provider_comparisons"][0]["status"],"CONFLICT_REVIEW")
 def test_same_upstream_mirror_does_not_count_as_independent_source(self):
  registry={
   "sharehub":{"publisher_id":"sharehub","canonical_hosts":["example.invalid"],"product_modality":"chart",
    "upstream_lineage":"same-upstream","permitted_use":"research_only","evidence_tier":"secondary","enabled":True},
   "chukul":{"publisher_id":"chukul","canonical_hosts":["example.invalid"],"product_modality":"chart",
    "upstream_lineage":"same-upstream","permitted_use":"research_only","evidence_tier":"secondary","enabled":True},
  }
  a=parse_sharehub_chart(symbol="BENH",rows=[self.row()],raw_payload=b"raw-a",raw_artifact_ref="captures/a.bin",
   source_url="https://example.invalid/a",captured_at="2026-11-28T08:00:00+00:00",provider_registry=registry)
  b=parse_chukul_chart(symbol="BENH",rows=[{"trading_date":"2024-06-03","openPrice":99,"highPrice":101,
   "lowPrice":98,"closePrice":100,"totalVolume":1200}],raw_payload=b"raw-b",raw_artifact_ref="captures/b.bin",
   source_url="https://example.invalid/b",captured_at="2026-11-28T08:00:00+00:00",provider_registry=registry)
  comparison=reconcile_history_sources(chart_captures=[a,b],floorsheet=None)["provider_comparisons"][0]
  self.assertEqual(comparison["independent_lineage_count"],0)
  self.assertEqual(comparison["candidate_lineage_count"],1)
  self.assertEqual(comparison["status"],"SAME_LINEAGE_OR_UNVERIFIED")

 def test_117_bpw_identity_requires_authoritative_evidence(self):
  r=assess_predecessor_identity(symbol="BPW",security_id="S1",effective_from="2001-01-01",effective_to=None,evidence_refs=["chart"],evidence_type="chart")
  self.assertEqual(r["status"],"UNRESOLVED")
 def test_118_jalpa_identity_accepts_evidence_backed_candidate_only(self):
  r=assess_predecessor_identity(symbol="JALPA",security_id="S2",effective_from="2002-01-01",effective_to=None,evidence_refs=["issuer:notice:1"],evidence_type="issuer_notice")
  self.assertEqual(r["status"],"EVIDENCE_BACKED_CANDIDATE"); self.assertFalse(r["production_identity_approved"])
 def test_119_klbsl_and_mklb_remain_separate_unresolved_records(self):
  a=assess_predecessor_identity(symbol="KLBSL",security_id=None,effective_from=None,effective_to=None,evidence_refs=[],evidence_type=None)
  b=assess_predecessor_identity(symbol="MKLB",security_id=None,effective_from=None,effective_to=None,evidence_refs=[],evidence_type=None)
  self.assertEqual((a["status"],b["status"]),("UNRESOLVED","UNRESOLVED"))
if __name__=="__main__": unittest.main()
