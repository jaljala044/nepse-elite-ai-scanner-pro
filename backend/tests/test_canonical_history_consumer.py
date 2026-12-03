"""T04 — certified-history consumer tests. Synthetic release bundles
only; no real NEPSE data. Expectations computed independently."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import canonical_history_consumer as chc  # noqa: E402


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _digest(payload_sha256: dict[str, str]) -> str:
    # independent re-implementation of the documented digest rule:
    # sha256 over sorted "path:sha256\n" lines
    lines = "".join(f"{p}:{payload_sha256[p]}\n"
                    for p in sorted(payload_sha256))
    return hashlib.sha256(lines.encode()).hexdigest()


OHLCV = (
    "symbol,security_id,session_date,open,high,low,close,volume,available_at\n"
    "AAA,1,2026-01-05,100,105,99,104,1000,2026-01-05T18:00:00+05:45\n"
    "AAA,1,2026-01-06,104,110,103,109,1200,2026-01-06T18:00:00+05:45\n"
    "BBB,2,2026-01-05,50,52,49,51,500,2026-01-05T18:00:00+05:45\n"
)
LEDGER = (
    "symbol,security_id,trade_date,eligible\n"
    "AAA,1,2026-01-05,ELIGIBLE\n"
    "AAA,1,2026-01-06,ELIGIBLE\n"
    "BBB,2,2026-01-05,BLOCKED\n"
)
SUMMARY = json.dumps({"gate_approval": {"authenticated": True}})


def build_bundle(root: Path, *, eligible=2, authed=True,
                 ohlcv=OHLCV, ledger=LEDGER, mutate=None) -> Path:
    gen = root / "releases/generations/rel-test"
    cert = root / "evidence/bundle_payload_test"
    (gen / "canonical").mkdir(parents=True)
    (cert / "certification").mkdir(parents=True)
    files = {
        "canonical/ohlcv_2026.csv": ohlcv.encode(),
        "certification/cert.json": SUMMARY.encode(),
        "certification/ledger.csv": ledger.encode(),
    }
    (gen / "canonical/ohlcv_2026.csv").write_bytes(files[
        "canonical/ohlcv_2026.csv"])
    (cert / "certification/cert.json").write_bytes(files[
        "certification/cert.json"])
    (cert / "certification/ledger.csv").write_bytes(files[
        "certification/ledger.csv"])

    payload_sha256 = {
        "canonical/ohlcv_2026.csv": _sha(files["canonical/ohlcv_2026.csv"]),
        "certification/cert.json": _sha(files["certification/cert.json"]),
        "certification/ledger.csv": _sha(files["certification/ledger.csv"]),
    }
    payload_roots = {
        "generation": "releases/generations/rel-test",
        "certification": "evidence/bundle_payload_test",
    }
    env = {
        "schema": "nepse-release-manifest/2", "schema_version": 1,
        "bundle_id": "staging_bundle_rel-test_x", "kind":
        "staging_release_bundle", "release_id": "rel-test",
        "staging_only": True, "production_activation": False,
        "research_only": True,
        "dataset_sha256": _digest(payload_sha256),
        "payload_sha256": payload_sha256,
        "payload_roots": payload_roots,
        "record_eligibility": {
            "certification_ledger": "certification/ledger.csv",
            "certification_ledger_sha256": payload_sha256[
                "certification/ledger.csv"],
            "certification_summary": "certification/cert.json",
            "certification_summary_sha256": payload_sha256[
                "certification/cert.json"],
            "eligible_records": eligible,
        },
        "files": [],
    }
    if mutate:
        mutate(env)
    # recompute dataset digest AFTER mutation of payload map only if
    # payload_sha256 itself unchanged; mutations to flags don't affect it
    bpath = root / "evidence/staging_bundle_rel-test_x.json"
    bpath.parent.mkdir(parents=True, exist_ok=True)
    bpath.write_text(json.dumps(env))
    return bpath


class TestBundleInspection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_admitted_bundle_loads_only_eligible_rows(self):
        bp = build_bundle(self.root)
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertTrue(v["admission_allowed"], v["reasons"])
        self.assertEqual(v["status"], "ADMITTED_FOR_RESEARCH")
        out = chc.load_certified_ohlcv_bars(
            bp, self.root, symbols={"AAA"},
            decision_cutoff="2026-01-07T00:00:00+05:45")
        self.assertEqual(out["status"], "LOADED")
        # independent: AAA has 2 ELIGIBLE rows; BBB BLOCKED -> excluded
        self.assertEqual(out["bar_count"], 2)
        self.assertEqual(out["bars"][0]["symbol"], "AAA")
        self.assertEqual(out["bars"][0]["date"], "2026-01-05")
        self.assertEqual(out["bars"][0]["close"], "104")
        self.assertEqual(out["bars"][0]["evidence_status"], "verified")
        self.assertEqual(out["result_label"], "HISTORICAL_RESEARCH")
        self.assertFalse(out["production_promotion_allowed"])

    def test_zero_eligible_records_blocked(self):
        bp = build_bundle(self.root, eligible=0)
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertFalse(v["admission_allowed"])
        self.assertIn("no_eligible_records", v["reasons"])

    def test_unauthenticated_gate_blocked(self):
        bp = build_bundle(self.root, authed=False)
        # rebuild with unauthenticated summary
        cert = self.root / "evidence/bundle_payload_test/certification/cert.json"
        cert.write_text(json.dumps({"gate_approval":
                                    {"authenticated": False}}))
        # fix payload hash + digest in envelope
        env = json.loads(bp.read_text())
        newsha = _sha(cert.read_bytes())
        env["payload_sha256"]["certification/cert.json"] = newsha
        env["record_eligibility"]["certification_summary_sha256"] = newsha
        env["dataset_sha256"] = _digest(env["payload_sha256"])
        bp.write_text(json.dumps(env))
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertFalse(v["admission_allowed"])
        self.assertIn("gate_approval_not_authenticated", v["reasons"])

    def test_tampered_payload_blocked(self):
        bp = build_bundle(self.root)
        f = self.root / "releases/generations/rel-test/canonical/ohlcv_2026.csv"
        f.write_text(OHLCV + "AAA,1,2026-01-07,1,1,1,1,1,2026-01-07T18:00:00+05:45\n")
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any(r.startswith("payload_sha256_mismatch")
                            for r in v["reasons"]))

    def test_dataset_digest_tamper_blocked(self):
        bp = build_bundle(self.root)
        env = json.loads(bp.read_text())
        env["dataset_sha256"] = "0" * 64
        bp.write_text(json.dumps(env))
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertIn("dataset_sha256_mismatch", v["reasons"])

    def test_production_activation_flag_blocked(self):
        def m(env):
            env["production_activation"] = True
        bp = build_bundle(self.root, mutate=m)
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertIn("production_activation_flagged", v["reasons"])

    def test_unsupported_schema_blocked(self):
        def m(env):
            env["schema"] = "nepse-release-manifest/9"
        bp = build_bundle(self.root, mutate=m)
        v = chc.inspect_release_bundle(bp, self.root)
        self.assertIn("unsupported_schema", v["reasons"])

    def test_missing_bundle_file_blocked(self):
        v = chc.inspect_release_bundle(
            self.root / "nonexistent.json", self.root)
        self.assertEqual(v["status"], "BLOCKED")
        self.assertTrue(any("bundle_unreadable" in r
                            for r in v["reasons"]))

    def test_pit_future_information_quarantined(self):
        # row available_at after decision_cutoff -> excluded
        ohlcv_future = OHLCV + (
            "AAA,1,2026-01-20,1,1,1,1,1,2026-01-20T18:00:00+05:45\n")
        ledger_future = LEDGER + "AAA,1,2026-01-20,ELIGIBLE\n"
        bp = build_bundle(self.root, ohlcv=ohlcv_future,
                          ledger=ledger_future)
        out = chc.load_certified_ohlcv_bars(
            bp, self.root, symbols={"AAA"},
            decision_cutoff="2026-01-10T00:00:00+05:45")
        self.assertEqual(out["status"], "LOADED")
        self.assertEqual(out["bar_count"], 2)  # 01-20 excluded
        self.assertGreater(out["quarantined_rows"], 0)

    def test_naive_available_at_quarantined(self):
        ohlcv_naive = OHLCV.replace("+05:45", "")
        bp = build_bundle(self.root, ohlcv=ohlcv_naive)
        out = chc.load_certified_ohlcv_bars(
            bp, self.root, decision_cutoff="2026-02-01T00:00:00+05:45")
        # all rows lack tz-aware available_at -> quarantined
        self.assertEqual(out["bar_count"], 0)
        self.assertGreater(out["quarantined_rows"], 0)

    def test_blocked_ledger_rows_never_loaded(self):
        bp = build_bundle(self.root)
        out = chc.load_certified_ohlcv_bars(
            bp, self.root, symbols={"BBB"},
            decision_cutoff="2026-02-01T00:00:00+05:45")
        self.assertEqual(out["bar_count"], 0)
        self.assertEqual(out["quarantined_rows"], 1)


if __name__ == "__main__":
    unittest.main()
