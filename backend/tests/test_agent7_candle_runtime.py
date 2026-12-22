import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import agent7_candle_runtime as c


class Agent7RuntimeTest(unittest.TestCase):
    def setUp(self):
        # Reset shared cache state while preserving the original environment isolation.
        from app import runtime_cache as rc
        rc._store.clear()
        rc._store_order.clear()
        rc._inflight.clear()
        self.env = patch.dict(
            os.environ,
            {k: v for k, v in os.environ.items() if k != "NEPSE_T17_EVIDENCE_ROOT"},
            clear=True,
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_actual_session_and_intervals(self):
        for sym,sid in (("NABIL","131"),("ADBL","397")):
            for interval in ("5m","15m","30m","60m","SESSION"):
                r=c.report(sym,sid,interval=interval)
                self.assertTrue(r.get("session_totals_reconciled"),r)
                self.assertEqual(r["observed_buckets"],len(r["rows"])+r["withheld_ambiguous_buckets"])
                self.assertFalse(r["certified"])
                self.assertEqual(r["admitted_records"],0)
                self.assertTrue(all(v["ambiguous_ties"]==0 for v in r["rows"]))
                self.assertTrue(all(v["interval"]==interval for v in r["rows"]))
                self.assertEqual(r["candle_sha256"],"c8a146781c3fd5dedb0ac8d437945a7e49a0df54c418283956ef2f0e6ab376cb")
            self.assertTrue(c.report(sym,sid)["rows"])

    def test_fail_closed(self):
        self.assertEqual(c.report("NABIL","131",interval="1m")["reasons"],["unsupported_interval"])
        self.assertEqual(c.report("NABIL","397")["rows"],[])
        self.assertEqual(c.report("NABIL","131",source="../hf")["rows"],[])
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{"NEPSE_T17_EVIDENCE_ROOT":td}):
            self.assertEqual(c.report("NABIL","131")["reasons"],["pinned_payload_not_mounted"])
        with patch.object(c,"MANIFEST_SHA256","0"*64):
            self.assertEqual(c.report("NABIL","131")["rows"],[])

    def test_adbl_15m_arithmetic_preserved(self):
        r=c.report("ADBL","397",interval="15m")
        self.assertTrue(r["session_totals_reconciled"],r)
        self.assertEqual(r["observed_buckets"],len(r["rows"])+r["withheld_ambiguous_buckets"])
        self.assertGreater(r["observed_buckets"],0)
        for b in r["rows"]:
            self.assertEqual(b["ambiguous_ties"],0)
            o,h,l,cl=(float(b[k]) for k in ("open","high","low","close"))
            self.assertTrue(0<l<=min(o,cl)<=max(o,cl)<=h,(b,o,h,l,cl))

    def test_t06_input_matrix(self):
        # missing partition: valid past date absent from manifest
        r=c.report("NABIL","131",session_date="2020-01-01")
        self.assertEqual(r["reasons"],["session_source_not_in_manifest"])
        # future date rejected before any artifact read
        r=c.report("NABIL","131",session_date="2999-01-01")
        self.assertTrue(any("invalid_session_date" in x for x in r["reasons"]),r["reasons"])
        # malformed date
        r=c.report("NABIL","131",session_date="2026-13-40")
        self.assertEqual(r["rows"],[])
        self.assertTrue(r["reasons"])
        # wrong security id for a real symbol
        r=c.report("NABIL","999")
        self.assertEqual(r["reasons"],["security_not_t13_verified_oc"])
        # restricted chronology / non-equity identities in the same partition
        for sym,sid in (("SLBBL","545"),("HIDCLP","8111"),("SAEF2","9349")):
            r=c.report(sym,sid)
            self.assertEqual(r["rows"],[],sym)
            self.assertEqual(r["reasons"],["security_not_t13_verified_oc"],sym)
        # unsupported intervals and sources
        for iv in ("1m","2m","tick"):
            self.assertEqual(c.report("NABIL","131",interval=iv)["reasons"],["unsupported_interval"])
        self.assertEqual(c.report("NABIL","131",source="kaggle")["reasons"],["unsupported_source"])

    def test_t06_mounted_payload_integrity(self):
        import shutil
        src=Path(c.ROOT)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/"t13_ledger_parts").mkdir(parents=True)
            (root/"t17_intraday").mkdir()
            pair="2026-11-27__yonepse_tail"
            shutil.copy(src/"t13_ledger_parts"/(pair+".jsonl"),root/"t13_ledger_parts"/(pair+".jsonl"))
            shutil.copy(src/"t17_intraday"/(pair+".csv.gz"),root/"t17_intraday"/(pair+".csv.gz"))
            # corrupt the candle payload: digest pin must reject before decompress
            p=root/"t17_intraday"/(pair+".csv.gz")
            b=bytearray(p.read_bytes());b[len(b)//2]^=0xFF
            p.write_bytes(bytes(b))
            with patch.dict(os.environ,{"NEPSE_T17_EVIDENCE_ROOT":td}):
                r=c.report("NABIL","131")
                self.assertTrue(any("digest_or_size_mismatch" in x for x in r["reasons"]),r["reasons"])
            # missing ledger part also fails closed even with valid candle
            (root/"t17_intraday"/(pair+".csv.gz")).unlink()
            shutil.copy(src/"t17_intraday"/(pair+".csv.gz"),root/"t17_intraday"/(pair+".csv.gz"))
            (root/"t13_ledger_parts"/(pair+".jsonl")).unlink()
            with patch.dict(os.environ,{"NEPSE_T17_EVIDENCE_ROOT":td}):
                r=c.report("NABIL","131")
                self.assertEqual(r["reasons"],["pinned_payload_not_mounted"])

    def test_http_principal(self):
        with patch.dict(os.environ,{"NEPSE_PROXY_SECRET":"x"*40,"NEPSE_DEPLOYMENT_MODE":"private"}),TestClient(app) as client:
            endpoint="/v1/research/intraday/NABIL"
            self.assertEqual(client.get(endpoint).status_code,401)
            r=client.get(endpoint,headers={"x-nepse-proxy-secret":"x"*40,"x-nepse-subject":"fixture"})
            self.assertEqual(r.status_code,200)
            self.assertTrue(r.json()["rows"],r.json())
            self.assertFalse(r.json()["production_promotion_allowed"])
            # unknown symbol -> 404; unsupported interval -> honest UNAVAILABLE
            self.assertEqual(client.get("/v1/research/intraday/ZZZZUNKNOWN",headers={"x-nepse-proxy-secret":"x"*40,"x-nepse-subject":"fixture"}).status_code,404)
            r=client.get(endpoint+"?interval=1m",headers={"x-nepse-proxy-secret":"x"*40,"x-nepse-subject":"fixture"})
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["reasons"],["unsupported_interval"])
