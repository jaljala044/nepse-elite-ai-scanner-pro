import unittest
import json
from pathlib import Path
from app.p4_37_benh_evidence_admission import (
 validate_close_only_capture, detect_expected_date_gaps, classify_benh_history_coverage,
 assess_predecessor_lineage, build_acquisition_readiness
)

class Steps120129Tests(unittest.TestCase):
 def raw_response(self):
  return b"<html><table><tr><td>2026-10-15</td><td>313.9</td></tr><tr><td>2026-10-16</td><td>353.0</td></tr></table></html>"
 def payload(self):
  import hashlib
  artifact="captures/benh-close-only-response.html"
  raw=self.raw_response()
  digest=hashlib.sha256(raw).hexdigest()
  excerpt="2026-10-15,313.9\n2026-10-16,353.0"
  captured="2026-10-17T12:00:00Z"
  extraction="html-close-table-v1"
  source="https://nepsedata.com/stock/BENH"
  lineage={"raw_response_sha256":digest,"raw_artifact_ref":artifact,
   "extraction_version":extraction,"source_url":source,"captured_at":captured}
  return {"symbol":"BENH","source_url":source,"raw_excerpt":excerpt,
   "raw_excerpt_sha256":hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
   "raw_response_sha256":digest,"raw_response_bytes":len(raw),"raw_artifact_ref":artifact,
   "extraction_version":extraction,"extraction_procedure":"parse_html_date_close_table",
   "captured_at":captured,"data_scope":"daily_close_only","record_count":2,"records":[
    {"symbol":"BENH","session_date":"2026-10-15","close":313.9,"field_coverage":["close"],**lineage},
    {"symbol":"BENH","session_date":"2026-10-16","close":353.0,"field_coverage":["close"],**lineage}]}
 def test_120_close_only_capture_is_research_only_not_ohlcv(self):
  r=validate_close_only_capture(self.payload(), raw_response=self.raw_response())
  self.assertEqual(r["status"],"RESEARCH_ONLY_CLOSE_SERIES"); self.assertFalse(r["ohlcv_eligible"])
  self.assertEqual(r["raw_artifact_ref"],self.payload()["raw_artifact_ref"])
  self.assertFalse(r["publisher_identity_verified"])

 def test_changed_close_value_is_rejected_against_raw_html(self):
  p=self.payload(); p["records"][0]["close"]=999
  result=validate_close_only_capture(p, raw_response=self.raw_response())
  self.assertEqual(result["status"],"REJECTED")
  self.assertTrue(any("row_value_not_bound_to_raw_response" in e for e in result["errors"]))

 def test_rehashed_edited_excerpt_is_rejected_against_raw_html(self):
  import hashlib
  p=self.payload(); p["raw_excerpt"]="2026-10-15,999\n2026-10-16,353.0"
  p["raw_excerpt_sha256"]=hashlib.sha256(p["raw_excerpt"].encode()).hexdigest()
  result=validate_close_only_capture(p, raw_response=self.raw_response())
  self.assertEqual(result["status"],"REJECTED")
  self.assertIn("raw_excerpt_extraction_mismatch",result["errors"])

 def test_unsupported_extraction_version_is_rejected(self):
  p=self.payload(); p["extraction_version"]="arbitrary-v99"
  result=validate_close_only_capture(p, raw_response=self.raw_response())
  self.assertEqual(result["status"],"REJECTED")
  self.assertIn("unsupported_extraction_version",result["errors"])

 def test_legacy_excerpt_is_preserved_as_unverified_research_only(self):
  p=self.payload()
  p.pop("raw_response_sha256"); p.pop("raw_response_bytes")
  p.pop("legacy_excerpt_only", None)
  for row in p["records"]:
   row.pop("raw_response_sha256", None)
  result=validate_close_only_capture(p)
  self.assertEqual(result["status"],"LEGACY_RESEARCH_ONLY_EXCERPT_UNVERIFIED")
  self.assertEqual(result["accepted_records"],2)
  self.assertFalse(result["raw_response_verified"])
  self.assertFalse(result["extraction_verified"])
  self.assertFalse(result["production_admission_allowed"])

 def test_retained_legacy_benh_capture_is_preserved_without_raw_response_claims(self):
  artifact_path=Path(__file__).resolve().parents[2]/"data/evidence/benh/2026-11-28/close_only.json"
  payload=json.loads(artifact_path.read_text(encoding="utf-8"))
  result=validate_close_only_capture(payload)
  self.assertEqual(result["status"],"LEGACY_RESEARCH_ONLY_EXCERPT_UNVERIFIED")
  self.assertEqual(result["accepted_records"],22)
  self.assertFalse(result["raw_response_verified"])
  self.assertFalse(result["extraction_verified"])
  self.assertFalse(result["ohlcv_eligible"])
  self.assertFalse(result["floorsheet_eligible"])
  self.assertFalse(result["production_admission_allowed"])

 def test_legacy_excerpt_matches_by_unique_session_date_not_array_position(self):
  p=self.payload()
  p.pop("raw_response_sha256"); p.pop("raw_response_bytes")
  for row in p["records"]:
   row.pop("raw_response_sha256", None)
  p["records"].reverse()
  result=validate_close_only_capture(p)
  self.assertEqual(result["status"],"LEGACY_RESEARCH_ONLY_EXCERPT_UNVERIFIED")
  self.assertEqual(result["accepted_records"],2)

 def test_primary_artifact_evidence_type_must_be_a_string(self):
  artifact={"evidence_type": [], "source_url":"https://nepsealpha.com/notice/1",
   "security_id":"SEC-1","predecessor":"BPW","successor":"SLBSL",
   "event_date":"2024-02-22","effective_from":"2024-02-22","effective_to":None,
   "evidence_refs":["notice:1"],"artifact_ref":"notices/renaming.pdf","raw_sha256":"c"*64}
  result=assess_predecessor_lineage(predecessor="BPW",successor="SLBSL",event_date="2024-02-22",
   evidence_refs=["notice:1"],primary_evidence_acquired=True,security_id="SEC-1",
   effective_from="2024-02-22",primary_evidence_artifact=artifact)
  self.assertEqual(result["status"],"SECONDARY_CANDIDATE")
  self.assertFalse(result["primary_evidence_artifact_verified"])
  self.assertIn("primary_evidence_artifact_metadata_invalid",result["errors"])

 def test_legacy_excerpt_rejects_unverified_row_raw_response_digest(self):
  p=self.payload()
  p.pop("raw_response_sha256"); p.pop("raw_response_bytes")
  result=validate_close_only_capture(p)
  self.assertEqual(result["status"],"REJECTED")
  self.assertIn("row_0:legacy_row_claims_raw_response_sha256",result["errors"])

 def test_legacy_excerpt_rows_must_match_artifact_reference(self):
  p=self.payload(); p["legacy_excerpt_only"]=True
  p.pop("raw_response_sha256"); p.pop("raw_response_bytes")
  for row in p["records"]:
   row.pop("raw_response_sha256", None)
  p["records"][0]["raw_artifact_ref"]="different-artifact.html"
  result=validate_close_only_capture(p)
  self.assertEqual(result["status"],"REJECTED")
  self.assertEqual(result["accepted_records"],0)
  self.assertIn("row_0:row_raw_artifact_ref_mismatch",result["errors"])

 def test_malformed_source_url_is_rejected_without_exception(self):
  p=self.payload(); p["source_url"]="https://[broken/history"
  result=validate_close_only_capture(p, raw_response=self.raw_response())
  self.assertEqual(result["status"],"REJECTED")
  self.assertIn("source_url_must_be_absolute_https",result["errors"])
 def test_121_duplicate_or_invalid_close_rows_rejected(self):
  p=self.payload(); p["records"].append(p["records"][0]); p["record_count"]=3
  self.assertEqual(validate_close_only_capture(p, raw_response=self.raw_response())["status"],"REJECTED")
 def test_excerpt_hash_cannot_substitute_for_raw_response_artifact(self):
  p=self.payload()
  del p["raw_response_sha256"]
  self.assertEqual(validate_close_only_capture(p,raw_response=self.raw_response())["status"],"REJECTED")
 def test_altered_response_bytes_rejected(self):
  p=self.payload()
  self.assertEqual(validate_close_only_capture(p,raw_response=b"<html>altered</html>")["status"],"REJECTED")
 def test_altered_source_excerpt_rejected(self):
  p=self.payload(); p["raw_excerpt"] += " altered"
  self.assertEqual(validate_close_only_capture(p,raw_response=self.raw_response())["status"],"REJECTED")
 def test_row_must_bind_to_exact_raw_response_artifact(self):
  p=self.payload(); p["records"][0]["raw_response_sha256"]="c"*64
  r=validate_close_only_capture(p,raw_response=self.raw_response())
  self.assertEqual(r["status"],"REJECTED")
  self.assertTrue(any("row_raw_response_sha256_mismatch" in e for e in r["errors"]))
 def test_invalid_calendar_date_and_non_finite_close_rejected(self):
  for key,value in (("session_date","2026-02-30"),("close",float("nan"))):
   p=self.payload(); p["records"][0][key]=value
   self.assertEqual(validate_close_only_capture(p,raw_response=self.raw_response())["status"],"REJECTED")
 def test_122_expected_first_session_gap_detected(self):
  self.assertEqual(detect_expected_date_gaps(observed_dates=["2026-10-15"],expected_dates=["2026-10-14","2026-10-15"]),["2026-10-14"])
 def test_123_listing_and_first_observed_dates_kept_separate(self):
  r=classify_benh_history_coverage(listing_date="2026-10-13",scheduled_first_trade_date="2026-10-14",
   first_observed_close_date="2026-10-15",observed_sessions=22,floorsheet_coverage_verified=False)
  self.assertIn("scheduled_first_trade_session_missing_from_close_capture",r["errors"])
  self.assertFalse(r["first_trade_date_verified"])
 def test_124_floorsheet_not_complete_without_explicit_verification(self):
  r=classify_benh_history_coverage(listing_date="2026-10-13",scheduled_first_trade_date="2026-10-14",
   first_observed_close_date="2026-10-14",observed_sessions=22,floorsheet_coverage_verified=False)
  self.assertEqual(r["status"],"PARTIAL_EVIDENCE")
 def test_125_bpw_mapping_stays_secondary_until_primary_pdf_readable(self):
  r=assess_predecessor_lineage(predecessor="BPW",successor="SLBSL",event_date=None,
   evidence_refs=["nepse:notice:2024-02-22","laganilab:BPW"],primary_evidence_acquired=False)
  self.assertEqual(r["status"],"SECONDARY_CANDIDATE"); self.assertFalse(r["production_identity_approved"])
 def test_126_jalpa_and_klbsl_merge_candidate(self):
  for symbol in ("JALPA","KLBSL"):
   r=assess_predecessor_lineage(predecessor=symbol,successor="MATRI",event_date=None,
    evidence_refs=["sharesansar:2024-08-12"],primary_evidence_acquired=False)
   self.assertEqual(r["status"],"SECONDARY_CANDIDATE")
 def test_127_mklb_is_not_assigned_an_unproven_successor(self):
  r=assess_predecessor_lineage(predecessor="MKLB",successor=None,event_date=None,
   evidence_refs=["nepse:company-list"],primary_evidence_acquired=True)
  self.assertEqual(r["status"],"UNRESOLVED")
  self.assertIn("primary_evidence_artifact_metadata_invalid",r["errors"])
 def test_primary_evidence_metadata_is_review_only_until_artifact_is_read(self):
  import hashlib
  raw=b"official notice bytes"
  refs=["notice:1"]
  artifact={"evidence_type":"official_renaming","source_url":"https://www.nepalstock.com/notice/1",
   "security_id":"SEC-1","effective_from":"2024-02-22","effective_to":None,
   "predecessor":"BPW","successor":"SLBSL","event_date":"2024-02-22",
   "evidence_refs":refs,"artifact_ref":"notices/renaming.pdf",
   "raw_bytes":raw,"raw_sha256":hashlib.sha256(raw).hexdigest()}
  r=assess_predecessor_lineage(predecessor="BPW",successor="SLBSL",event_date="2024-02-22",
   evidence_refs=refs,primary_evidence_acquired=True,security_id="SEC-1",
   effective_from="2024-02-22",primary_evidence_artifact=artifact)
  self.assertEqual(r["status"],"PRIMARY_EVIDENCE_REVIEW")
  self.assertTrue(r["primary_evidence_artifact_metadata_validated"])
  self.assertEqual(r["primary_evidence_artifact_ref_declared"], artifact["artifact_ref"])
  self.assertEqual(r["primary_evidence_artifact_sha256_declared"], artifact["raw_sha256"])
  self.assertFalse(r["primary_evidence_artifact_verified"])
  self.assertFalse(r["primary_evidence_bytes_verified"])
  self.assertIn("primary_evidence_artifact_bytes_not_verified",r["errors"])
  self.assertFalse(r["production_identity_approved"])

 def test_primary_artifact_for_different_mapping_is_not_verified(self):
  import hashlib
  raw=b"official notice bytes"
  artifact={"evidence_type":"official_renaming","source_url":"https://www.nepalstock.com/notice/1",
   "security_id":"SEC-1","effective_from":"2024-02-22","effective_to":None,
   "predecessor":"BPW","successor":"OTHER","event_date":"2024-02-22",
   "evidence_refs":["notice:1"],"artifact_ref":"notices/renaming.pdf",
   "raw_bytes":raw,"raw_sha256":hashlib.sha256(raw).hexdigest()}
  r=assess_predecessor_lineage(predecessor="BPW",successor="SLBSL",event_date="2024-02-22",
   evidence_refs=["notice:1"],primary_evidence_acquired=True,security_id="SEC-1",
   effective_from="2024-02-22",primary_evidence_artifact=artifact)
  self.assertEqual(r["status"],"SECONDARY_CANDIDATE")
  self.assertFalse(r["primary_evidence_artifact_verified"])
  self.assertIn("primary_evidence_artifact_metadata_invalid",r["errors"])

 def test_unapproved_host_does_not_upgrade_predecessor_lineage(self):
  artifact={"readable":True,"evidence_type":"official_renaming","source_url":"https://evil.example/notice/1",
   "security_id":"SEC-1","effective_from":"2024-02-22","artifact_ref":"notices/renaming.pdf","raw_sha256":"c"*64}
  r=assess_predecessor_lineage(predecessor="BPW",successor="SLBSL",event_date="2024-02-22",
   evidence_refs=["notice:1"],primary_evidence_acquired=True,security_id="SEC-1",
   effective_from="2024-02-22",primary_evidence_artifact=artifact)
  self.assertEqual(r["status"],"SECONDARY_CANDIDATE")
  self.assertFalse(r["primary_evidence_artifact_verified"])
 def test_128_sharehub_requires_licensed_api_access(self):
  self.assertEqual(build_acquisition_readiness()["sharehub"]["status"],"ACCESS_REQUIRED")
 def test_129_chukul_and_floorsheet_fail_closed(self):
  r=build_acquisition_readiness()
  self.assertEqual(r["chukul"]["status"],"FETCH_BLOCKED")
  self.assertEqual(r["floorsheet_archive"]["status"],"NOT_ACQUIRED")
if __name__=="__main__": unittest.main()
